#!/usr/bin/env python3
"""Fixed-profile Docker updates with verified offline backup and exercised rollback."""
import fcntl,hashlib,json,os,re,shutil,sqlite3,subprocess as sp,sys,tarfile,time,urllib.request
from pathlib import Path
PROFILES=json.loads(Path(__file__).with_name('low-app-profiles.json').read_text())
def run(a,timeout=60,log=None):
 p=sp.run(a,text=True,capture_output=True,timeout=timeout)
 if log:Path(log).write_text(p.stdout+'\n'+p.stderr)
 if p.returncode:raise RuntimeError('fixed command failed; protected logs retained')
 return p.stdout

def digest_file(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def tree(p):
 import stat
 out={}
 for f in [p,*sorted(p.rglob('*'))] if p.is_dir() else [p]:
  st=f.lstat();v={'mode':stat.S_IMODE(st.st_mode),'uid':st.st_uid,'gid':st.st_gid}
  if f.is_symlink():v.update(kind='link',target=os.readlink(f))
  elif f.is_file():v.update(kind='file',sha256=digest_file(f),size=st.st_size)
  elif f.is_dir():v['kind']='directory'
  else:raise RuntimeError('unsupported app-data file type')
  out['.' if f==p else str(f.relative_to(p))]=v
 return out

def root_guard(root,backup_root):
 root=Path(root);backup_root=Path(backup_root)
 assert root.exists() and not root.is_symlink() and not os.path.ismount(root),'unsafe data mount root'
 assert backup_root.exists() and not backup_root.is_symlink() and not os.path.ismount(backup_root),'unsafe backup root'
 assert root.stat().st_dev==backup_root.stat().st_dev,'data and backup require same filesystem for atomic restore'
 return root

def atomic_restore_roots(prepared,journal_path):
 journal=[]
 def record(item):
  journal.append(item);journal_path.write_text(json.dumps(journal));
  with journal_path.open('rb') as f:os.fsync(f.fileno())
 try:
  for src,staged,quarantine,expected in prepared:
   root_guard(src,quarantine.parent)
   assert staged.stat().st_dev==src.stat().st_dev,'staging filesystem differs from data root'
   assert not os.path.ismount(src),'data root became a mountpoint'
   src.rename(quarantine);record([str(src),str(staged),str(quarantine)])
   staged.rename(src)
   assert tree(src)==expected,'restored data differs'
  return True
 except Exception:
  for src,staged,quarantine in reversed([(Path(a),Path(b),Path(c)) for a,b,c in journal]):
   if src.exists() and not src.is_symlink():
    src.rename(staged)
   if quarantine.exists():quarantine.rename(src)
  raise

def restore_workspace(p,src,backup,index):
 src=Path(src);backup=Path(backup)
 if src.stat().st_dev==backup.stat().st_dev:
  root_guard(src,backup);return backup
 assert p.get('per_root_restore') is True,'cross-filesystem restore is not enabled for this profile'
 assert str(src) in p['rw'],'unexpected restore root'
 assert src.exists() and not src.is_symlink() and not os.path.ismount(src),'unsafe cross-filesystem data root'
 assert src.resolve()==src,'data root contains symlink components'
 import tempfile
 space=Path(tempfile.mkdtemp(prefix='.low-app-restore-'+p['id']+'-',dir=str(src.parent)))
 space.chmod(0o700)
 assert not space.is_symlink() and space.parent==src.parent and space!=src,'unsafe private restore workspace'
 root_guard(src,space)
 needed=sum(v.get('size',0) for v in tree(src).values())*3+64*1024**2
 assert shutil.disk_usage(space).free>needed,'insufficient space on application data filesystem'
 return space

def metube_idle(p):
 def read(endpoint):
  with urllib.request.urlopen(p['url'].rstrip('/')+'/'+endpoint,timeout=8) as response:
   assert response.status==200,'MeTube API failed'
   return json.loads(response.read())
 history=read('history');subscriptions=read('subscriptions')
 assert isinstance(history,dict) and all(k in history for k in ['done','queue','pending']),'unexpected MeTube history'
 for key in ['done','queue','pending']:
  assert isinstance(history[key],(dict,list)),'unexpected MeTube history collection'
 assert len(history['queue'])==0 and len(history['pending'])==0,'MeTube has queued or active work'
 assert isinstance(subscriptions,list) and not subscriptions,'MeTube subscriptions exclude automatic update'
 version=read('version')
 assert isinstance(version,dict),'unexpected MeTube version response'
 items=history['done']
 ids=list(items) if isinstance(items,dict) else [str(item['id']) for item in items if isinstance(item,dict) and 'id' in item]
 assert len(ids)==len(items) and len(set(ids))==len(ids),'invalid MeTube history identities'
 identity=hashlib.sha256(json.dumps(sorted(ids)).encode()).hexdigest()
 return {'history_ids_sha256':identity,'history_count':len(history['done']),'queue_count':0,'pending_count':0,'subscriptions_count':0,'version':version}

def extract_restore_data(p,src,archive,staging,log):
 src=Path(src);archive=Path(archive);staging=Path(staging)
 nfs=str(src) in p.get('nfs4_restore_roots',[])
 with tarfile.open(archive) as tar:
  members=tar.getmembers()
  for member in members:
   assert member.name==src.name or member.name.startswith(src.name+'/'),'unsafe restore archive path'
   assert '..' not in Path(member.name).parts and not Path(member.name).is_absolute(),'unsafe restore archive traversal'
 if not nfs:
  run(['tar','--acls','--xattrs','--numeric-owner','-xpf',str(archive),'-C',str(staging)],180,log)
  return {'nfs4_acl_verified':False,'method':'posix'}
 assert p['id']=='metube' and p['ct']==123 and p['node']=='pc6','unqualified NFSv4 restore profile'
 expected_owner=tuple(p['nfs4_restore_owner'])
 assert expected_owner==(65534,65534),'unqualified NFSv4 ownership'
 for member in members:
  assert (member.uid,member.gid)==expected_owner,'NFSv4 archive ownership changed'
  attrs={k:v for k,v in member.pax_headers.items() if 'xattr.' in k}
  assert set(attrs)=={'SCHILY.xattr.system.nfs4_acl'},'unqualified NFSv4 attributes'
  for key,value in member.pax_headers.items():
   if 'acl' in key.lower() and key!='SCHILY.xattr.system.nfs4_acl':
    for line in value.replace(',','\n').splitlines():
     assert re.fullmatch(r'(?:user|group|other)::[rwx-]{3}',line.strip()),'extended POSIX ACL not supported'
 run(['tar','--no-same-owner','--no-acls','--no-xattrs','-xpf',str(archive),'-C',str(staging)],180,log)
 for member in members:
  target=staging/member.name
  assert set(os.listxattr(target,follow_symlinks=False))<=set(['system.nfs4_acl']),'unexpected restored extended attribute'
  value=member.pax_headers['SCHILY.xattr.system.nfs4_acl'].encode('utf-8','surrogateescape')
  if os.getxattr(target,'system.nfs4_acl',follow_symlinks=False)!=value:os.setxattr(target,'system.nfs4_acl',value,follow_symlinks=False)
  assert os.getxattr(target,'system.nfs4_acl',follow_symlinks=False)==value,'NFSv4 ACL restore mismatch'
 return {'nfs4_acl_verified':True,'method':'verified-nfs4','entries':len(members)}

def inspect(name):return json.loads(run(['docker','inspect',name]))[0]
def witnesses(name):
 ids=run(['docker','ps','-aq']).split();out={}
 for v in json.loads(run(['docker','inspect',*ids])) if ids else []:
  if v['Name'].lstrip('/')!=name:out[v['Name']]=[v['Id'],v['Image'],v['State']['StartedAt'],v['State']['Status']]
 return out

def sql_health(paths):
 out=[]
 for root in paths:
  files=Path(root).rglob('*') if Path(root).is_dir() else [Path(root)]
  for f in files:
   if not f.is_file() or f.is_symlink():continue
   with f.open('rb') as handle:head=handle.read(16)
   if head!=b'SQLite format 3\x00':continue
   db=sqlite3.connect('file:'+str(f)+'?mode=ro',uri=True,timeout=8)
   try:
    assert db.execute('PRAGMA quick_check').fetchone()[0]=='ok','SQLite integrity failed'
    tables={x[0] for x in db.execute("select name from sqlite_master where type='table'")}
    counts={t:db.execute('select count(*) from "'+t+'"').fetchone()[0] for t in ['listens','plays','plays_historical','results'] if t in tables}
    out.append({'file':str(f.relative_to(root)) if Path(root).is_dir() else f.name,'integrity':'ok','history_rows':counts})
   finally:db.close()
 return out

def version(p,v):
 if p.get('version_command'):
  text=run(p['version_command'],15);m=re.search(p['version_command_pattern'],text);assert m,'direct app version missing';return 'v'+m[1]
 if v['Image'] in p.get('known_image_versions',{}):return p['known_image_versions'][v['Image']]
 if p.get('version_url'):
  text=urllib.request.urlopen(p['version_url'],timeout=8).read().decode()
  m=re.search(p['version_pattern'],text);assert m,'version metric missing'
  return m[1]
 label=v['Config'].get('Labels',{}).get('org.opencontainers.image.version')
 if p['id']=='diun':return run(p['health_command'],15).strip()
 if p['id']=='grafana':return json.load(urllib.request.urlopen(urllib.request.Request(p['url'],headers=p.get('http_headers',{})),timeout=8))['version']
 if p['id']=='flaresolverr':return json.load(urllib.request.urlopen(urllib.request.Request(p['url'],headers=p.get('http_headers',{})),timeout=8))['version']
 if label and label not in ['latest','']:return label
 if p['id']=='myspeed':
  try:return run(['docker','exec',p['name'],'node','-p',"require('/myspeed/package.json').version"],10).strip()
  except Exception:pass
 return 'image '+v['Image'].split(':')[-1][:12]

def sqlite_identities(p):
 out={}
 for check in p.get('sqlite_identity_checks',[]):
  path=Path(check['file'])
  assert path.exists() and not path.is_symlink(),'identity database missing or symlinked'
  assert any(path.resolve().is_relative_to(Path(root).resolve()) for root in p['rw']),'identity database outside backed up roots'
  table=check['table'];column=check['column']
  assert re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',table) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',column),'unsafe identity selector'
  db=sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=8)
  try:values={str(row[0]).strip() for row in db.execute('SELECT "'+column+'" FROM "'+table+'"') if row[0] is not None}
  finally:db.close()
  if check.get('casefold'):values={v.casefold() for v in values}
  out[table+'.'+column]=values
 return out

