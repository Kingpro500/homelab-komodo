#!/usr/bin/env python3
"""Bounded inventory and version checks; no application changes."""
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import shlex
import subprocess as sp
import sys
import urllib.request
import urllib.parse
from pathlib import Path

NODES={'pc6':'10.0.0.120','pc7':'10.0.0.107','pc8':'10.0.0.102','pc9':'10.0.0.103'}
def persist_apt_refresh_evidence(record,result,base=None):
 import os,tempfile,fcntl
 from pathlib import Path
 assert result.get('ok') is True and result.get('published') is True,'unverified collection cannot be evidence'
 assert str(result.get('published_execution_id'))==str(record['execution_id']),'collection execution mismatch'
 assert record['node'] in ['pc6','pc7','pc8','pc9'] and str(record['execution_id']).isdigit()
 assert record['checked_ct']==record['expected_ct']==len(record['rows']) and not record['errors'],'incomplete collection'
 rows={str(g['ct']):{'apt_refresh_ok':g.get('apt_refresh_ok') is True,'errors':g.get('errors',[])} for g in record['rows']}
 assert len(rows)==record['checked_ct'],'duplicate collection target'
 evidence={'schema':1,'node':record['node'],'execution_id':str(record['execution_id']),'checked':record['checked'],'published':True,'ct':rows}
 base=Path(base) if base is not None else Path('/var/lib/node-version-check')
 base.mkdir(mode=0o700,exist_ok=True);assert not base.is_symlink() and base.stat().st_uid==os.geteuid() and base.stat().st_mode&0o077==0,'unsafe evidence directory'
 with (base/'.lock').open('a') as lock:
  os.chmod(base/'.lock',0o600);fcntl.flock(lock,fcntl.LOCK_EX)
  target=base/(record['node']+'.json')
  with tempfile.NamedTemporaryFile(mode='w',dir=base,prefix=record['node']+'-',delete=False) as f:
   json.dump(evidence,f);f.flush();os.fsync(f.fileno());tmp=Path(f.name)
  tmp.chmod(0o600);tmp.replace(target)
 return evidence

NODE,EID=sys.argv[1:]
if NODE not in NODES or not EID.isdecimal():
    raise SystemExit('invalid fixed node or execution ID')
HERE=Path(__file__).resolve().parent
PROJECTS=json.loads((HERE/'node-version-projects.json').read_text())
def run(args,timeout=60,input=None):
    p=sp.run(args,input=input,text=True,capture_output=True,timeout=timeout)
    if p.returncode: raise RuntimeError('command failed: '+p.stderr[-250:])
    return p.stdout
