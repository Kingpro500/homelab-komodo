#!/usr/bin/env python3
"""Single-service update pilot. Only Dozzle/CT340 may be changed."""
import fcntl,hashlib,html,json,os,re,shlex,subprocess as sp,sys,time,urllib.request
from pathlib import Path

NAME='dozzle'; CT='340'; IMAGE='amir20/dozzle:latest'
PROJECT='pc6-ct340-additional-services-v2'
COMPOSE='/opt/komodo/repos/homelab-komodo/pc6-ct340-additional-services/docker-compose.yml'
def command(args,timeout=30,log=None,input=None):
    p=sp.run(args,text=True,input=input,capture_output=True,timeout=timeout)
    if log:
        log.write_text(p.stdout+'\n'+p.stderr);log.chmod(0o600)
    if p.returncode:raise RuntimeError('controlled command failed (exit '+str(p.returncode)+')')
    return p.stdout
def inspect():return json.loads(command(['docker','inspect',NAME]))[0]
def version():
    s=command(['docker','exec',NAME,'/dozzle','--version'],10)
    m=re.search(r'v\d+\.\d+\.\d+',s)
    if not m:raise RuntimeError('app version unavailable')
    return m[0]
def others():
    ids=command(['docker','ps','-aq']).split()
    fmt='{{json .Name}} {{json .Id}} {{json .Image}} {{json .State.StartedAt}} {{json .State.Status}}'
    rows=command(['docker','inspect','--format',fmt,*ids]).splitlines()
    out={};dec=json.JSONDecoder()
    for line in rows:
        vals=[]
        while line.strip():
            v,n=dec.raw_decode(line.lstrip());vals.append(v);line=line.lstrip()[n:]
        if vals[0]!='/dozzle':out[vals[0]]=vals[1:]
    return out
def health():
    command(['docker','exec',NAME,'/dozzle','healthcheck'],12)
    for path in ['/healthcheck','/']:
        with urllib.request.urlopen('http://127.0.0.1:9999'+path,timeout=8) as response:
            body=response.read();assert response.status==200
            if path=='/':assert b'dozzle' in body.lower(),'unexpected application page'
    return {'builtin':True,'http_health':200,'http_page':200}
def await_health():
    for _ in range(12):
        try:return health()
        except Exception:time.sleep(2)
    raise RuntimeError('application health did not pass within retry window')