def verify_sqlite_identities(before,after):
 assert set(before)==set(after),'identity checks disappeared'
 assert all(values<=after[key] for key,values in before.items()),'application inventory identities disappeared'
 return True

def health(p):
 v=inspect(p['name']);assert v['State']['Running'],'target stopped'
 if v['State'].get('Health',{}).get('Status')=='unhealthy':raise RuntimeError('Docker health is unhealthy')
 if p.get('require_docker_healthy'):assert v['State'].get('Health',{}).get('Status')=='healthy','Docker health has not become healthy'
 if p.get('health_command'):
  text=run(p['health_command'],15).strip();assert p['health_contains'] in text,'CLI health identity mismatch';h={'cli_version':text}
 elif p.get('url'):
  with urllib.request.urlopen(urllib.request.Request(p['url'],headers=p.get('http_headers',{})),timeout=8) as response:
   body=response.read();assert response.status==200 and len(body)>0,'HTTP health failed'
   if p.get('contains'):assert p['contains'].encode().lower() in body.lower(),'application identity failed'
   if p['id']=='grafana':assert json.loads(body)['database']=='ok','Grafana database unhealthy'
  h={'http':200}
 else:
  processes=run(['docker','top',p['name'],'-eo','pid,comm'],10)
  assert 'perl' in processes.lower() or 'smokeping' in processes.lower(),'Smokeping process missing'
  result=run(['docker','exec',p['name'],'sh','-c','test -d /data && test -f /config/Targets && smokeping --version'],15).strip()
  assert re.search(r'[0-9]+\.[0-9]+',result),'Smokeping module health failed'
  h={'smokeping_process':True,'module_version':result}
 if p['id'].startswith('smokeping-'):
  run(['docker','exec',p['name'],'sh','-c','f=$(find /data -type f -name "*.rrd" -print -quit); test -n "$f" && rrdtool info "$f" >/dev/null'],15)
  h['rrd_readable']=True
 for check in p.get('http_checks',[]):
  with urllib.request.urlopen(check['url'],timeout=15) as response:
   body=response.read().decode();assert response.status==200 and re.search(check['pattern'],body,re.M),'functional HTTP check failed'
 if p.get('application_version_command'):
  h['application_version']=run(p['application_version_command'],15).strip();assert h['application_version'],'application version missing'
 if p['id']=='metube':h['metube']=metube_idle(p)
 h['functional_http_checks']=len(p.get('http_checks',[]))
 h['sqlite']=sql_health(p['rw']);return h

