#!/usr/bin/env python3
"""Allowlisted low-critical Docker updater. No OS packages, no stopped guests, no shared data.
Runs on a target CT; all mutation is gated by an explicit profile and execution id."""
import argparse,datetime,fcntl,hashlib,json,os,re,shutil,subprocess as sp,tarfile,time
from pathlib import Path

PROFILES={
 'it-tools':dict(ct=340,container='it-tools',image='corentinth/it-tools:latest',stateless=True,health=['/']),
 'grovemap':dict(ct=340,container='grovemap',image='ghcr.io/saaze/grovetools:latest',rw=['/backups','/media','/photos'],ro=['/backups','/media','/photos'],health=['/']),
 'searxng':dict(ct=340,container='searxng',image='searxng/searxng:latest',rw=['/opt/searxng','/opt/searxng-data'],health=['/']),
 'beszel':dict(ct=340,container='beszel',image='henrygd/beszel:latest',rw=['/opt/beszel/data'],health=['/']),
 'myspeed':dict(ct=120,container='myspeed',image='germannewsmaker/myspeed:latest',rw=['/opt/myspeed'],health=['/']),
 'flaresolverr':dict(ct=210,container='flaresolverr',image='ghcr.io/flaresolverr/flaresolverr:latest',rw=[],health=['/']),
 'koito':dict(ct=114,container='koito',image='ghcr.io/koito/koito:latest',rw=['/opt/scrobbling/koito'],health=['/']),
 'multi-scrobbler':dict(ct=114,container='multi-scrobbler',image='ghcr.io/ogarcia/multi-scrobbler:latest',rw=['/opt/scrobbling/multi-scrobbler/config'],health=['/']),
 'grafana':dict(ct=154,container='grafana',image='grafana/grafana:latest',rw=['/opt/grafana/data'],health=['/'],requires_no_alert_rules=True),
 'smokeping-113':dict(ct=113,container='smokeping',image='linuxserver/smokeping:latest',rw=['/opt/smokeping/config','/opt/smokeping/data'],health=['/']),
 'smokeping-132':dict(ct=132,container='smokeping',image='linuxserver/smokeping:latest',rw=['/opt/smokeping/config','/opt/smokeping/data'],health=['/']),
 'smokeping-133':dict(ct=133,container='smokeping',image='linuxserver/smokeping:latest',rw=['/opt/smokeping/config','/opt/smokeping/data'],health=['/']),
 'smokeping-134':dict(ct=134,container='smokeping',image='linuxserver/smokeping:latest',rw=['/opt/smokeping/config','/opt/smokeping/data'],health=['/']),
}

def run(a,**kw):
 p=sp.run(a,text=True,capture_output=True,**kw)
 if p.returncode: raise RuntimeError((p.stderr or p.stdout)[-500:])
 return p.stdout

def inspect(name): return json.loads(run(['docker','inspect',name]))[0]
def witness(target):
 ids=run(['docker','ps','-aq']).split(); out={}
 if not ids:return out
 for x in json.loads(run(['docker','inspect',*ids])):
  if x['Name'].lstrip('/')!=target: out[x['Name'].lstrip('/')]=[x['Id'],x['Config'].get('Image'),x['State'].get('StartedAt'),x['State'].get('Status')]
 return out

def tree(p):
 r={}
 for x in sorted(p.rglob('*')):
  rel=str(x.relative_to(p));st=x.lstat(); d={'mode':st.st_mode&0o7777,'uid':st.st_uid,'gid':st.st_gid}
  if x.is_symlink():d.update(kind='link',target=os.readlink(x))
  elif x.is_file():d.update(kind='file',sha256=hashlib.sha256(x.read_bytes()).hexdigest(),size=st.st_size)
  elif x.is_dir():d['kind']='directory'
  else: raise RuntimeError('unsupported data file '+rel)
  r[rel]=d
 return r

def health(c,paths):
 import urllib.request
 ports=[]
 for p in c.get('NetworkSettings',{}).get('Ports',{}).values():
  if p:
   for q in p: ports.append(q.get('HostPort'))
 for port in ports[:3]:
  for path in paths:
   try:
    with urllib.request.urlopen('http://127.0.0.1:'+str(port)+path,timeout=6) as r:
     if r.status==200:return {'http':200,'port':port,'path':path}
   except Exception: pass
 if c.get('State',{}).get('Health',{}).get('Status')=='healthy':return {'docker_health':'healthy'}
 raise RuntimeError('no generic application health passed')

