#!/usr/bin/env python3
"""Bounded signed-package canary. Only Docker Compose CLI on the fixed green-CT allowlist."""
import subprocess as sp,json,os,sys,re,hashlib,tarfile,fcntl,shutil
from pathlib import Path
PROFILES={"ct104-compose":104,"ct113-compose":113,"ct114-compose":114,"ct116-compose":116,"ct123-compose":123,"ct132-compose":132,"ct133-compose":133,"ct134-compose":134,"ct135-compose":135,"ct210-compose":210,"ct340-compose":340,"ct400-compose":400,"ct101-compose":101,"ct109-compose":109,"ct117-compose":117,"ct121-compose":121,"ct122-compose":122,"ct128-compose":128,"ct143-compose":143,"ct154-compose":154,"ct155-compose":155,"ct172-compose":172,"ct215-compose":215,"ct391-compose":391,"ct112-compose":112,"ct115-compose":115,"ct124-compose":124,"ct138-compose":138,"ct139-compose":139,"ct141-compose":141,"ct126-compose":126,"ct127-compose":127,"ct129-compose":129,"ct131-compose":131,"ct136-compose":136,"ct137-compose":137,"ct103-compose":103,"ct111-compose":111,"ct250-compose":250}
EMPTY_WORKLOADS=['ct122-compose', 'ct128-compose', 'ct155-compose', 'ct391-compose', 'ct139-compose', 'ct141-compose', 'ct127-compose', 'ct129-compose', 'ct131-compose', 'ct136-compose', 'ct137-compose']
PACKAGE='docker-compose-plugin'
BINARY=Path('/usr/libexec/docker/cli-plugins/docker-compose')
def run(args,timeout=45,cwd=None):
 r=sp.run(args,capture_output=True,text=True,timeout=timeout,cwd=cwd)
 if r.returncode:raise RuntimeError('Fixed package command failed: '+args[0])
 return r.stdout
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def installed():return run(['dpkg-query','-W','-f=$'+'{Version}',PACKAGE]).strip()
def witnesses():
 ids=run(['docker','ps','-aq']).split()
 return {v['Name']:[v['Id'],v['Image'],v['State']['StartedAt'],v['State']['Status']] for v in json.loads(run(['docker','inspect',*ids]))} if ids else {}
def health(profile):
 assert run(['systemctl','is-active','periphery']).strip()=='active'
 names=run(['docker','ps','--format','{{.Names}}']).split()
 if profile in EMPTY_WORKLOADS:assert not names,'empty-workload profile now has a running application'
 else:assert names,'no running workloads'
 rows=json.loads(run(['docker','inspect',*names])) if names else []
 assert all(x['State']['Running'] and x['State'].get('Health',{}).get('Status')!='unhealthy' for x in rows),'existing application healthcheck is unhealthy'
 rrds={'ct113-compose':'smokeping','ct132-compose':'smokeping-slave','ct133-compose':'smokeping-slave','ct134-compose':'smokeping-slave'}
 if profile in ['ct132-compose','ct133-compose','ct134-compose']:assert names==['smokeping-slave'],'unexpected pilot workload'
 if profile=='ct138-compose':
  expected={'pc7-ct138-rustdesk-hbbs-1':'hbbs','pc7-ct138-rustdesk-hbbr-1':'hbbr'}
  assert set(names)==set(expected),'RustDesk workload inventory changed'
  for name,binary in expected.items():assert run(['docker','exec',name,binary,'--version'],15).strip(),'RustDesk version health failed'
 if profile in rrds:
  assert rrds[profile] in names,'expected Smokeping workload missing'
  run(['docker','exec',rrds[profile],'sh','-c','f=$(find /data -type f -name "*.rrd" -print -quit); test -n "$f" && rrdtool info "$f" >/dev/null'],15)
 assert not run(['dpkg','--audit']).strip(),'dpkg audit not clean'
 return {'periphery':'active','rrd_readable':profile in rrds,'configured_container_healthchecks_ok':True,'running_containers':len(names),'compose':run(['docker','compose','version','--short']).strip()}