def await_health(p):
 attempts=p.get('health_attempts',20);assert isinstance(attempts,int) and 1<=attempts<=60,'health retry budget invalid'
 for _ in range(attempts):
  try:return health(p)
  except Exception:time.sleep(2)
 raise RuntimeError('application health failed within configured retry window')

def mounts_key(v):return sorted((m['Source'],m['Destination'],m.get('RW'),m['Type']) for m in v['Mounts'])
def runtime_key(v):
 out={k:v['HostConfig'].get(k) for k in ['PortBindings','Privileged','ReadonlyRootfs','NetworkMode','CapAdd','CapDrop','Devices','SecurityOpt']}
 for k in ['CapAdd','CapDrop']:
  out[k]=sorted(x.removeprefix('CAP_') for x in (out[k] or []))
 return out
def source_networks(config,svc):
 names=set()
 for key in svc.get('networks',{}) or {}:
  definition=(config.get('networks',{}) or {}).get(key,{}) or {}
  names.add(definition.get('name',config.get('name','')+'_'+key))
 return names
def actual_networks(container):
 return set((container.get('NetworkSettings',{}).get('Networks') or {}).keys())
def rollback_identity(v):
 return {'Id':v['Id'],'Image':v['Image'],'Mounts':mounts_key(v),'Runtime':runtime_key(v)}
def same_rollback_identity(v,identity):
 return rollback_identity(v)==identity
HOST_PROFILES={'netalertx-340'}
def host_network_profile(p):
 return p.get('id') in HOST_PROFILES and p.get('network_profile')=='host'