def host(args,timeout=60):
    return run(args if NODE=='pc6' else ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','root@'+NODES[NODE],shlex.join(args)],timeout)

BINARY_COMMANDS={'postgres': ['postgres', '--version'], 'redis': ['redis-server', '--version'], 'nginx': ['nginx', '-v'], 'prometheus': ['/bin/prometheus', '--version'], 'alertmanager': ['/bin/alertmanager', '--version'], 'blackbox-exporter': ['/bin/blackbox_exporter', '--version'], 'node-exporter': ['/bin/node_exporter', '--version'], 'grafana': ['grafana', 'server', '-v'], 'alloy': ['alloy', '--version'], 'clickhouse-server': ['clickhouse', '--version'], 'kopia': ['kopia', '--version'], 'mysql': ['mysqld', '--version'], 'step-ca': ['step-ca', 'version'], 'ntopng': ['ntopng', '--version'], 'uptime-kuma': ['node', '-p', 'require("/app/package.json").version'], 'myspeed': ['node', '-p', 'require("/myspeed/package.json").version'], 'watchtower': ['/watchtower', '--version'], 'komodo-core': ['core', '--version'], 'komodo-periphery': ['periphery', '--version'], 'n8n': ['n8n', '--version']}
try:
    BASELINE=json.loads(run(["pct","exec","120","--","python3","-c","import subprocess,re,html,json\ns=subprocess.check_output(['git','-C','/opt/moved-services/nettkart-repo','show','70dddd4:docs/network-map/appversjoner.html'],text=True)\nout={}\nplain=lambda x:html.unescape(re.sub('<[^>]*>','',x.split('<small>')[0])).strip()\nfor row in re.findall(r'<tr\\b[^>]*>.*?</tr>',s,re.S):\n c=re.findall(r'<td>(.*?)</td>',row,re.S)\n if len(c)!=7 or '<small>Docker</small>' not in c[0]:continue\n place=re.fullmatch(r'(pc[0-9]+) / ([0-9]+)',plain(c[1]));d=re.search(r'sha256:[0-9a-f]{64}',c[6]);v=plain(c[2])\n if place and d and re.search(r'[0-9]',v) and v not in ['20.04','22.04','24.04']:\n  out[place[1]+'/'+place[2]+'/'+plain(c[0])]={'version':v,'digest':d[0]}\nprint(json.dumps(out))\n"],15))
except Exception:
    BASELINE={}

PROBE=r'''
printf 'NATIVE\n'
printf 'Docker Engine|'; docker version --format '{{.Server.Version}}' 2>/dev/null || true
printf '\nDocker Compose|'; docker compose version --short 2>/dev/null || true
printf '\nKomodo Periphery|'; for f in /usr/local/bin/periphery /usr/bin/periphery /etc/komodo/periphery; do if [ -f "$f" ] && [ -x "$f" ]; then timeout 3 "$f" --version 2>/dev/null; break; fi; done
printf '\nTailscale|'; tailscale version 2>/dev/null | head -1
printf '\nAPT\n'; if command -v apt-get >/dev/null; then timeout 25 apt-get update -qq >/dev/null 2>&1; printf '\nAPT_REFRESH_EXIT:%s\n' "$?"; apt-get -s upgrade 2>&1; printf '\nAPT_EXIT:%s\n' "$?"; fi
printf 'AGE\n'; find /var/lib/apt/lists -maxdepth 1 -type f -printf '%T@\n' 2>/dev/null | sort -nr | head -1
printf 'DOCKER\n'; if command -v docker >/dev/null; then ids=$(docker ps -q); if [ -n "$ids" ]; then docker inspect --format '{{json .Name}} {{json .Config.Image}} {{json .Image}} {{json (index .Config.Labels "org.opencontainers.image.version")}} {{json (index .Config.Labels "org.label-schema.version")}}' $ids; printf '\nIMAGEDIGESTS\n'; image_ids=$(docker inspect --format '{{.Image}}' $ids | sort -u); docker image inspect --format '{{json .Id}} {{json .RepoDigests}}' $image_ids; fi; fi
'''
def guest(g):
    ct=str(g['vmid']); result={'ct':ct,'name':g.get('name',''),'apps':[],'errors':[]}
    try:
        out=host(['pct','exec',ct,'--','sh','-c',PROBE],65)
        native,rest=out.split('\nAPT\n',1)
        apt,rest=rest.split('AGE\n',1)
        age,docker=rest.split('DOCKER\n',1)
        result['apt_candidates']=[x for x in apt.splitlines() if x.startswith('Inst ')]
        result['apt_refresh_ok']='APT_REFRESH_EXIT:0' in apt
        result['apt_ok']='APT_EXIT:0' in apt and result['apt_refresh_ok']
        result['warnings']=[] if result['apt_refresh_ok'] else ['Pakkelister kunne ikke oppfriskes; kandidater er uavklart']
        try: result['apt_list_age_days']=round((dt.datetime.now(dt.timezone.utc).timestamp()-float(age.strip()))/86400,1)
        except ValueError: result['apt_list_age_days']=None
        # Metadata age is explicit: cached simulations are never called fresh repository checks.
        for line in native.splitlines():
            name,sep,value=line.partition('|')
            if sep and value.strip():
                m=re.search(r'v?\d+\.\d+(?:\.[\w.+~-]+)?',value)
                if m: result['apps'].append({'name':name,'version':m[0],'kind':'Systemtjeneste','image':'','project':{'Docker Engine':'moby/moby','Docker Compose':'docker/compose','Komodo Periphery':'moghtech/komodo','Tailscale':'tailscale/tailscale'}[name]})
        dec=json.JSONDecoder()
        docker,_,image_lines=docker.partition('\nIMAGEDIGESTS\n')
        image_digests={}
        for line in image_lines.splitlines():
            if not line.strip():continue
            key,end=dec.raw_decode(line.lstrip()); image_digests[key]=json.loads(line.lstrip()[end:]) or []
        for line in docker.splitlines():
            vals=[]
            while line.strip():
                v,n=dec.raw_decode(line.lstrip()); vals.append(v); line=line.lstrip()[n:]
            if len(vals)!=5: raise RuntimeError('invalid Docker metadata')
            name,image,digest,label,schema=vals
            repo=image.split('@')[0]; tag=repo.rsplit(':',1)[1] if ':' in repo.split('/')[-1] else ''
            if tag: repo=repo.rsplit(':',1)[0]
            version=label or schema or (tag if re.fullmatch(r'v?\d+\.\d+(?:\.[\w.+~-]+)?',tag) else 'Uavklart')
            name=name.lstrip('/')
            evidence='Image-metadata eller eksplisitt tag'
            if version in ['20.04','22.04','24.04'] or not re.search(r'\d+\.\d+',str(version)):version='Uavklart'
            project=PROJECTS.get(repo)
            if repo in ['node','python','alpine']:
                version='Appversjon uavklart (runtime/baseimage)';project=None
            else:
                cmd=BINARY_COMMANDS.get(repo.rsplit('/',1)[-1])
                if cmd:
                    try:
                        actual=host(['pct','exec',ct,'--','sh','-c',shlex.join(['docker','exec',name,*cmd])+' 2>&1'],10)
                        match=re.search(r'(?<!\w)v?\d+\.\d+(?:\.[\w+~.-]+)?',actual)
                        if match:version=match[0];evidence='Direkte appversjonskommando'
                    except Exception:pass
                old=BASELINE.get(NODE+'/'+ct+'/'+name)
                if old and old['digest']==digest and evidence!='Direkte appversjonskommando':
                    version=old['version'];evidence='Tidligere direkte kontroll; uendret kryptografisk image-digest'
            # Publisher's release tag and latest tag independently expose this exact OCI index.
            # Evidence: https://hub.docker.com/v2/repositories/corentinth/it-tools/tags/2024.10.22-7ca5933 (2026-12-13).
            if repo=='corentinth/it-tools' and digest=='sha256:8b8128748339583ca951af03dfe02a9a4d7363f61a216226fc28030731a5a61f':
                version='2024.10.22-7ca5933';evidence='Utgiverens versjonstag har identisk kryptografisk OCI-index som kjørende image'
            result['apps'].append({'name':name,'version':version,'kind':'Docker','image':image,'digest':digest,'repo_digests':image_digests.get(digest,[]),'project':project,'version_evidence':evidence})
    except Exception as e: result['errors'].append(str(e)[:250])
    return result
def release(project):
    url='https://github.com/'+project+'/releases/latest'
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Homelab-version-check'}),timeout=15) as r:
            final=r.url
        if '/releases/tag/' not in final: raise RuntimeError('no release redirect')
        return {'latest':final.split('/releases/tag/')[-1],'source':final}
    except Exception as e: return {'latest':'Uavklart','source':url,'error':str(e)[:120]}
def get(url,headers={}):
 q=urllib.request.Request(url,headers={'User-Agent':'Codex-readonly-version-audit',**headers})
 with urllib.request.urlopen(q,timeout=22) as r:return json.load(r)
def inspect(image):
 try:
  ref=image.split('@')[0];tag=ref.rsplit(':',1)[-1] if ':' in ref.split('/')[-1] else 'latest';repo=ref.rsplit(':',1)[0] if ':' in ref.split('/')[-1] else ref
  host=None
  for registry in ['ghcr.io','lscr.io','docker.gitea.com']:
   if repo.startswith(registry+'/'):host=registry;repo=repo[len(registry)+1:];break
  if host is None:
   repo=repo.removeprefix('docker.io/');repo=('library/'+repo) if '/' not in repo else repo
   url='https://hub.docker.com/v2/repositories/'+repo+'/tags/'+urllib.parse.quote(tag,safe='')
   info=get(url)
   return {'image':image,'remote_manifest':info.get('digest'),'source':url,'remote_updated':info.get('last_updated'),'tag':tag}
  url='https://'+host+'/v2/'+repo+'/manifests/'+urllib.parse.quote(tag,safe='')
  headers={'Accept':'application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'}
  try:
   with urllib.request.urlopen(urllib.request.Request(url,headers=headers,method='HEAD'),timeout=12) as response:
    return {'image':image,'remote_manifest':response.headers.get('Docker-Content-Digest'),'source':url,'tag':tag}
  except urllib.error.HTTPError as error:
   if error.code!=401:raise
   challenge=error.headers.get('WWW-Authenticate','')
  parts=dict(re.findall(r'(realm|service|scope)="([^"]+)"',challenge))
  realm=parts['realm']; parsed=urllib.parse.urlparse(realm)
  if parsed.scheme!='https' or parsed.hostname not in [host,'ghcr.io','auth.docker.io']:raise ValueError('unsupported public registry auth realm')
  token=get(realm+'?'+urllib.parse.urlencode({k:v for k,v in parts.items() if k!='realm'}))
  headers['Authorization']='Bearer '+(token.get('token') or token['access_token'])
  with urllib.request.urlopen(urllib.request.Request(url,headers=headers,method='HEAD'),timeout=12) as response:
   return {'image':image,'remote_manifest':response.headers.get('Docker-Content-Digest'),'source':url,'tag':tag}
 except Exception as error:return {'image':image,'error':str(error)[:150]}


def numbers(s):
    m=re.search(r'\d+\.\d+(?:\.\d+)?',s)
    return tuple(map(int,m[0].split('.'))) if m else None
inv=json.loads(host(['pvesh','get','/cluster/resources','--type','vm','--output-format','json']))
guests=[g for g in inv if g.get('node')==NODE and g.get('type')=='lxc' and g.get('status')=='running' and g['vmid'] not in (200,203)]
with cf.ThreadPoolExecutor(max_workers=5) as ex: rows=list(ex.map(guest,guests))
projects=sorted({a['project'] for r in rows for a in r['apps'] if a.get('project')})
with cf.ThreadPoolExecutor(max_workers=6) as ex: releases=dict(zip(projects,ex.map(release,projects)))
images=sorted({a['image'] for r in rows for a in r['apps'] if a['image']})
with cf.ThreadPoolExecutor(max_workers=6) as ex: registries=dict(zip(images,ex.map(inspect,images)))
official_versions={}
for official_repo in ['postgres','mysql']:
    if not any(image.split(':')[0].removeprefix('docker.io/').removeprefix('library/')==official_repo for image in images):continue
    source='https://hub.docker.com/_/'+official_repo
    try:
        tags=get('https://hub.docker.com/v2/repositories/library/'+official_repo+'/tags?page_size=100&ordering=last_updated')['results']
        versions=[tag['name'] for tag in tags if re.fullmatch(r'\d+\.\d+(?:\.\d+)?',tag['name'])]
        if not versions:raise ValueError('no numeric stable official tags')
        official_versions[official_repo]={'latest':max(versions,key=numbers),'source':source}
    except Exception as error:official_versions[official_repo]={'latest':'Uavklart','source':source,'error':str(error)[:120]}

for r in rows:
    for a in r['apps']:
        if a['image']:
            reg=registries[a['image']]
            a['registry_error']=reg.get('error','')
            a['remote_manifest']=reg.get('remote_manifest')
            a['image_update']=bool(reg.get('remote_manifest') and a.get('repo_digests') and reg['remote_manifest'] not in [x.split('@')[-1] for x in a['repo_digests']])
            a['registry_checked']=bool(reg.get('remote_manifest'))
        a.update(releases.get(a.get('project'),{'latest':'Uavklart','source':''}))
        official_repo=a['image'].split(':')[0].removeprefix('docker.io/').removeprefix('library/')
        if official_repo in official_versions:a.update(official_versions[official_repo])
        v,n=numbers(a['version']),numbers(a['latest'])
        a['status']='outdated' if v and n and n>v else 'current' if v and n and n==v and not a.get('image_update') and not re.search(r'(alpha|beta|rc|dev|modif|dirty|nightly|snapshot)',a['version'],re.I) else 'unknown'
record={'node':NODE,'execution_id':EID,'checked':dt.datetime.now(dt.timezone.utc).isoformat(),'expected_ct':len(guests),'checked_ct':len(rows),'docker_count':sum(a['kind']=='Docker' for r in rows for a in r['apps']),'rows':rows,'errors':[f"CT{r['ct']}: {e}" for r in rows for e in r['errors']]}
payload=json.dumps(record,ensure_ascii=False)
publish_code=r'''
import sys,json,re,html,subprocess,urllib.request
from pathlib import Path
r=json.loads(sys.stdin.read()); node=r['node']; eid=r['execution_id']; esc=lambda x:html.escape(str(x),quote=True)
repo=Path('/opt/moved-services/nettkart-repo'); source=repo/'docs/network-map/appversjoner.html'
def git(*a): return subprocess.check_output(['git','-C',str(repo),*a],text=True).strip()
if git('status','--short'): raise SystemExit('map source dirty')
s=source.read_text(); tid='automatic-versions-'+node
apps={(str(g['ct']),a['name']):a for g in r['rows'] for a in g['apps']}
def update(m):
 row=m[0]; cells=re.findall(r'<td>(.*?)</td>',row,re.S)
 if len(cells)!=7:return row
 plain=lambda x:html.unescape(re.sub('<[^>]+>','',x.split('<small>')[0])).strip()
 place=re.match(re.escape(node)+r' / (\d+)',plain(cells[1]))
 if not place:return row
 a=apps.get((place[1],plain(cells[0])))
 if not a:return row
 color='v-new' if a['status']=='outdated' else 'v-current' if a['status']=='current' else 'v-unknown'
 cells[2]='<span class="'+('v-current' if a['status']=='current' else 'v-installed')+'">'+esc(a['version'])+'</span>'
 cells[3]='<a class="'+color+'" href="'+esc(a['source'])+'">'+esc(a['latest'])+'</a>' if a['source'] else esc(a['latest'])
 cells[4]={'outdated':'Utdatert','current':'Siste kontrollerte utgave','unknown':'Uavklart'}[a['status']]
 cells[6]=re.sub(r'<p>(?:Automatisk kontroll .*?|Direkte appversjonskommando|Tidligere direkte kontroll; uendret kryptografisk image-digest|Image-metadata eller eksplisitt tag|Direkte lokal versjonskontroll)</p>','',cells[6],flags=re.S)
 cells[6]+='<p>'+esc(a.get('version_evidence','Direkte lokal versjonskontroll'))+'</p>'
 cells[6]+='<p>Automatisk kontroll '+esc(r['checked'])+' · n8n '+esc(eid)+'. Image-metadata eller eksplisitt tag; nyeste fra utgiver. Risiko vurderes separat.</p>'
 row=re.sub(r'data-status="[^"]*"','data-status="'+a['status']+'"',row,count=1)
 return row[:row.index('<td>')]+''.join('<td>'+c+'</td>' for c in cells)+'</tr>'
# Touch only matching rows; keep security cells intact.
s=re.sub(r'<tr\b[^>]*>.*?</tr>',update,s,flags=re.S)

main=re.search(r'<table id="versions">.*?</table>',s,re.S)
if main:
 active=re.findall(r'<tr\b(?=[^>]*data-state="running")[^>]*>.*?</tr>',main[0],re.S)
 outdated=sum('data-status="outdated"' in x for x in active)
 current=sum('data-status="current"' in x for x in active)
 s=re.sub(r'(<b class="v-new">)\d+(</b>aktive med nyere utgave)',lambda m:m[1]+str(outdated)+m[2],s)
 s=re.sub(r'(<b class="v-current">)\d+(</b>aktive på siste kontrollerte)',lambda m:m[1]+str(current)+m[2],s)
 s=re.sub(r'<p>Aktive oppføringer med nyere utgave:.*?</p>','<p>Antall over beregnes fra versjonstabellen ved hver automatisk publisering. Samme app på flere CT-er telles per installasjon.</p>',s,flags=re.S)
s=s.replace('Dette er en datert kontroll, utført direkte uten Hermes-jobber og n8n.','Grunnkontrollen suppleres nå av automatiske n8n-kontroller. Ferskt tidspunkt, kjørings-ID og dekning vises per node nedenfor. Andre oppføringer beholder tidspunktet fra grunnkontrollen.')

body=''
for g in r['rows']:
 age=g.get('apt_list_age_days'); apt=str(len(g.get('apt_candidates',[]))) if g.get('apt_ok') else 'Uavklart'
 body+='<tr><td>CT'+esc(g['ct'])+' '+esc(g['name'])+'</td><td>'+esc(apt)+' APT-kandidater</td><td>Pakkelister: '+esc(age)+' døgn (lokal simulering)</td><td>'+esc('; '.join(g['errors']+g.get('warnings',[])))+'</td></tr>'
 for a in g['apps']:
  color='red' if a['status']=='outdated' else 'green' if a['status']=='current' else 'inherit'
  body+='<tr><td>'+esc(a['name'])+' · CT'+esc(g['ct'])+'</td><td>'+esc(a['version'])+'</td><td><a style="color:'+color+'" href="'+esc(a['source'])+'">'+esc(a['latest'])+'</a></td><td>'+esc(a.get('image',''))+' '+esc('Avvikende image for samme tag; alder må bekreftes' if a.get('image_update') else 'Registry lest' if a.get('registry_checked') else a.get('registry_error',''))+'</td></tr>'
block='<section id="'+tid+'" data-execution-id="'+esc(eid)+'"><h2>Automatisk versjonskontroll '+esc(node)+'</h2><p>n8n '+esc(eid)+' · '+esc(r['checked'])+' · '+str(r['checked_ct'])+'/'+str(r['expected_ct'])+' kjørende CT · '+str(r['docker_count'])+' Docker-containere. Uavklart betyr ikke oppdatert. Ingen apper endret.</p><table><thead><tr><th><button type="button" onclick="sortAutomaticVersions(this)">App / CT</button></th><th><button type="button" onclick="sortAutomaticVersions(this)">Installert / kandidater</button></th><th><button type="button" onclick="sortAutomaticVersions(this)">Nyeste / listealder</button></th><th><button type="button" onclick="sortAutomaticVersions(this)">Image / feil</button></th></tr></thead><tbody>'+body+'</tbody></table></section>'
pat=r'<section id="'+tid+r'"[^>]*>.*?</section>'
if re.search(pat,s,re.S): s=re.sub(pat,lambda m:block,s,flags=re.S)
else:s=s.replace('</main>',block+'</main>') if '</main>' in s else s.replace('</body>',block+'</body>')
sort_script='<script id="automatic-version-sort">function sortAutomaticVersions(b){const th=b.closest("th"),t=b.closest("table"),i=th.cellIndex,asc=th.getAttribute("aria-sort")!=="ascending";t.querySelectorAll("th").forEach(h=>h.setAttribute("aria-sort","none"));th.setAttribute("aria-sort",asc?"ascending":"descending");Array.from(t.tBodies[0].rows).sort((a,c)=>a.cells[i].textContent.localeCompare(c.cells[i].textContent,"nb",{numeric:true,sensitivity:"base"})*(asc?1:-1)).forEach(r=>t.tBodies[0].appendChild(r));}</script>'
if 'id="automatic-version-sort"' not in s:s=s.replace('</body>',sort_script+'</body>')
source.write_text(s)
subprocess.run(['/usr/local/sbin/nettkart-publish','Automatisk versjonskontroll '+node+' n8n '+eid,'--av','codex'],check=True,stdout=sys.stderr)
with urllib.request.urlopen('http://10.0.0.124:3020/appversjoner.html',timeout=10) as f: live=f.read().decode()
if 'id="'+tid+'" data-execution-id="'+eid+'"' not in live:raise SystemExit('fresh published ID missing')
print(json.dumps({'ok':not r['errors'],'published':True,'published_execution_id':eid,'expected_ct':r['expected_ct'],'checked_ct':r['checked_ct'],'docker_count':r['docker_count'],'apt_fresh_ct':sum(bool(g.get('apt_refresh_ok')) for g in r['rows']),'warnings':['CT'+g['ct']+': '+w for g in r['rows'] for w in g.get('warnings',[])],'errors':r['errors']},ensure_ascii=False))
'''
try:
    out=run(['flock','-w','90','/run/lock/node-version-publish.lock','pct','exec','120','--','python3','-c',publish_code],210,payload)
    result=json.loads(out.strip().splitlines()[-1])
    from node_version_notifications import notify
    result['notification']=notify(record)
    if result.get('ok'):
        persist_apt_refresh_evidence(record,result)
    print(json.dumps(result,ensure_ascii=False))
    if not result.get('ok'):
        sys.exit(1)
except Exception as e:
    print(json.dumps({'ok':False,'published':False,'published_execution_id':EID,'error':str(e)[:300]}))
    sys.exit(1)