def file_manifest():
 paths=run(['dpkg-query','-L',PACKAGE]).splitlines();out={}
 for name in paths:
  p=Path(name)
  if p.is_file():
   assert not p.is_symlink()
   assert str(p)==str(BINARY) or str(p).startswith('/usr/share/doc/'+PACKAGE+'/'),'unexpected package file'
   st=p.stat();out[str(p)]={'sha256':sha(p),'mode':st.st_mode&0o777,'uid':st.st_uid,'gid':st.st_gid}
 assert str(BINARY) in out
 return out
def expected_sha(version):
 text=run(['apt-cache','show',PACKAGE+'='+version]);values=set()
 for block in text.split('\n\n'):
  fields=dict(line.split(': ',1) for line in block.splitlines() if ': ' in line and not line.startswith(' '))
  if fields.get('Version')==version and fields.get('Architecture')=='amd64' and fields.get('SHA256'):values.add(fields['SHA256'])
 assert len(values)==1,'ambiguous repository checksum'
 return values.pop()
def validate_deb(path,version,binary_sha=None,expected_files=None):
 assert run(['dpkg-deb','-f',str(path),'Package']).strip()==PACKAGE
 assert run(['dpkg-deb','-f',str(path),'Version']).strip()==version
 assert run(['dpkg-deb','-f',str(path),'Architecture']).strip()=='amd64'
 control=path.parent/'control';control.mkdir(mode=0o700)
 run(['dpkg-deb','--control',str(path),str(control)])
 for n in ['preinst','postinst','prerm','postrm','triggers','conffiles']:
  assert not (control/n).exists() or (control/n).stat().st_size==0,'maintainer script/config requires separate qualification'
 proc=sp.Popen(['dpkg-deb','--fsys-tarfile',str(path)],stdout=sp.PIPE,stderr=sp.DEVNULL);found=False;seen=set()
 with tarfile.open(fileobj=proc.stdout,mode='r|') as arc:
  for m in arc:
   name=m.name.removeprefix('./')
   assert '..' not in Path(name).parts and not Path(name).is_absolute()
   assert m.isfile() or m.isdir(),'non-regular package member'
   assert not m.mode&0o6000 and m.uid==0 and m.gid==0,'unexpected package privilege or owner'
   assert not m.issym() and not m.islnk(),'package symlink requires separate qualification'
   if m.isfile():
    assert name==str(BINARY).lstrip('/') or name.startswith('usr/share/doc/'+PACKAGE+'/'),'unexpected payload path'
    full='/'+name
    if name==str(BINARY).lstrip('/'):found=True
    if name==str(BINARY).lstrip('/') or expected_files and full in expected_files:
     h=hashlib.sha256();f=arc.extractfile(m)
     for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
     if name==str(BINARY).lstrip('/') and binary_sha:assert h.hexdigest()==binary_sha,'repository old binary differs from installed binary'
     if expected_files:
      assert full in expected_files and expected_files[full]=={'sha256':h.hexdigest(),'mode':m.mode&0o777,'uid':m.uid,'gid':m.gid},'original package files or metadata differ'
      seen.add(full)
 if expected_files:assert seen==set(expected_files),'original package file set differs'
 assert proc.wait(timeout=30)==0 and found
def download(version,folder,binary_sha=None,expected_files=None):
 folder.mkdir(mode=0o700);wanted=expected_sha(version)
 run(['apt-get','download',PACKAGE+'='+version],120,cwd=folder)
 files=list(folder.glob('*.deb'));assert len(files)==1
 path=files[0];assert sha(path)==wanted,'signed-index package checksum mismatch'
 validate_deb(path,version,binary_sha,expected_files);return path,wanted

SHADOW=Path('/usr/local/lib/docker/cli-plugins/docker-compose')
SHADOW_SHA='383ce6698cd5d5bbf958d2c8489ed75094e34a77d340404d9f32c4ae9e12baf0'
def normalize_existing_bind_defaults(service):
 v=json.loads(json.dumps(service))
 for mount in v.get('volumes',[]):
  if mount.get('type')=='bind':
   source=mount.get('source','');assert source.startswith('/') and Path(source).exists(),'bind source is missing'
   if mount.get('bind',{}).get('create_host_path') is True:mount['bind'].pop('create_host_path')
 return v