def check_host_network(p,before,svc):
 assert host_network_profile(p),'host network requires explicit qualified profile'
 assert svc.get('network_mode')=='host','source network mode is not host'
 assert not svc.get('networks') and not svc.get('ports'),'host profile cannot declare networks or ports'
 assert before['HostConfig'].get('NetworkMode')=='host','runtime network mode is not host'
 attached=before.get('NetworkSettings',{}).get('Networks') or {}
 assert set(attached)=={'host'},'attached network is not host'
 rows=json.loads(run(['docker','network','inspect','host']))
 assert len(rows)==1 and rows[0].get('Name')=='host' and rows[0].get('Driver')=='host','actual host network identity invalid'
 assert attached['host'].get('NetworkID')==rows[0]['Id'],'host network identity changed'
def check_networks(p,before,svc,config):
 networks=svc.get('networks') or {'default':None}
 assert isinstance(networks,dict),'normalized service networks missing'
 definitions=config.get('networks') or {};expected=set()
 for key in networks:
  definition=definitions.get(key) or {}
  expected.add(definition.get('name') or (key if definition.get('external') else p['project']+'_'+key))
 attached=before.get('NetworkSettings',{}).get('Networks') or {}
 assert expected==set(attached),'source networks differ from attached runtime networks; application untouched'
 rows=json.loads(run(['docker','network','inspect',*sorted(expected)]))
 live={v['Name']:v['Id'] for v in rows}
 assert set(live)==expected,'declared runtime network does not exist'
 assert all(attached[name].get('NetworkID')==live[name] for name in expected),'runtime network identity changed'

def restart_preserved_container(p,before,old,log):
 try:existing=inspect(p['name'])
 except Exception:return False
 good=existing['Id']==before['Id'] and existing['Image']==old
 good=good and existing.get('Config')==before.get('Config')
 good=good and mounts_key(existing)==mounts_key(before) and runtime_key(existing)==runtime_key(before)
 if not good:return False
 if not existing['State']['Running']:run(['docker','start',p['name']],45,log)
 return True

def restore_original_runtime(p,before,old,command,backup):
 direct=restart_preserved_container(p,before,old,backup/'rollback-start.log')
 if not direct:
  run(command+['up','-d','--no-deps','--force-recreate','--pull','never',p['service']],90,backup/'rollback.log')
 return direct

def check_policy(p,before,svc,config):
 if p['id'].startswith('smokeping-'):
  text=run(['docker','exec',p['name'],'cat','/config/Targets'])
  assert not any(re.match(r'\s*alerts\s*=\s*\S',l) for l in text.splitlines() if not l.lstrip().startswith('#')),'active Smokeping target alerts exclude automatic update'

 assert before['State']['Running'],'preexisting stopped target'
 assert before['Config']['Image'].removeprefix('docker.io/') in [x.removeprefix('docker.io/') for x in [p['image'],*p.get('allowed_previous_images',[])]],'unexpected target image'
 assert before['Config']['Labels']['com.docker.compose.project']==p['project'],'unexpected compose project'
 assert before['Config']['Labels']['com.docker.compose.service']==p['service'],'unexpected compose service'
 assert mounts_key(before)==sorted(tuple(x) for x in p['mounts']),'mount inventory changed'
 assert svc['image'].removeprefix('docker.io/')==p['image'].removeprefix('docker.io/') and not svc.get('build'),'compose image changed'
 host=host_network_profile(p)
 if host:check_host_network(p,before,svc)
 if not host:
  intended_networks=source_networks(config,svc);actual=actual_networks(before)
  assert intended_networks==actual, f'PREFLIGHT/POLICY network mismatch: source={sorted(intended_networks)} actual={sorted(actual)}'
 env=dict(e.split('=',1) for e in before['Config'].get('Env',[]) if '=' in e)
 image_config=json.loads(run(['docker','image','inspect',before['Image']]))[0]['Config']
 expected=dict(e.split('=',1) for e in image_config.get('Env',[]) if '=' in e)
 for k,v in (svc.get('environment') or {}).items():
  if v is None:expected.pop(k,None)
  else:expected[k]=str(v)
 assert env==expected,'complete running environment differs from image and compose source'
 for source_key,config_key in [('user','User'),('working_dir','WorkingDir')]:
  intended=svc[source_key] if source_key in svc else image_config.get(config_key)
  assert str(intended or '')==str(before['Config'].get(config_key) or ''),'running identity or working directory differs from source'
 for source_key,host_key in [('privileged','Privileged'),('read_only','ReadonlyRootfs')]:
  assert bool(svc.get(source_key,False))==bool(before['HostConfig'].get(host_key,False)),'compose would change privileged or filesystem access'
 actual_ports=sorted((k,b.get('HostIp',''),str(b['HostPort'])) for k,bs in (before['HostConfig'].get('PortBindings') or {}).items() for b in bs)
 source_ports=sorted((str(b['target'])+'/'+b.get('protocol','tcp'),b.get('host_ip',''),str(b['published'])) for b in svc.get('ports',[]))
 assert source_ports==actual_ports,'compose would change published ports'
 actual_mounts={m['Destination']:m for m in before['Mounts']}
 for m in svc.get('volumes',[]):
  a=actual_mounts.get(m['target']);assert a is not None,'compose adds a data mount'
  assert bool(a['RW'])!=bool(m.get('read_only',False)) and a['Type']==m['type'],'compose changes mount access'
  if m['type']=='bind':assert m['source']==a['Source'],'compose changes bind source'
  elif m.get('source'):
   definition=config.get('volumes',{}).get(m['source'],{}) or {};volume_name=definition.get('name',p['project']+'_'+m['source'])
   assert volume_name==a.get('Name'),'compose changes named volume'
 image_volumes=set((image_config.get('Volumes') or {}).keys());defined={m['target'] for m in svc.get('volumes',[])}
 assert set(actual_mounts)-defined<=image_volumes,'compose omits an existing application mount' 
 if not host:
  assert not svc.get('network_mode'),'custom network namespace requires separate plan'
  check_networks(p,before,svc,config)
 for name,x in config['services'].items():
  if name!=p['service']:
   assert x.get('network_mode') not in ['service:'+p['service'],'container:'+p['name']],'network namespace dependent exists'
 # depends_on is allowed: --no-deps guarantees those containers are untouched.
 for v in json.loads(run(['docker','inspect',*run(['docker','ps','-aq']).split()])):
  if v['Name']=='/'+p['name']:continue
  spec=pg_group(p)
  if spec and v['Name']=='/'+spec['name']:continue
  if not v['State']['Running']:continue
  assert v['HostConfig'].get('NetworkMode') not in ['container:'+before['Id'],'container:'+p['name']],'runtime namespace dependent exists'
  for m in v['Mounts']:
   for root in p['rw']:
    a=Path(root);b=Path(m['Source'])
    assert not (a==b or a in b.parents or b in a.parents),'application data is shared by another container'
 for root in p['rw']:
  a=Path(root);assert a.exists() and not a.is_symlink() and not os.path.ismount(a),'unsafe data mount root'
 if p['id'] in ['grafana','beszel']:
  file='/opt/grafana/data/grafana.db' if p['id']=='grafana' else '/opt/beszel/data/data.db'
  db=sqlite3.connect('file:'+file+'?mode=ro',uri=True)
  try:
   tables=['alert_rule','alert_notification'] if p['id']=='grafana' else ['alerts']
   for t in tables:assert db.execute('select count(*) from "'+t+'"').fetchone()[0]==0,'active alert configuration excludes low-critical classification'
  finally:db.close()