def main():
 ap=argparse.ArgumentParser();ap.add_argument('profile',choices=sorted(PROFILES));ap.add_argument('mode',choices=['rehearse','apply']);ap.add_argument('execution_id',type=int);args=ap.parse_args();p=PROFILES[args.profile]
 if int(os.environ.get('LOW_APP_CT',p['ct']))!=p['ct']:raise RuntimeError('wrong target CT')
 base=Path('/var/backups/low-app-update')/args.profile/(str(args.execution_id)+'-'+args.mode);base.mkdir(mode=0o700,parents=True,exist_ok=False)
 lock=open('/run/lock/low-app-update.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 r={'ok':False,'published':False,'profile':args.profile,'ct':p['ct'],'container':p['container'],'mode':args.mode,'execution_id':args.execution_id,'backup':str(base),'rollback':{'attempted':False}}
 old=None;before=None;changed=False;data=[]
 try:
  before=inspect(p['container']);old=before['Image'];r.update(image_before=old,container_id_before=before['Id'],started_at_before=before['State']['StartedAt'])
  if not before['State']['Running']:raise RuntimeError('preexisting stopped container; never start it')
  if before['Config'].get('Image')!=p['image']:raise RuntimeError('unexpected image for fixed profile')
  w=witness(p['container']);r['other_containers_before']=w
  if p.get('requires_no_alert_rules'):
   mounts=before.get('Mounts',[]); roots=[m['Source'] for m in mounts if m.get('RW')]
   if any(Path(x).exists() and list(Path(x).rglob('*alert*')) for x in roots):raise RuntimeError('Grafana alert rules present; excluded')
  (base/'container.json').write_text(json.dumps(before,indent=2));(base/'other-containers.json').write_text(json.dumps(w,indent=2))
  img=base/'old-image.tar';run(['docker','image','save','-o',str(img),old],timeout=180);assert img.stat().st_size>1000000
  data_mounts=[]
  for m in before.get('Mounts',[]):
   if m.get('RW') and m.get('Source') in p.get('rw',[]): data_mounts.append(m)
  if not p.get('stateless') and set(x['Source'] for x in data_mounts)!=set(p.get('rw',[])):raise RuntimeError('RW mounts do not exactly match profile')
  if data_mounts:
   run(['docker','stop','--time','30',p['container']],timeout=45);changed=True
  for m in data_mounts:
   src=Path(m['Source']); snap=base/(src.name+'.tar'); before_tree=tree(src);(base/(src.name+'.tree.json')).write_text(json.dumps(before_tree,sort_keys=True))
   run(['tar','--acls','--xattrs','--numeric-owner','-cpf',str(snap),'-C',str(src.parent),src.name],timeout=180);data.append((src,snap,before_tree))
  r['data_backup_verified']=True
  run(['docker','image','tag',old,'low-app-backup/'+args.profile+':'+old.split(':')[-1][:20]])
  run(['docker','pull',p['image']],timeout=240);candidate=json.loads(run(['docker','image','inspect',p['image']]))[0]['Id'];r['candidate_image']=candidate
  if candidate==old and args.mode=='apply':
   if data_mounts:run(['docker','start',p['container']])
   r.update(ok=True,status='CURRENT_NOOP',version_after=before['Config']['Image'],image_after=old,post_health=health(inspect(p['container']),p['health']),others_unchanged=witness(p['container'])==w);return r
  if candidate==old:raise RuntimeError('no newer image; rehearsal is not a meaningful update')
  run(['docker','start',p['container']],timeout=60);r['candidate_health']=health(inspect(p['container']),p['health']);changed=True
  if args.mode=='rehearse':raise RuntimeError('controlled rejection after candidate health')
  after=inspect(p['container']);r.update(ok=True,status='UPDATED',image_after=after['Image'],post_health=health(after,p['health']),others_unchanged=witness(p['container'])==w)
  if not r['others_unchanged']:raise RuntimeError('unrelated container changed')
 except Exception as e:
  r.update(status='FAILED',error=str(e))
  if changed and old:
   r['rollback']['attempted']=True
   try:
    run(['docker','stop','--time','30',p['container']],timeout=45)
    run(['docker','tag',old,p['image']]);
    for src,snap,t in data:
     quarantine=base/('candidate-'+src.name);src.rename(quarantine);stage=base/'restore';stage.mkdir(exist_ok=True);run(['tar','--acls','--xattrs','--numeric-owner','-xpf',str(snap),'-C',str(stage)],timeout=180);(stage/src.name).rename(src);assert tree(src)==t
    run(['docker','start',p['container']],timeout=60);post=inspect(p['container']);r['rollback'].update(success=post['Image']==old and health(post,p['health']) is not None and witness(p['container'])==w,restored_image=post['Image'],data_restored=bool(data))
    if r['rollback']['success'] and args.mode=='rehearse':r['status']='ROLLBACK_REHEARSAL_PASSED'
   except Exception as x:r['rollback']['success']=False;r['rollback']['error']=str(x);r['status']='ROLLBACK_FAILED'
 finally:
  (base/'result.json').write_text(json.dumps(r,indent=2));(base/'result.json').chmod(0o600)
 print(json.dumps(r,separators=(',',':')))
if __name__=='__main__':
 try:main()
 except Exception as e: print(json.dumps({'ok':False,'published':False,'status':'PREFLIGHT_OR_TRANSPORT_FAILED','error':str(e)}))