def compose_intent():
 ids=run(['docker','ps','-q']).split();rows=json.loads(run(['docker','inspect',*ids]));out={}
 for row in rows:
  labels=row['Config'].get('Labels',{});project=labels.get('com.docker.compose.project')
  if not project or project in out:continue
  files=labels.get('com.docker.compose.project.config_files','').split(',');wd=labels.get('com.docker.compose.project.working_dir')
  assert wd and files and all(Path(v).is_file() for v in files),'source compose unavailable'
  cmd=['docker','compose','-p',project]
  for f in files:cmd+=['-f',f]
  config=json.loads(run(cmd+['config','--format','json'],45,cwd=wd))
  keys=['image','command','entrypoint','environment','volumes','ports','network_mode','privileged','read_only','user','working_dir','cap_add','cap_drop','devices','restart','networks']
  out[project]={name:normalize_existing_bind_defaults({k:v[k] for k in keys if k in v}) for name,v in config['services'].items()}
 return out
def normalize_shadow(profile,eid):
 assert profile=='ct250-compose'
 os.umask(0o077);lock=open('/run/lock/ct-package-update.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 root=Path('/var/backups/ct-package-update')/profile;root.mkdir(parents=True,mode=0o700,exist_ok=True)
 backup=root/(eid+'-normalize');backup.mkdir(mode=0o700)
 r={'ok':False,'profile':profile,'ct':250,'execution_id':eid,'mode':'normalize','backup':str(backup),'changed':False,'rollback':{'attempted':False}}
 before=witnesses();original=None;intent=None;stored=backup/'shadow-compose';moved=False
 try:
  old=installed();assert old.startswith('5.') and not run(['dpkg','--audit']).strip()
  r['package_before']=old;r['version_before']=run(['docker','compose','version','--short']).strip();r['pre_health']=health(profile)
  plugins=json.loads(run(['docker','info','--format','{{json .ClientInfo.Plugins}}']))
  active=next(x for x in plugins if x['Name']=='compose')['Path']
  if active==str(BINARY) and not SHADOW.exists():
   assert r['version_before'].lstrip('v')==old.split('-')[0]
   r.update(ok=True,status='CANONICAL_PLUGIN_ACTIVE',version_after=r['version_before'],others_unchanged=witnesses()==before);return r
  assert active==str(SHADOW) and SHADOW.is_file() and not SHADOW.is_symlink(),'unexpected plugin path/type'
  st=SHADOW.stat();assert st.st_uid==0 and st.st_gid==0 and st.st_nlink==1 and st.st_dev==backup.stat().st_dev
  assert sha(SHADOW)==SHADOW_SHA,'unmanaged plugin changed since diagnosis'
  assert sp.run(['dpkg-query','-S',str(SHADOW)],capture_output=True).returncode==1,'shadow plugin is package-managed'
  assert PACKAGE not in run(['apt-mark','showhold']).split(),'package is held'
  manifest=file_manifest()
  update=sp.run(['apt-get','update','-o','Acquire::Retries=1','-o','Acquire::http::Timeout=15','-o','Acquire::https::Timeout=15'],capture_output=True,text=True,timeout=90)
  assert update.returncode==0 and 'Failed to fetch' not in update.stdout+update.stderr and 'Some index files failed' not in update.stdout+update.stderr,'incomplete APT metadata'
  official=[l.split('|')[1].strip() for l in run(['apt-cache','madison',PACKAGE]).splitlines() if l.count('|')>=2 and 'https://download.docker.com/linux/debian trixie/stable amd64 Packages' in l];assert official
  latest=official[0]
  for v in official[1:]:
   if sp.run(['dpkg','--compare-versions',v,'gt',latest],capture_output=True).returncode==0:latest=v
  r['package_latest']=latest
  _,signed=download(old,backup/'original',manifest[str(BINARY)]['sha256'],manifest)
  r.update(package_backup_verified=True,original_deb_sha256=signed)
  intent=compose_intent();(backup/'compose-intent.json').write_text(json.dumps(intent))
  original={'sha256':sha(SHADOW),'uid':st.st_uid,'gid':st.st_gid,'mode':st.st_mode&0o777}
  (backup/'shadow-file.json').write_text(json.dumps(original))
  def check_canonical():
   p=next(x for x in json.loads(run(['docker','info','--format','{{json .ClientInfo.Plugins}}'])) if x['Name']=='compose')['Path']
   assert p==str(BINARY) and run(['docker','compose','version','--short']).strip().lstrip('v')==old.split('-')[0]
   assert file_manifest()==manifest and compose_intent()==intent and witnesses()==before,'runtime, package or compose intent changed'
  SHADOW.replace(stored);moved=True;r['changed']=True
  assert {'sha256':sha(stored),'uid':stored.stat().st_uid,'gid':stored.stat().st_gid,'mode':stored.stat().st_mode&0o777}==original;check_canonical()
  stored.replace(SHADOW);moved=False
  assert {'sha256':sha(SHADOW),'uid':SHADOW.stat().st_uid,'gid':SHADOW.stat().st_gid,'mode':SHADOW.stat().st_mode&0o777}==original and run(['docker','compose','version','--short']).strip()==r['version_before']
  assert compose_intent()==intent and witnesses()==before
  r.update(shadow_rollback_verified=True,shadow_backup_verified=True)
  SHADOW.replace(stored);moved=True;check_canonical()
  r.update(ok=True,status='PLUGIN_SHADOW_NORMALIZED',version_after=run(['docker','compose','version','--short']).strip(),others_unchanged=True,shadow_archive=str(stored))
 except Exception as exc:
  if r['changed']:
   r['rollback']['attempted']=True
   try:
    if moved:
     assert stored.exists() and not SHADOW.exists() and sha(stored)==original['sha256'];stored.replace(SHADOW)
    assert sha(SHADOW)==original['sha256']
    assert run(['docker','compose','version','--short']).strip()==r['version_before'] and witnesses()==before
    r['rollback']['success']=True
   except Exception:r['rollback']['success']=False
  r.update(status='PLUGIN_NORMALIZATION_FAILED',error=str(exc) if isinstance(exc,AssertionError) else type(exc).__name__,version_after=run(['docker','compose','version','--short']).strip(),others_unchanged=witnesses()==before)
 finally:(backup/'result.json').write_text(json.dumps(r,indent=2))
 return r

def execute(profile,mode,eid,qualified_candidate=''):
 assert profile in PROFILES and mode in ['rehearse','apply','normalize'] and eid.isdecimal()
 if mode=='normalize':return normalize_shadow(profile,eid)
 os.umask(0o077);lock=open('/run/lock/ct-package-update.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 root=Path('/var/backups/ct-package-update')/profile;root.mkdir(parents=True,mode=0o700,exist_ok=True)
 backup=root/(eid+'-'+mode);backup.mkdir(mode=0o700)
 r={'ok':False,'profile':profile,'ct':PROFILES[profile],'execution_id':eid,'mode':mode,'backup':str(backup),'changed':False,'rollback':{'attempted':False}}
 changed=False;olddeb=None;before=None;manifest=None;stage='preflight'
 try:
  assert shutil.disk_usage(root).free>512*1024**2,'insufficient protected package backup space'
  before=witnesses();r['pre_health']=health(profile);old=installed();assert PACKAGE not in [v.split(':')[0] for v in run(['apt-mark','showhold']).split()],'package is held';r['package_before']=old;r['version_before']=r['pre_health']['compose'];manifest=file_manifest()
  stage='refresh-metadata'
  u=sp.run(['apt-get','update','-o','Acquire::Retries=1','-o','Acquire::http::Timeout=15','-o','Acquire::https::Timeout=15'],capture_output=True,text=True,timeout=90)
  assert u.returncode==0,'APT metadata refresh failed'
  update=u.stdout+u.stderr
  assert 'Failed to fetch' not in update and 'Some index files failed' not in update,'incomplete APT metadata'
  policy=run(['apt-cache','policy',PACKAGE]);m=re.search(r'^\s*Candidate:\s*(\S+)',policy,re.M);assert m
  candidate=m[1];r['package_candidate']=candidate
  official=[l.split('|')[1].strip() for l in run(['apt-cache','madison',PACKAGE]).splitlines() if l.count('|')>=2 and 'https://download.docker.com/linux/debian trixie/stable amd64 Packages' in l]
  assert official,'official stable version unavailable'
  latest=official[0]
  for v in official[1:]:
   if sp.run(['dpkg','--compare-versions',v,'gt',latest],capture_output=True).returncode==0:latest=v
  r['package_latest']=latest
  assert candidate==latest,'APT pin prevents the official latest stable version'
  expected_version,_,expected_hash=qualified_candidate.partition('@')
  if expected_version:assert candidate==expected_version,'candidate changed after rehearsal'

  assert old.startswith('5.') and candidate.startswith('5.'),'major version outside qualified family'
  block=re.search(r'^\s*(?:\*\*\*\s*)?'+re.escape(candidate)+r'\s+\d+\n(.*?)(?=^\s*(?:\*\*\*\s*)?\d+\.\d+[^\n]*\s+\d+\s*$|\Z)',policy,re.M|re.S)
  assert block and 'https://download.docker.com/linux/debian trixie/stable amd64 Packages' in block[1],'candidate is not official Docker stable'
  if candidate==old and mode=='apply':
   if expected_hash:
    restored,verified=download(old,backup/'original',manifest[str(BINARY)]['sha256'],manifest)
    assert verified==expected_hash,'qualified package checksum changed'
    r.update(package_backup_verified=True,original_deb_sha256=verified,candidate_deb_sha256=verified)
   r.update(ok=True,status='CURRENT_NOOP',version_after=health(profile)['compose'],package_after=old,others_unchanged=witnesses()==before)
   assert r['others_unchanged'];return r
  simulation=run(['apt-get','-s','--only-upgrade','--no-install-recommends','install',PACKAGE+'='+candidate])
  assert not re.search(r'^Remv ',simulation,re.M)
  assert set(re.findall(r'^Inst (\S+)',simulation,re.M))<=set([PACKAGE]),'dependency changes outside package scope'
  stage='backup'
  olddeb,oldsha=download(old,backup/'original',manifest[str(BINARY)]['sha256'],manifest)
  newdeb,newsha=download(candidate,backup/'candidate')
  if expected_hash:assert newsha==expected_hash,'qualified package checksum changed'
  (backup/'original-files.json').write_text(json.dumps(manifest));(backup/'container-witnesses.json').write_text(json.dumps(before))
  r.update(package_backup_verified=True,original_deb_sha256=oldsha,candidate_deb_sha256=newsha)
  assert file_manifest()==manifest and witnesses()==before,'package or workload changed during backup'
  stage='install-candidate';changed=True
  (backup/'install.log').write_text(run(['dpkg','-i',str(newdeb)],90))
  assert installed()==candidate
  r['candidate_health']=health(profile);assert r['candidate_health']['compose'].lstrip('v')==candidate.split('-')[0]
  assert witnesses()==before,'container runtime changed';r['candidate_version']=r['candidate_health']['compose']
  if mode=='rehearse':stage='controlled-rejection';raise RuntimeError('intentional canary rejection')
  r.update(ok=True,status='PACKAGE_UPDATED',version_after=r['candidate_version'],package_after=installed(),others_unchanged=True)
 except Exception as exc:
  r.update(status='PACKAGE_FAILED',failed_stage=stage,error=str(exc) if isinstance(exc,AssertionError) else 'Fixed package stage failed: '+stage)
  if changed and olddeb:
   r['rollback']['attempted']=True
   try:
    assert sha(olddeb)==r['original_deb_sha256'],'backup archive changed'
    (backup/'rollback.log').write_text(run(['dpkg','-i',str(olddeb)],90))
    assert installed()==r['package_before'] and file_manifest()==manifest,'original package not restored exactly'
    r['post_health']=health(profile);assert witnesses()==before,'container runtime changed'
    r.update(version_after=r['post_health']['compose'],package_after=installed(),others_unchanged=True);r['rollback'].update(success=True,original_files_restored=True)
    r['status']='ROLLBACK_REHEARSAL_PASSED' if mode=='rehearse' and stage=='controlled-rejection' else 'PACKAGE_ROLLED_BACK'
   except Exception:r['status']='PACKAGE_ROLLBACK_FAILED';r['rollback']['success']=False
  elif before:r.update(others_unchanged=witnesses()==before,version_after=r.get('version_before'))
 finally:r['changed']=changed;(backup/'result.json').write_text(json.dumps(r,indent=2))
 return r
if __name__=='__main__':
 try:r=execute(*sys.argv[1:])
 except Exception as exc:r={'ok':False,'status':'PACKAGE_PREFLIGHT_FAILED','error':str(exc) if isinstance(exc,AssertionError) else type(exc).__name__}
 print(json.dumps(r))