def verify_image_archive(path,old):
 with tarfile.open(path) as arc:
  names=arc.getnames();manifest=json.load(arc.extractfile('manifest.json'));data=arc.extractfile(manifest[0]['Config']).read()
  same='sha256:'+hashlib.sha256(data).hexdigest()==old
  root='blobs/sha256/'+old.split(':')[-1]
  if root in names:
   same=same or ('sha256:'+hashlib.sha256(arc.extractfile(root).read()).hexdigest()==old and any(x['digest']==old for x in json.load(arc.extractfile('index.json')).get('manifests',[])))
  assert same,'image archive identity mismatch'
  for m in arc.getmembers():
   if m.isfile() and re.fullmatch(r'blobs/sha256/[0-9a-f]{64}',m.name):
    h=hashlib.sha256();f=arc.extractfile(m)
    for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    assert h.hexdigest()==m.name.rsplit('/',1)[-1],'image archive checksum mismatch'

def assert_qualified_candidate(candidate,qualified):
 if qualified:assert candidate==qualified,'candidate changed after successful rehearsal'

PG_GROUPS={'semaphore-109':('pc6',109,'semaphore-postgres','postgres','postgres:17-alpine')}
def pg_group(p):
 spec=p.get('postgres_dependency')
 if not spec:return None
 assert p['id'] in PG_GROUPS,'PostgreSQL group is not qualified'
 node,ct,name,service,image=PG_GROUPS[p['id']]
 assert (p['node'],p['ct'],spec['name'],spec['service'],spec['image'])==(node,ct,name,service,image),'PostgreSQL group identity mismatch'
 assert re.fullmatch(r'sha256:[0-9a-f]{64}',spec['image_id'])
 return spec
def group_witnesses(p):
 out=witnesses(p['name']);spec=pg_group(p)
 if spec:out.pop('/'+spec['name'],None)
 return out
def pg_query(p,sql):
 spec=pg_group(p);assert spec
 return run(['docker','exec',spec['name'],'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U',spec['user'],'-d',spec['database'],'-c',"SET statement_timeout='8s'; "+sql],15).strip()
def pg_identities(p):
 spec=pg_group(p);out={}
 for table,column in spec['identity_tables'].items():
  assert re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',table) and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',column),'invalid PostgreSQL identity selector'
  out[table]=set(pg_query(p,'SELECT "'+column+'"::text FROM public."'+table+'" ORDER BY "'+column+'"').splitlines())
 return out
def pg_verify_ids(before,after,exact=False):
 assert set(before)==set(after),'PostgreSQL identity table changed'
 assert all(before[k]==after[k] if exact else before[k]<=after[k] for k in before),'PostgreSQL application identities lost'