def guest(mode,eid,expected):
    os.umask(0o077)
    lock=open('/run/lock/dozzle-update-pilot.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    base=Path('/var/backups/dozzle-update-pilot');base.mkdir(mode=0o700,exist_ok=True)
    backup=base/(eid+'-'+mode);backup.mkdir(mode=0o700,exist_ok=False)
    r={'ok':False,'mode':mode,'execution_id':eid,'app':'Dozzle','ct':340,'expected_version':expected,'backup':str(backup),'rollback':{'attempted':False},'changed':False}
    stage='preflight';changed=False;before=None;old_image=None;witness=None
    compose=['docker','compose','-p',PROJECT,'-f',COMPOSE]
    try:
        before=inspect();old_image=before['Image'];witness=others()
        assert before['Config']['Image']==IMAGE,'unexpected image'
        assert before['State']['Running'],'Dozzle is not running'
        assert before['Config']['Labels']['com.docker.compose.project']==PROJECT
        mounts=before['Mounts']
        assert len(mounts)==1 and mounts[0]['Source']=='/var/run/docker.sock' and not mounts[0]['RW'],'unexpected persistent data or writable Docker socket'
        config=json.loads(command(compose+['config','--format','json']))
        svc=config['services'][NAME]
        assert svc['image']==IMAGE and not svc.get('build') and not svc.get('depends_on') and not svc.get('network_mode'),'unexpected service dependencies'
        assert len(svc.get('volumes',[]))==1 and svc['volumes'][0].get('read_only') is True,'compose would change socket access'
        assert len(svc.get('ports',[]))==1 and str(svc['ports'][0]['published'])=='9999' and svc['ports'][0]['target']==8080,'compose would change ports'
        for name,other in config['services'].items():
            if name!=NAME:
                assert NAME not in other.get('depends_on',{}),'dependent service exists'
                assert other.get('network_mode') not in ['service:dozzle','container:dozzle'],'shared network namespace dependency exists'
        r['version_before']=version();r['image_before']=old_image;r['pre_health']=health()
        # Protected backup contains target configuration only, never printed or committed.
        (backup/'container.json').write_text(json.dumps(before,indent=2))
        (backup/'compose-dozzle.json').write_text(json.dumps({'services':{NAME:svc}},indent=2))
        (backup/'compose-source.sha256').write_text(hashlib.sha256(Path(COMPOSE).read_bytes()).hexdigest())
        (backup/'other-containers.json').write_text(json.dumps(witness,indent=2))
        if __import__('shutil').disk_usage(base).free<512*1024*1024:raise RuntimeError('insufficient backup space')
        stage='backup';images=base/'images';images.mkdir(mode=0o700,exist_ok=True)
        image_backup=images/(old_image.split(':')[1]+'.tar')
        if not image_backup.exists():
            tmp=image_backup.with_suffix('.tmp')
            command(['docker','image','save','-o',str(tmp),old_image],90,backup/'image-save.log');tmp.chmod(0o600);tmp.replace(image_backup)
        assert image_backup.stat().st_size>1000000,'image backup is empty'
        command(['tar','-tf',str(image_backup)],30,backup/'image-backup-content.log')
        import tarfile
        with tarfile.open(image_backup) as archive:
            manifest=json.load(archive.extractfile('manifest.json'))
            config_bytes=archive.extractfile(manifest[0]['Config']).read()
            config_identity='sha256:'+hashlib.sha256(config_bytes).hexdigest()==old_image
            root_name='blobs/sha256/'+old_image.split(':')[1]
            root_identity=False
            if root_name in archive.getnames():
                root_identity='sha256:'+hashlib.sha256(archive.extractfile(root_name).read()).hexdigest()==old_image
                index=json.load(archive.extractfile('index.json'))
                root_identity=root_identity and any(x['digest']==old_image for x in index.get('manifests',[]))
            assert config_identity or root_identity,'backup image identity mismatch'
            for member in archive.getmembers():
                if member.isfile() and re.fullmatch(r'blobs/sha256/[0-9a-f]{64}',member.name):
                    assert hashlib.sha256(archive.extractfile(member).read()).hexdigest()==member.name.rsplit('/',1)[1],'archive content checksum mismatch'
        command(['docker','image','tag',old_image,'codex-backup/dozzle:'+old_image.split(':')[1][:16]],20,backup/'retain-image.log')
        r['image_backup']=str(image_backup);r['backup_verified']=True
        stage='pull';command(compose+['pull',NAME],120,backup/'pull.log')
        candidate=json.loads(command(['docker','image','inspect',IMAGE]))[0]['Id'];r['candidate_image']=candidate
        if candidate==old_image and mode=='apply':
            r.update(ok=True,status='CURRENT_NOOP',version_after=version(),image_after=old_image,post_health=health(),others_unchanged=others()==witness)
            assert r['others_unchanged'],'another container changed during test'
            return r
        assert candidate!=old_image,'no newer image available for rollback rehearsal'
        stage='deploy';changed=True
        command(compose+['up','-d','--no-deps','--pull','never',NAME],60,backup/'deploy.log')
        r['candidate_health']=await_health();r['candidate_version']=version()
        assert r['candidate_version']==expected,'image version does not match latest official release'
        after=inspect()
        assert after['Mounts']==before['Mounts'],'mount access changed'
        assert after['HostConfig']['PortBindings']==before['HostConfig']['PortBindings'],'published ports changed'
        assert after['HostConfig']['Privileged']==before['HostConfig']['Privileged'],'container privilege changed'
        assert others()==witness,'another container changed during test'
        if mode=='rehearse':
            stage='controlled-rejection';raise RuntimeError('intentional rejection to verify automatic rollback')
        r.update(ok=True,status='UPDATED',changed=True,version_after=version(),image_after=after['Image'],post_health=health(),others_unchanged=True)
    except Exception:
        r.update(status='FAILED',failed_stage=stage,error='Pilot failed at '+stage+'; protected diagnostic logs retained')
        if changed and old_image:
            r['rollback']['attempted']=True
            try:
                try:command(['docker','image','inspect',old_image],10)
                except Exception:command(['docker','image','load','-i',str(image_backup)],90,backup/'restore-image-archive.log')
                command(['docker','image','tag',old_image,IMAGE],20,backup/'rollback-tag.log')
                command(compose+['up','-d','--no-deps','--pull','never',NAME],60,backup/'rollback.log')
                r['post_health']=await_health();current=inspect();r['version_after']=version();r['image_after']=current['Image']
                r['others_unchanged']=others()==witness
                good=current['Image']==old_image and r['version_after']==r['version_before'] and r['others_unchanged']
                r['rollback'].update(success=good,restored_image=current['Image'])
                r['status']='ROLLBACK_REHEARSAL_PASSED' if mode=='rehearse' and stage=='controlled-rejection' and good else 'ROLLED_BACK' if good else 'ROLLBACK_FAILED'
                r['controlled_rejection']=mode=='rehearse' and stage=='controlled-rejection'
            except Exception:r['status']='ROLLBACK_FAILED';r['rollback']['success']=False
        elif before:
            r['version_after']=r.get('version_before');r['image_after']=old_image;r['others_unchanged']=others()==witness
    finally:
        (backup/'result.json').write_text(json.dumps(r,indent=2))
    return r

PUBLISH=r'''
import json,sys,re,html,subprocess,urllib.request
from pathlib import Path
r=json.load(sys.stdin);repo=Path('/opt/moved-services/nettkart-repo');p=repo/'docs/network-map/appversjoner.html'
assert not subprocess.check_output(['git','-C',str(repo),'status','--short'],text=True).strip(),'dirty map source'
s=p.read_text();esc=lambda v:html.escape(str(v),quote=True);eid=r['execution_id']
rows=''
for item in r['history']:
 rows+='<tr>'+''.join('<td>'+esc(item.get(k,''))+'</td>' for k in ['execution_id','mode','status','version_before','candidate_version','version_after'])+'<td>'+esc(item.get('rollback',{}).get('success','Ikke nødvendig'))+'</td></tr>'
block='<section id="dozzle-auto-update-pilot" class="notice" data-execution-id="'+esc(eid)+'"><h2>Dozzle — autooppdateringsprøve</h2><p>CT340 · n8n '+esc(eid)+' · '+esc(r['status'])+'. Backup kontrollert: '+esc(r.get('backup_verified',False))+'. Andre containere uendret: '+esc(r.get('others_unchanged',False))+'.</p><p>Helsesjekk: innebygd Docker-tilkobling og HTTP for helse og appside. Den første kjøringen avviser oppdateringen med vilje for å teste automatisk tilbakeføring; n8n skal da vise feil selv om tilbakeføringen er bestått.</p><table><thead><tr><th>Kjøring</th><th>Modus</th><th>Resultat</th><th>Før</th><th>Forsøkt</th><th>Etter</th><th>Tilbakeføring bestått</th></tr></thead><tbody>'+rows+'</tbody></table><p><a href="https://dozzle.dev/guide/healthcheck">Utgiverens helsesjekk</a> · <a href="https://github.com/amir20/dozzle/releases/latest">Offisiell utgave</a>. Beskyttet backup beholdes på CT340; ingen hemmeligheter publiseres her.</p></section>'
pat=r'<section id="dozzle-auto-update-pilot"[^>]*>.*?</section>'
if re.search(pat,s,re.S):s=re.sub(pat,lambda m:block,s,flags=re.S)
else:
 m=re.search(r'<section id="daily-auto-overview"[^>]*>.*?</section>',s,re.S)
 if m:s=s[:m.end()]+block+s[m.end():]
 else:s=s.replace('</main>',block+'</main>')
def update(m):
 row=m[0];c=re.findall(r'<td>(.*?)</td>',row,re.S)
 if len(c)==4 and html.unescape(re.sub('<[^>]*>','',c[0])).strip()=='dozzle · CT340' and r.get('version_after'):
  current=r.get('post_health') and r['version_after']==r['expected_version']
  c[1]=esc(r['version_after']);c[2]='<span class="'+('v-current' if current else 'v-new')+'">'+esc(r['expected_version'])+'</span>'
  c[3]='amir20/dozzle:latest · oppdateringspilot n8n '+esc(eid)
  return row[:row.index('<td>')]+''.join('<td>'+x+'</td>' for x in c)+'</tr>'
 if len(c)!=7 or not c[0].startswith('dozzle<small>') or not c[1].startswith('pc6 / 340'):return row
 v=r.get('version_after');latest=r.get('expected_version')
 if not v:return row
 current=r.get('post_health') and v==latest
 c[2]='<span class="'+('v-current' if current else 'v-installed')+'">'+esc(v)+'</span>'
 c[3]='<a class="'+('v-current' if current else 'v-new')+'" href="https://github.com/amir20/dozzle/releases/tag/'+esc(latest)+'">'+esc(latest)+'</a>'
 c[4]='Siste kontrollerte utgave' if current else 'Utdatert'
 c[6]=re.sub(r'<p>Dozzle oppdateringspilot.*?</p>','',c[6],flags=re.S)+'<p>Dozzle oppdateringspilot: n8n '+esc(eid)+', direkte appversjonskommando og helsesjekk. Risiko vurderes separat.</p>'
 if r.get('status')=='UPDATED':
  c[5]=re.sub(r'<span class="risk-[^"]*">.*?</span>','<span class="risk-unknown">Uavklart etter oppdatering</span>',c[5],count=1,flags=re.S)
  c[5]=re.sub(r'<p>Dozzle sikkerhetsstatus.*?</p>','',c[5],flags=re.S)+'<p>Dozzle sikkerhetsstatus: tidligere pakkevarsler og risikovurdering må kontrolleres mot ny appversjon. Ingen risiko er automatisk friskmeldt.</p>'
 prefix=re.sub(r'data-status="[^"]*"','data-status="'+('current' if current else 'outdated')+'"',row[:row.index('<td>')])
 if r.get('status')=='UPDATED':prefix=re.sub(r'data-risk="[^"]*"','data-risk="unknown"',prefix)
 return prefix+''.join('<td>'+x+'</td>' for x in c)+'</tr>'
s=re.sub(r'<tr\b[^>]*>.*?</tr>',update,s,flags=re.S)
main=re.search(r'<table id="versions">.*?</table>',s,re.S)
if main:
 active=re.findall(r'<tr\b(?=[^>]*data-state="running")[^>]*>.*?</tr>',main[0],re.S)
 for cls,status,label in [('v-new','outdated','aktive med nyere utgave'),('v-current','current','aktive på siste kontrollerte')]:
  count=sum('data-status="'+status+'"' in row for row in active)
  s=re.sub(r'(<b class="'+cls+r'">)\d+(</b>'+label+')',lambda m:m[1]+str(count)+m[2],s)
s=s.replace('Ingen apper er oppdatert, startet på nytt eller installert.','Versjonskontrollen installerer ingen oppdateringer. En separat Dozzle-pilot utfører avgrenset oppdatering med backup, helsesjekk og automatisk tilbakeføring; resultat vises øverst.')
p.write_text(s)
subprocess.run(['/usr/local/sbin/nettkart-publish','Dozzle oppdateringspilot '+r['status']+' n8n '+eid,'--av','hermes'],check=True,stdout=sys.stderr)
with urllib.request.urlopen('http://10.0.0.124:3020/appversjoner.html',timeout=10) as response:live=response.read().decode()
assert 'id="dozzle-auto-update-pilot" class="notice" data-execution-id="'+eid+'"' in live
print('published')
'''

def main():
    os.umask(0o077)
    if sys.argv[1:2]==['--guest']:
        mode,eid,expected=sys.argv[2:]
        assert mode in ['rehearse','apply'] and eid.isdecimal() and re.fullmatch(r'v\d+\.\d+\.\d+',expected)
        r=guest(mode,eid,expected);print(json.dumps(r));return
    mode,eid=sys.argv[1:];assert mode in ['rehearse','apply'] and eid.isdecimal()
    gate=sp.run([sys.executable,str(Path(__file__).with_name('green-ct-update-preflight.py')),CT],text=True,capture_output=True,timeout=220)
    try: preflight=json.loads(gate.stdout.strip().splitlines()[-1])
    except Exception: preflight={'ok':False,'status':'PREFLIGHT_BLOCKED','deviations':['preflight returned invalid result']}
    if not preflight.get('ok'):
        print(json.dumps({'ok':False,'published':False,'execution_id':eid,'mode':mode,'status':'PREFLIGHT_BLOCKED','vmid':int(CT),'deviations':preflight.get('deviations',[]),'identity':preflight.get('identity',{})}));return
    operation_lock=open('/run/lock/dozzle-update-orchestrator.lock','w');fcntl.flock(operation_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    with urllib.request.urlopen('https://github.com/amir20/dozzle/releases/latest',timeout=15) as response:expected=response.url.rsplit('/',1)[1]
    assert re.fullmatch(r'v\d+\.\d+\.\d+',expected),'latest official version unavailable'
    p=sp.run(['pct','exec',CT,'--','python3','/usr/local/sbin/dozzle-update-pilot.py','--guest',mode,eid,expected],text=True,capture_output=True,timeout=360)
    try:r=json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:r={'ok':False,'execution_id':eid,'mode':mode,'status':'HELPER_FAILED','expected_version':expected,'error':'guest helper did not return valid JSON'}
    r.setdefault('execution_id',eid);r.setdefault('mode',mode);r.setdefault('expected_version',expected)
    state=Path('/var/lib/dozzle-update-pilot');state.mkdir(mode=0o700,exist_ok=True)
    history_file=state/'history.json';history=json.loads(history_file.read_text()) if history_file.exists() else []
    history.append(r.copy());history=history[-8:];history_file.write_text(json.dumps(history,indent=2));history_file.chmod(0o600)
    r['history']=history
    try:
        command(['flock','-w','60','/run/lock/node-version-publish.lock','pct','exec','120','--','python3','-c',PUBLISH],120,input=json.dumps(r))
        r.update(published=True,published_execution_id=eid)
    except Exception:r.update(ok=False,published=False,error='Map publication failed; protected operation result retained')
    r.pop('history',None);print(json.dumps(r))
if __name__=='__main__':
    try:main()
    except Exception as error:print(json.dumps({'ok':False,'published':False,'status':'PREFLIGHT_OR_TRANSPORT_FAILED','error':type(error).__name__}))
