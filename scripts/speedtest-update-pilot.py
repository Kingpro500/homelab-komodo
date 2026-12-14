#!/usr/bin/env python3
"""Single-service update pilot. Only Speedtest Tracker/CT120 may be changed."""
import fcntl,hashlib,html,json,os,re,shlex,subprocess as sp,sys,time,urllib.request
from pathlib import Path

NAME='speedtest-tracker'; CT='120'; IMAGE='lscr.io/linuxserver/speedtest-tracker:latest'
PROJECT='pc6-ct120-monitoring'
COMPOSE='/opt/komodo/stacks/pc6-ct120-monitoring/pc6-ct120-monitoring/docker-compose.yml'
DATA=Path('/opt/speedtest-tracker')
def command(args,timeout=30,log=None,input=None):
    p=sp.run(args,text=True,input=input,capture_output=True,timeout=timeout)
    if log:
        log.write_text(p.stdout+'\n'+p.stderr);log.chmod(0o600)
    if p.returncode:raise RuntimeError('controlled command failed (exit '+str(p.returncode)+')')
    return p.stdout
def inspect():return json.loads(command(['docker','inspect',NAME]))[0]
def version():
    text=command(['docker','exec',NAME,'cat','/build_version'],10)
    match=re.search(r'Linuxserver.io version: (v\d+\.\d+\.\d+)',text)
    if not match:raise RuntimeError('application build version unavailable')
    return match[1]

def others():
    ids=command(['docker','ps','-aq']).split()
    fmt='{{json .Name}} {{json .Id}} {{json .Image}} {{json .State.StartedAt}} {{json .State.Status}}'
    rows=command(['docker','inspect','--format',fmt,*ids]).splitlines()
    out={};dec=json.JSONDecoder()
    for line in rows:
        vals=[]
        while line.strip():
            v,n=dec.raw_decode(line.lstrip());vals.append(v);line=line.lstrip()[n:]
        if vals[0]!='/speedtest-tracker':out[vals[0]]=vals[1:]
    return out
def database_health():
    import sqlite3
    with sqlite3.connect('file:'+str(DATA/'database.sqlite')+'?mode=ro',uri=True,timeout=5) as db:
        assert db.execute('PRAGMA quick_check').fetchone()[0]=='ok','SQLite integrity failure'
        count=db.execute('SELECT count(*) FROM results').fetchone()[0]
    return {'integrity':'ok','history_rows':count}
def health():
    with urllib.request.urlopen('http://127.0.0.1:8765/api/healthcheck',timeout=8) as response:
        data=json.load(response);assert response.status==200 and 'running' in data.get('message','').lower()
    with urllib.request.urlopen('http://127.0.0.1:8765/',timeout=8) as response:
        body=response.read().lower();assert response.status==200 and b'speedtest' in body
    return {'http_health':200,'http_page':200,'database':database_health()}
def data_tree(root=DATA):
    import stat
    result={}
    for f in sorted(root.rglob('*')):
        st=f.lstat();entry={'mode':stat.S_IMODE(st.st_mode),'uid':st.st_uid,'gid':st.st_gid}
        if f.is_symlink():entry.update(kind='link',target=os.readlink(f))
        elif f.is_file():entry.update(kind='file',sha256=hashlib.sha256(f.read_bytes()).hexdigest())
        elif f.is_dir():entry.update(kind='directory')
        else:raise RuntimeError('unsupported file type in application data')
        result[str(f.relative_to(root))]=entry
    return result
def check_measurement_idle():
    lines=command(['docker','top',NAME,'-eo','pid,comm'],10).splitlines()[1:]
    assert not any(line.split()[-1]=='speedtest' for line in lines if line.split()),'bandwidth measurement is active'

def await_health():
    for _ in range(12):
        try:return health()
        except Exception:time.sleep(2)
    raise RuntimeError('application health did not pass within retry window')