def pg_check(p,app_before,config):
 spec=pg_group(p)
 if not spec:return None
 db=inspect(spec['name'])
 assert db['State']['Running'] and db['Image']==spec['image_id'],'database was stopped or its image changed'
 assert db['Config']['Image']==spec['image'],'database image source changed'
 expected={'id':'postgres-dependency','name':spec['name'],'project':p['project'],'service':spec['service'],'image':spec['image'],'mounts':spec['mounts'],'rw':spec['rw']}
 check_policy(expected,db,config['services'][spec['service']],config)
 db_rw={m['Source'] for m in db['Mounts'] if m['RW']}
 assert db_rw and set(spec['rw'])==db_rw,'database writable roots are not fully backed up'
 assert set(p['rw'])==set(m['Source'] for m in app_before['Mounts'] if m['RW'])|db_rw,'group backup does not cover every writable data root'
 ips={v['IPAddress'] for v in app_before['NetworkSettings']['Networks'].values() if v.get('IPAddress')}
 clients=set(pg_query(p,"SELECT DISTINCT host(client_addr) FROM pg_stat_activity WHERE backend_type='client backend' AND client_addr IS NOT NULL").splitlines())
 assert clients<=ips,'database has other application clients'
 return db
def pg_stop(p,before,log):
 if not before:return
 now=inspect(before['Id']);assert now['Id']==before['Id'] and now['Image']==before['Image'],'database identity changed before stop'
 run(['docker','stop','--time','30',before['Id']],45,log)
 assert not inspect(before['Id'])['State']['Running'],'database did not stop'
def pg_start(p,before,log):
 if not before:return
 now=inspect(before['Id']);assert now['Id']==before['Id'] and now['Image']==before['Image'],'database identity changed before restart'
 if not now['State']['Running']:run(['docker','start',before['Id']],30,log)
 spec=pg_group(p)
 for _ in range(30):
  try:
   run(['docker','exec',before['Id'],'pg_isready','-U',spec['user'],'-d',spec['database']],10);break
  except Exception:time.sleep(2)
 else:raise RuntimeError('PostgreSQL did not recover')
 now=inspect(before['Id'])
 assert now['Image']==before['Image'] and mounts_key(now)==mounts_key(before) and runtime_key(now)==runtime_key(before),'database runtime changed'
def pg_verify_untouched(roots):
 assert all(tree(Path(root))==expected for root,expected in roots.items()),'offline PostgreSQL group data changed before candidate startup'
def pg_snapshot_baseline(before,after,result):
 result['postgres_presnapshot_activity']=before!=after
 result['postgres_identity_counts_before_stop']={k:len(v) for k,v in before.items()}
 result['postgres_identity_counts_at_backup']={k:len(v) for k,v in after.items()}
 return after
def pg_rehearsal_idle(p,mode="rehearse"):
 if not pg_group(p):return
 assert pg_query(p,"SELECT count(*) FROM public.\"task\" WHERE status IN ('waiting','starting','running')")=='0','Semaphore has active tasks'
 if mode!='rehearse':return
 tables=pg_query(p,"SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename ILIKE '%schedule%'").splitlines()
 for table in tables:
  assert re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',table)
  assert pg_query(p,'SELECT count(*) FROM public."'+table+'"')=='0','scheduled tasks require isolated-server qualification'


def guest(app,mode,eid,qualified_candidate=''):
 os.umask(0o077);p=PROFILES[app]
 lock=open('/run/lock/low-app-update.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 state=Path('/var/backups/low-app-update')/app;state.mkdir(mode=0o700,parents=True,exist_ok=True)
 backup=state/(eid+'-'+mode);backup.mkdir(mode=0o700,exist_ok=False)
 r={'ok':False,'profile':app,'ct':p['ct'],'app':p['name'],'mode':mode,'execution_id':eid,'backup':str(backup),'rollback':{'attempted':False},'changed':False}
 command=['docker','compose','-p',p['project']]
 for f in p['compose']:command+=['-f',f]
 changed=False;snapshots=[];prepared_restore=[];workspaces={};identity_baseline={};old=None;before=None;w=None;candidate_started=False;stage='preflight';image_archive=None;pg_before=None;pg_baseline={};offline_group_trees={};pg_restart_attempted=False
 try:
  before=inspect(p['name']);old=before['Image'];original_identity=rollback_identity(before);w=group_witnesses(p)
  config=json.loads(run(command+['config','--format','json']));svc=config['services'][p['service']]
  check_policy(p,before,svc,config)
  pg_before=pg_check(p,before,config)
  if pg_before:pg_baseline=pg_identities(p)
  if pg_before:(backup/'postgres-container.json').write_text(json.dumps(pg_before))
  source_hash={f:digest_file(f) for f in p['compose']}
  r.update(version_before=version(p,before),image_before=old,pre_health=health(p))
  stage='pull';run(command+['pull',p['service']],180,backup/'pull.log')
  candidate=json.loads(run(['docker','image','inspect',p['image']]))[0]['Id'];r['candidate_image']=candidate;r['same_image']=candidate==old
  assert_qualified_candidate(candidate,qualified_candidate)
  if mode=='apply' and candidate==old:
   after=inspect(p['name']);assert [after['Id'],after['Image'],after['State']['StartedAt']]==[before['Id'],old,before['State']['StartedAt']],'current target changed'
   assert group_witnesses(p)==w,'another container changed'
   r.update(ok=True,status='CURRENT_NOOP',version_after=version(p,after),image_after=old,target_unchanged=True,others_unchanged=True,post_health=health(p));return r
  stage='backup'
  data_bytes=sum(sum(v.get('size',0) for v in tree(Path(x)).values()) for x in p['rw'])
  image_size=json.loads(run(['docker','image','inspect',old]))[0]['Size']
  assert shutil.disk_usage(state).free>max(image_size*2+data_bytes*3+256*1024**2,1024**3),'insufficient backup and rollback space'
  assert sum(f.stat().st_size for f in state.rglob('*') if f.is_file() and not f.is_symlink())<12*1024**3,'backup budget reached; no automatic deletion'
  for i,root in enumerate(p['rw']):
   workspaces[str(Path(root))]=restore_workspace(p,Path(root),backup,i)
  r['restore_workspaces']={k:str(v) for k,v in workspaces.items()}
  (backup/'container.json').write_text(json.dumps(before));(backup/'compose-config.json').write_text(json.dumps(config));(backup/'other-containers.json').write_text(json.dumps(w))
  images=state/'images';images.mkdir(mode=0o700,exist_ok=True);image_archive=images/(old.split(':')[-1]+'.tar')
  if not image_archive.exists():
   tmp=image_archive.with_suffix('.tmp');run(['docker','image','save','-o',str(tmp),old],180,backup/'image-save.log');verify_image_archive(tmp,old);tmp.replace(image_archive)
  else:verify_image_archive(image_archive,old)
  run(['docker','tag',old,'codex-backup/low-'+app+':'+old.split(':')[-1][:16]])
  r['image_backup_verified']=True;r['image_archive']=str(image_archive)
  if pg_before:pg_rehearsal_idle(p,mode)
  if p['rw']:
   if p['id']=='metube':r['idle_before_stop']=metube_idle(p)

   stage='offline-backup';changed=True;run(['docker','stop','--time','30',p['name']],45,backup/'stop.log')
  if pg_before:
   pg_baseline=pg_snapshot_baseline(pg_baseline,pg_identities(p),r);pg_stop(p,pg_before,backup/'postgres-stop.log')
   offline_group_trees={root:tree(Path(root)) for root in p['rw']}
  for i,root in enumerate(p['rw']):
   src=Path(root);t=tree(src);archive=backup/('data-'+str(i)+'.tar')
   run(['tar','--acls','--xattrs','--numeric-owner','-cpf',str(archive),'-C',str(src.parent),src.name],180,backup/('data-'+str(i)+'.log'))
   with tarfile.open(archive) as arc:
    for m in arc.getmembers():
     assert m.name==src.name or m.name.startswith(src.name+'/'),'unsafe archive path'
     if m.isfile():
      rel=m.name[len(src.name)+1:] if m.name!=src.name else '.';h=hashlib.sha256();f=arc.extractfile(m)
      for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
      assert h.hexdigest()==t[rel]['sha256'],'data archive checksum mismatch'
   assert tree(src)==t,'offline application data changed'
   (backup/('data-'+str(i)+'.tree.json')).write_text(json.dumps(t,sort_keys=True));snapshots.append((src,archive,t))
  r['restore_metadata']=[]
  for i,(src,archive,expected) in enumerate(snapshots):
   workspace=workspaces[str(src)];staging=workspace/('verified-restore-'+str(i));staging.mkdir(mode=0o700)
   metadata=extract_restore_data(p,src,archive,staging,backup/('verify-restore-'+str(i)+'.log'))
   assert tree(staging/src.name)==expected,'preverified restore data or metadata differs'
   prepared_restore.append((src,staging/src.name,workspace/('candidate-data-'+str(i)),expected));r['restore_metadata'].append(metadata)
  r['data_restore_staging_verified']=True
  r['offline_sqlite']=sql_health(p['rw']);r['data_backup_verified']=True
  assert {f:digest_file(f) for f in p['compose']}==source_hash,'compose source changed during operation'
  identity_baseline=sqlite_identities(p)
  if pg_before:
   pg_restart_attempted=True;pg_start(p,pg_before,backup/'postgres-start.log')
  stage='deploy';changed=True;candidate_started=True
  run(command+['up','-d','--no-deps','--force-recreate','--pull','never',p['service']],90,backup/'deploy.log')
  r['candidate_health']=await_health(p);after=inspect(p['name']);r['candidate_version']=version(p,after)
  if pg_before:
   pg_verify_ids(pg_baseline,pg_identities(p));r['postgres_identities_preserved']=True;r['postgres_row_counts']={k:len(v) for k,v in pg_baseline.items()};r['postgres_image_unchanged']=inspect(pg_before['Id'])['Image']==pg_before['Image'];r['postgres_restarted_for_offline_backup']=True
  if identity_baseline:
   verify_sqlite_identities(identity_baseline,sqlite_identities(p));r['sqlite_identities_preserved']=True;r['sqlite_identity_counts']={key:len(values) for key,values in identity_baseline.items()}
  assert after['Image']==candidate,'target did not run pulled candidate image'
  baseline={(d['file'],t):n for d in r['offline_sqlite'] for t,n in d['history_rows'].items()}
  current={(d['file'],t):n for d in r['candidate_health']['sqlite'] for t,n in d['history_rows'].items()}
  assert all(current.get(k,-1)>=n for k,n in baseline.items()),'application history decreased after update' 
  if p['id']=='metube':
   assert r['candidate_health']['metube']['history_ids_sha256']==r['pre_health']['metube']['history_ids_sha256'],'MeTube history identities changed'
  assert mounts_key(after)==mounts_key(before) and runtime_key(after)==runtime_key(before),'container access/ports changed'
  assert group_witnesses(p)==w,'unrelated container changed'
  if mode=='rehearse':stage='controlled-rejection';raise RuntimeError('intentional candidate rejection')
  r.update(ok=True,status='UPDATED',changed=True,version_after=r['candidate_version'],image_after=after['Image'],post_health=r['candidate_health'],others_unchanged=True)
 except Exception as error:
  r.update(status='FAILED',failed_stage=stage,error=str(error) if isinstance(error,AssertionError) else 'Operation failed at '+stage+'; protected logs retained')
  if changed and old:
   r['rollback']['attempted']=True
   try:
    try:run(['docker','image','inspect',old])
    except Exception:run(['docker','image','load','-i',str(image_archive)],180,backup/'load-image.log')
    run(['docker','image','tag',old,p['image']])
    if candidate_started:
     run(['docker','stop','--time','30',p['name']],45,backup/'stop-rollback.log')
     if pg_before:pg_stop(p,pg_before,backup/'postgres-stop-rollback.log')
     assert len(snapshots)==len(p['rw']),'missing verified data backup'
     assert len(prepared_restore)==len(p['rw']),'missing preverified restore staging'
     for src,staged,quarantine,expected in prepared_restore:
      root_guard(src,quarantine.parent);assert tree(staged)==expected,'restore staging changed'
     atomic_restore_roots(prepared_restore,backup/'restore.journal.json')
     r['rollback']['data_restored']=True;r['rollback']['restored_tree_verified']=True
    assert {f:digest_file(f) for f in p['compose']}==source_hash,'compose changed; automatic recreation blocked'
    if pg_before and not candidate_started and not pg_restart_attempted and offline_group_trees:
     pg_verify_untouched(offline_group_trees);r['rollback']['offline_group_data_untouched']=True
    if pg_before:pg_start(p,pg_before,backup/'postgres-start-rollback.log')
    direct=restore_original_runtime(p,before,old,command,backup)
    r['rollback']['direct_original_start']=direct
    r['post_health']=await_health(p);after=inspect(p['name']);r['version_after']=version(p,after);r['image_after']=after['Image']
    if identity_baseline:
     verify_sqlite_identities(identity_baseline,sqlite_identities(p));r['rollback']['sqlite_identities_preserved']=True
    if pg_before and pg_baseline:
     pg_verify_ids(pg_baseline,pg_identities(p),exact=True);r['rollback']['postgres_identities_restored']=True;r['rollback']['postgres_image_unchanged']=inspect(pg_before['Id'])['Image']==pg_before['Image']
    r['others_unchanged']=group_witnesses(p)==w
    good=after['Image']==old and r['others_unchanged'] and mounts_key(after)==mounts_key(before) and runtime_key(after)==runtime_key(before)
    good=good and (not candidate_started or r['rollback'].get('restored_tree_verified',False))
    r['rollback'].update(success=good,restored_image=after['Image'])
    r['controlled_rejection']=stage=='controlled-rejection'
    r['status']='ROLLBACK_REHEARSAL_PASSED' if good and mode=='rehearse' and r['controlled_rejection'] else 'ROLLED_BACK' if good else 'ROLLBACK_FAILED'
   except Exception:r['status']='ROLLBACK_FAILED';r['rollback']['success']=False
  elif before:r.update(version_after=r.get('version_before'),image_after=old,others_unchanged=group_witnesses(p)==w)
 finally:
  r['changed']=changed
  (backup/'result.json').write_text(json.dumps(r,indent=2))
 return r
if __name__=='__main__':
 os.umask(0o077)
 try:
  app,mode,eid=sys.argv[1:4];qualified=sys.argv[4] if len(sys.argv)==5 else '';assert len(sys.argv) in [4,5] and app in PROFILES and mode in ['rehearse','apply'] and eid.isdecimal()
  result=guest(app,mode,eid,qualified)
 except Exception as error:result={'ok':False,'status':'PREFLIGHT_OR_TRANSPORT_FAILED','error':type(error).__name__}
 print(json.dumps(result))