def guest(mode,eid,expected):
    os.umask(0o077)
    lock=open('/run/lock/speedtest-update-pilot.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    base=Path('/var/backups/speedtest-update-pilot');base.mkdir(mode=0o700,exist_ok=True)
    backup=base/(eid+'-'+mode);backup.mkdir(mode=0o700,exist_ok=False)
    r={'ok':False,'mode':mode,'execution_id':eid,'app':'Speedtest Tracker','ct':120,'expected_version':expected,'backup':str(backup),'rollback':{'attempted':False},'changed':False}
    stage='preflight';changed=False;before=None;old_image=None;witness=None;data_valid=False;candidate_started=False;tree_before=None
    compose=['docker','compose','-p',PROJECT,'-f',COMPOSE]
    try:
        before=inspect();old_image=before['Image'];witness=others()
        assert before['Config']['Image']==IMAGE,'unexpected image'
        assert before['State']['Running'],'Speedtest Tracker is not running'
        assert before['Config']['Labels']['com.docker.compose.project']==PROJECT
        mounts=before['Mounts']
        assert len(mounts)==1 and mounts[0]['Source']==str(DATA) and mounts[0]['Destination']=='/config' and mounts[0]['RW'],'unexpected application data mounts'
        assert DATA.is_dir() and not DATA.is_symlink() and not os.path.ismount(DATA),'data directory cannot be moved safely'
        assert DATA.stat().st_dev==backup.stat().st_dev,'backup must be on same filesystem for safe quarantine'
        for other in json.loads(command(['docker','inspect',*command(['docker','ps','-aq']).split()])):
            if other['Name']=='/'+NAME:continue
            assert not any(m.get('Source','')==str(DATA) or m.get('Source','').startswith(str(DATA)+'/') for m in other.get('Mounts',[])),'application data is shared by another container'
        check_measurement_idle()
        config=json.loads(command(compose+['config','--format','json']))
        svc=config['services'][NAME]
        actual_env=dict(x.split('=',1) for x in before['Config'].get('Env',[]) if '=' in x)
        assert all(actual_env.get(k)==str(v) for k,v in (svc.get('environment') or {}).items() if v is not None),'compose environment differs from running application'
        assert svc['image']==IMAGE and not svc.get('build') and not svc.get('depends_on') and not svc.get('network_mode'),'unexpected service dependencies'
        assert len(svc.get('volumes',[]))==1 and svc['volumes'][0]['source']==str(DATA) and svc['volumes'][0]['target']=='/config' and not svc['volumes'][0].get('read_only',False),'compose would change data mount'
        assert len(svc.get('ports',[]))==1 and str(svc['ports'][0]['published'])=='8765' and svc['ports'][0]['target']==80,'compose would change ports'
        for name,other in config['services'].items():
            if name!=NAME:
                assert NAME not in other.get('depends_on',{}),'dependent service exists'
                assert other.get('network_mode') not in ['service:speedtest-tracker','container:speedtest-tracker'],'shared network namespace dependency exists'
        r['version_before']=version();r['image_before']=old_image;r['pre_health']=health();r['history_rows_before']=r['pre_health']['database']['history_rows']
        # Protected backup contains target configuration only, never printed or committed.
        (backup/'container.json').write_text(json.dumps(before,indent=2))
        (backup/'compose-speedtest-tracker.json').write_text(json.dumps({'services':{NAME:svc}},indent=2))
        (backup/'compose-source.sha256').write_text(hashlib.sha256(Path(COMPOSE).read_bytes()).hexdigest())
        (backup/'other-containers.json').write_text(json.dumps(witness,indent=2))
        required=2*json.loads(command(['docker','image','inspect',old_image]))[0].get('Size',0)+4*sum(f.stat().st_size for f in DATA.rglob('*') if f.is_file() and not f.is_symlink())+512*1024*1024
        if sum(f.stat().st_size for f in base.rglob('*') if f.is_file() and not f.is_symlink())>4*1024**3:raise RuntimeError('protected backup budget reached; no backups are automatically deleted')
        if __import__('shutil').disk_usage(base).free<max(required,2*1024**3):raise RuntimeError('insufficient backup and rollback space')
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
        command(['docker','image','tag',old_image,'codex-backup/speedtest-tracker:'+old_image.split(':')[1][:16]],20,backup/'retain-image.log')
        r['image_backup']=str(image_backup);r['backup_verified']=True
        stage='pull';command(compose+['pull',NAME],120,backup/'pull.log')
        candidate=json.loads(command(['docker','image','inspect',IMAGE]))[0]['Id'];r['candidate_image']=candidate
        if candidate==old_image and mode=='apply':

            r['target_unchanged']=True
            r.update(ok=True,status='CURRENT_NOOP',version_after=version(),image_after=old_image,post_health=health(),others_unchanged=others()==witness)
            assert r['others_unchanged'],'another container changed during test'
            return r
        assert candidate!=old_image,'no newer image available for rollback rehearsal'
        stage='data-backup';changed=True;check_measurement_idle()
        command(['docker','stop','--time','30',NAME],40,backup/'stop-for-backup.log')
        stopped_db=database_health();tree_before=data_tree()
        (backup/'data-tree.json').write_text(json.dumps(tree_before,sort_keys=True))
        data_archive=backup/'application-data.tar'
        command(['tar','--acls','--xattrs','--numeric-owner','-cpf',str(data_archive),'-C',str(DATA.parent),DATA.name],60,backup/'data-backup.log')
        import tarfile
        with tarfile.open(data_archive) as archive:
            members=archive.getmembers()
            assert all(m.name==DATA.name or m.name.startswith(DATA.name+'/') for m in members),'unsafe archive paths'
            for member in members:
                key=member.name.removeprefix(DATA.name+'/').rstrip('/')
                if member.isfile():assert hashlib.sha256(archive.extractfile(member).read()).hexdigest()==tree_before[key]['sha256'],'data archive checksum mismatch'
        assert data_tree()==tree_before,'application data changed during offline backup'
        data_valid=True;r['data_backup_verified']=True;r['data_archive']=str(data_archive);r['backup_history_rows']=stopped_db['history_rows']
        stage='deploy';candidate_started=True
        command(compose+['up','-d','--no-deps','--pull','never',NAME],60,backup/'deploy.log')
        r['candidate_health']=await_health();r['candidate_version']=version()
        assert r['candidate_version']==expected,'image version does not match latest official release'
        assert r['candidate_health']['database']['history_rows']>=r['backup_history_rows'],'measurement history was lost during update'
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
                if candidate_started:
                    assert data_valid,'a verified data archive is required for rollback'
                    command(['docker','stop','--time','30',NAME],40,backup/'stop-for-rollback.log')
                    quarantine=backup/'candidate-data-preserved'
                    assert not quarantine.exists(),'quarantine path already exists'
                    restore_stage=backup/'restore-staging';restore_stage.mkdir(mode=0o700)
                    command(['tar','--acls','--xattrs','--numeric-owner','-xpf',str(data_archive),'-C',str(restore_stage)],60,backup/'restore-data.log')
                    assert data_tree(restore_stage/DATA.name)==tree_before,'staged restore differs from verified backup'
                    DATA.rename(quarantine)
                    (restore_stage/DATA.name).rename(DATA)
                    assert data_tree()==tree_before,'restored data tree differs from verified backup'
                    r['rollback']['data_restored']=True;r['rollback']['restored_tree_verified']=True
                command(compose+['up','-d','--no-deps','--pull','never',NAME],60,backup/'rollback.log')
                r['post_health']=await_health();current=inspect();r['version_after']=version();r['image_after']=current['Image']
                r['others_unchanged']=others()==witness
                good=current['Image']==old_image and r['version_after']==r['version_before'] and r['others_unchanged']
                good=good and (not candidate_started or (r['rollback'].get('restored_tree_verified') and r['post_health']['database']['history_rows']==r['backup_history_rows']))
                r['rollback'].update(success=good,restored_image=current['Image'],history_rows=r['post_health']['database']['history_rows'])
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
 rows+='<tr>'+''.join('<td>'+esc(item.get(k,''))+'</td>' for k in ['execution_id','mode','status','version_before','candidate_version','version_after'])+'<td>'+esc(item.get('rollback',{}).get('success','Ikke nødvendig'))+'; data gjenopprettet: '+esc(item.get('rollback',{}).get('data_restored','Ikke nødvendig'))+'</td></tr>'
block='<section id="speedtest-auto-update-pilot" class="notice" data-execution-id="'+esc(eid)+'"><h2>Speedtest Tracker — autooppdateringsprøve</h2><p>CT120 · n8n '+esc(eid)+' · '+esc(r['status'])+'. Imagebackup kontrollert: '+esc(r.get('backup_verified',False))+'; databackup: '+esc(r.get('data_backup_verified','Ikke nødvendig ved ingen oppdatering'))+'. Andre containere uendret: '+esc(r.get('others_unchanged',False))+'.</p><p>Helsesjekk: appens dokumenterte HTTP-endepunkt, appside, SQLite-integritet og antall måleresultater. Den første kjøringen avviser oppdateringen med vilje for å teste automatisk tilbakeføring; n8n skal da vise feil selv om tilbakeføringen er bestått.</p><table><thead><tr><th>Kjøring</th><th>Modus</th><th>Resultat</th><th>Før</th><th>Forsøkt</th><th>Etter</th><th>Tilbakeføring bestått</th></tr></thead><tbody>'+rows+'</tbody></table><p><a href="https://docs.speedtest-tracker.dev/other/health-check">Utgiverens helsesjekk</a> · <a href="https://github.com/alexjustesen/speedtest-tracker/releases/latest">Offisiell utgave</a>. Beskyttet backup beholdes på CT120; ingen hemmeligheter publiseres her.</p></section>'
pat=r'<section id="speedtest-auto-update-pilot"[^>]*>.*?</section>'
if re.search(pat,s,re.S):s=re.sub(pat,lambda m:block,s,flags=re.S)
else:
 m=re.search(r'<section id="daily-auto-overview"[^>]*>.*?</section>',s,re.S)
 if m:s=s[:m.end()]+block+s[m.end():]
 else:s=s.replace('</main>',block+'</main>')
def update(m):
 row=m[0];c=re.findall(r'<td>(.*?)</td>',row,re.S)
 if len(c)==4 and html.unescape(re.sub('<[^>]*>','',c[0])).strip()=='speedtest-tracker · CT120' and r.get('version_after'):
  current=r.get('post_health') and r['version_after']==r['expected_version']
  c[1]=esc(r['version_after']);c[2]='<span class="'+('v-current' if current else 'v-new')+'">'+esc(r['expected_version'])+'</span>'
  c[3]='lscr.io/linuxserver/speedtest-tracker:latest · oppdateringspilot n8n '+esc(eid)
  return row[:row.index('<td>')]+''.join('<td>'+x+'</td>' for x in c)+'</tr>'
 if len(c)!=7 or not c[0].startswith('speedtest-tracker<small>') or not c[1].startswith('pc6 / 120'):return row
 v=r.get('version_after');latest=r.get('expected_version')
 if not v:return row
 current=r.get('post_health') and v==latest
 c[2]='<span class="'+('v-current' if current else 'v-installed')+'">'+esc(v)+'</span>'
 c[3]='<a class="'+('v-current' if current else 'v-new')+'" href="https://github.com/alexjustesen/speedtest-tracker/releases/tag/'+esc(latest)+'">'+esc(latest)+'</a>'
 c[4]='Siste kontrollerte utgave' if current else 'Utdatert'
 c[6]=re.sub(r'<p>Speedtest Tracker oppdateringspilot.*?</p>','',c[6],flags=re.S)+'<p>Speedtest Tracker oppdateringspilot: n8n '+esc(eid)+', direkte appversjonskommando og helsesjekk. Risiko vurderes separat.</p>'
 if r.get('status')=='UPDATED':
  c[5]=re.sub(r'<span class="risk-[^"]*">.*?</span>','<span class="risk-unknown">Uavklart etter oppdatering</span>',c[5],count=1,flags=re.S)
  c[5]=re.sub(r'<p>Speedtest Tracker sikkerhetsstatus.*?</p>','',c[5],flags=re.S)+'<p>Speedtest Tracker sikkerhetsstatus: tidligere pakkevarsler og risikovurdering må kontrolleres mot ny appversjon. Ingen risiko er automatisk friskmeldt.</p>'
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
s=s.replace('Ingen apper er oppdatert, startet på nytt eller installert.','Versjonskontrollen installerer ingen oppdateringer. En separat Speedtest Tracker-pilot utfører avgrenset oppdatering med backup, helsesjekk og automatisk tilbakeføring; resultat vises øverst.')
p.write_text(s)
subprocess.run(['/usr/local/sbin/nettkart-publish','Speedtest Tracker oppdateringspilot '+r['status']+' n8n '+eid,'--av','hermes'],check=True,stdout=sys.stderr)
with urllib.request.urlopen('http://10.0.0.124:3020/appversjoner.html',timeout=10) as response:live=response.read().decode()
assert 'id="speedtest-auto-update-pilot" class="notice" data-execution-id="'+eid+'"' in live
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
    operation_lock=open('/run/lock/speedtest-tracker-update-orchestrator.lock','w');fcntl.flock(operation_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    with urllib.request.urlopen('https://github.com/alexjustesen/speedtest-tracker/releases/latest',timeout=15) as response:expected=response.url.rsplit('/',1)[1]
    assert re.fullmatch(r'v\d+\.\d+\.\d+',expected),'latest official version unavailable'
    p=sp.run(['pct','exec',CT,'--','python3','/usr/local/sbin/speedtest-update-pilot.py','--guest',mode,eid,expected],text=True,capture_output=True,timeout=360)
    try:r=json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:r={'ok':False,'execution_id':eid,'mode':mode,'status':'HELPER_FAILED','expected_version':expected,'error':'guest helper did not return valid JSON'}
    r.setdefault('execution_id',eid);r.setdefault('mode',mode);r.setdefault('expected_version',expected)
    state=Path('/var/lib/speedtest-update-pilot');state.mkdir(mode=0o700,exist_ok=True)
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
