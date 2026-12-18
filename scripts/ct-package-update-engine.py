#!/usr/bin/env python3
"""Bounded signed-package canary. Only Docker Compose CLI on the fixed green-CT allowlist."""
import subprocess as sp,json,os,sys,re,hashlib,tarfile,fcntl,shutil,stat
from pathlib import Path
PROFILES={"ct104-compose":104,"ct113-compose":113,"ct114-compose":114,"ct116-compose":116,"ct123-compose":123,"ct132-compose":132,"ct133-compose":133,"ct134-compose":134,"ct135-compose":135,"ct210-compose":210,"ct340-compose":340,"ct400-compose":400,"ct101-compose":101,"ct109-compose":109,"ct117-compose":117,"ct121-compose":121,"ct122-compose":122,"ct128-compose":128,"ct143-compose":143,"ct154-compose":154,"ct155-compose":155,"ct172-compose":172,"ct215-compose":215,"ct391-compose":391,"ct112-compose":112,"ct115-compose":115,"ct124-compose":124,"ct138-compose":138,"ct139-compose":139,"ct141-compose":141,"ct126-compose":126,"ct127-compose":127,"ct129-compose":129,"ct131-compose":131,"ct136-compose":136,"ct137-compose":137,"ct103-compose":103,"ct111-compose":111,"ct250-compose":250,"ct310-compose":310,"ct106-compose":106}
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

#SUITE-BEGIN
SUITE_PROFILES=['ct310-compose']
DOCKER_URL='https://download.docker.com/linux/debian'
SUITE_OLD,SUITE_NEW='bookworm','trixie'
APT=Path('/etc/apt');BACKUP_ROOT=Path('/var/backups/ct-package-update');LOCKFILE='/run/lock/ct-package-update.lock';OSREL=Path('/etc/os-release');ROOT_UID=0
KEYDIRS=('/etc/apt/keyrings','/usr/share/keyrings')
INSECURE=re.compile(r'allow[-_ ]?insecure|allowdowngradetoinsecure|allowunauthenticated|trusted\s*[=:]\s*["\']?(yes|true)|\[\s*trusted|verify-(peer|host)\W+(false|no|0)|force-yes',re.I)
def mark(suite):return DOCKER_URL+' '+suite+'/stable amd64 Packages'
def apt_insecure():
 files=[APT/'apt.conf',APT/'sources.list']
 for d in ('apt.conf.d','sources.list.d'):
  if (APT/d).is_dir():files+=sorted((APT/d).iterdir())
 bad=[]
 for p in files:
  try:text=p.read_text(errors='replace')
  except OSError:continue
  for line in text.splitlines():
   s=line.strip()
   if not s or s.startswith(('#','//')):continue
   if INSECURE.search(s) and not re.search(r'(allow|unauth|insecure)[^;]*["\s](false|no|0)"?\s*;?\s*$',s,re.I):bad.append(str(p))
 return bad
def debian13():
 d=dict(l.split('=',1) for l in OSREL.read_text().splitlines() if '=' in l and not l.startswith('#'))
 return d.get('VERSION_ID','').strip('"')=='13' and d.get('VERSION_CODENAME','').strip('"')==SUITE_NEW
def docker_sources():
 found=[]
 for p in [APT/'sources.list']+sorted((APT/'sources.list.d').glob('*')):
  try:text=p.read_bytes().decode()
  except (OSError,UnicodeDecodeError):continue
  if 'download.docker.com' not in text:continue
  st=os.lstat(p)
  assert not p.is_symlink() and stat.S_ISREG(st.st_mode),'Docker APT source is a symlink or special file'
  assert p.parent==APT/'sources.list.d' and p.suffix in ('.list','.sources'),'Docker APT source in unsupported location'
  assert st.st_uid==ROOT_UID and st.st_nlink==1 and not st.st_mode&0o022,'Docker APT source ownership or mode is unsafe'
  if p.suffix=='.list':
   lines=[l for l in text.splitlines() if l.strip() and not l.strip().startswith('#')];dock=[l for l in lines if 'download.docker.com' in l]
   assert len(dock)==1,'ambiguous Docker APT repositories'
   m=re.fullmatch(r'deb\s+(?:\[([^\]]*)\]\s+)?'+re.escape(DOCKER_URL)+r'/?\s+(\S+)\s+stable',dock[0].strip());assert m,'Docker APT source is not the official stable repository'
   opts=dict(x.split('=',1) for x in (m[1] or '').split() if '=' in x);signed=opts.get('signed-by');suite=m[2];unit=dock[0];kind='list'
  else:
   stanzas=[s for s in re.split(r'\n\s*\n',text) if 'download.docker.com' in s];assert len(stanzas)==1,'ambiguous Docker APT repositories'
   f={k.lower():v.strip() for k,v in (l.split(':',1) for l in stanzas[0].splitlines() if ':' in l and not l.startswith((' ','#')))}
   assert f.get('types')=='deb' and f.get('uris','').rstrip('/')==DOCKER_URL and f.get('components')=='stable' and len(f.get('suites','').split())==1,'Docker APT source is not the official stable repository'
   signed=f.get('signed-by');suite=f['suites'];unit=stanzas[0];kind='sources'
  assert signed and any(signed.startswith(d+'/') for d in KEYDIRS) and '..' not in signed,'Docker APT key path is not a trusted keyring path'
  k=Path(signed);ks=os.lstat(k);assert not k.is_symlink() and stat.S_ISREG(ks.st_mode) and ks.st_uid==ROOT_UID and not ks.st_mode&0o022 and ks.st_size>0,'Docker APT key file is unsafe'
  found.append({'path':p,'kind':kind,'unit':unit,'suite':suite,'signed_by':signed,'bytes':text.encode(),'sha256':hashlib.sha256(text.encode()).hexdigest(),'uid':st.st_uid,'gid':st.st_gid,'mode':st.st_mode&0o777})
 assert len(found)==1,'Docker APT source missing or ambiguous'
 return found
def origin_block(version):
 policy=run(['apt-cache','policy',PACKAGE])
 b=re.search(r'^\s*(?:\*\*\*\s*)?'+re.escape(version)+r'\s+\d+\n(.*?)(?=^\s*(?:\*\*\*\s*)?\d+\.\d+[^\n]*\s+\d+\s*$|\Z)',policy,re.M|re.S)
 return b[1] if b else ''
def suite_current(version):
 if apt_insecure() or not debian13():return False
 s=docker_sources()[0]
 return s['suite']==SUITE_NEW and mark(SUITE_NEW) in origin_block(version)
#SUITE-END

def suite_download(version,suite,folder,binary_sha=None,expected_files=None):
 assert mark(suite) in origin_block(version),'package is not from the signed official Docker suite'
 return download(version,folder,binary_sha,expected_files)
def packages():
 return dict(l.split(' ',1) for l in run(['dpkg-query','-W','-f=$'+'{Package} $'+'{Version}\\n']).splitlines())
def plugin_path():
 return next(x for x in json.loads(run(['docker','info','--format','{{json .ClientInfo.Plugins}}'])) if x['Name']=='compose')['Path']
def service_pids():
 out={}
 for unit in ['docker','periphery']:
  d=dict(l.split('=',1) for l in run(['systemctl','show',unit,'-p','MainPID','-p','ActiveState','-p','ActiveEnterTimestampMonotonic']).splitlines() if '=' in l)
  assert d.get('ActiveState')=='active' and d.get('MainPID','0')!='0','service is not active'
  out[unit]=[d['MainPID'],d['ActiveEnterTimestampMonotonic']]
 return out
def runtime_proof():
 ids=run(['docker','ps','-aq']).split();rows=json.loads(run(['docker','inspect',*ids])) if ids else []
 mounts={v['Name']:sorted([str(m.get('Type')),str(m.get('Source') or m.get('Name')),str(m.get('Destination')),str(m.get('RW'))] for m in v.get('Mounts',[])) for v in rows}
 return {'services':service_pids(),'mounts':mounts,'intent':compose_intent(),'plugin':plugin_path(),'containers':witnesses()}
def apt_refresh():
 u=sp.run(['apt-get','update','-o','Acquire::Retries=1','-o','Acquire::http::Timeout=15','-o','Acquire::https::Timeout=15'],capture_output=True,text=True,timeout=90)
 out=u.stdout+u.stderr
 assert u.returncode==0 and 'Failed to fetch' not in out and 'Some index files failed' not in out,'incomplete APT metadata'
def write_source(p,data,uid,gid,mode):
 assert p.parent==APT/'sources.list.d' and p.suffix in ('.list','.sources'),'refusing to write outside the discovered Docker source'
 tmp=p.with_name(p.name+'.ct-update')
 fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 try:
  with os.fdopen(fd,'wb') as f:
   f.write(data);f.flush();os.fchown(f.fileno(),uid,gid);os.fchmod(f.fileno(),mode);os.fsync(f.fileno())
  os.replace(tmp,p)
 except BaseException:
  try:os.unlink(tmp)
  except OSError:pass
  raise
def switched_bytes(s):
 assert s['suite']==SUITE_OLD
 if s['kind']=='list':new=re.sub(r'(\s)'+SUITE_OLD+r'(\s+stable)',r'\1'+SUITE_NEW+r'\2',s['unit'],count=1)
 else:new=re.sub(r'(?im)^(Suites:\s*)'+SUITE_OLD+r'\s*$',r'\g<1>'+SUITE_NEW,s['unit'],count=1)
 assert new!=s['unit']
 text=s['bytes'].decode();assert text.count(s['unit'])==1
 return text.replace(s['unit'],new).encode()
def verify_sources(saved):
 for s in saved:
  p=s['path'];st=os.lstat(p)
  assert not p.is_symlink() and stat.S_ISREG(st.st_mode),'restored source is not a regular file'
  assert hashlib.sha256(p.read_bytes()).hexdigest()==s['sha256'] and (st.st_uid,st.st_gid,st.st_mode&0o777)==(s['uid'],s['gid'],s['mode']),'restored source differs from the original'
 return True
def restore_sources(saved):
 for s in saved:write_source(s['path'],s['bytes'],s['uid'],s['gid'],s['mode'])
 return verify_sources(saved)

def execute_suite(profile,mode,eid,qualified_candidate=''):
 assert profile in SUITE_PROFILES and mode in ['rehearse','apply']
 os.umask(0o077);lock=open(LOCKFILE,'w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 root=BACKUP_ROOT/profile;root.mkdir(parents=True,mode=0o700,exist_ok=True)
 backup=root/(eid+'-'+mode);backup.mkdir(mode=0o700)
 r={'ok':False,'profile':profile,'ct':PROFILES[profile],'execution_id':eid,'mode':mode,'backup':str(backup),'changed':False,'rollback':{'attempted':False},'suite_migration':True,'sources_restored':False}
 pkg_changed=src_changed=False;olddeb=None;before=manifest=saved=proof=pkgs0=None;stage='preflight'
 try:
  assert shutil.disk_usage(root).free>512*1024**2,'insufficient protected package backup space'
  assert debian13(),'guest is not Debian 13';assert not apt_insecure(),'insecure APT configuration present'
  saved=docker_sources();s=saved[0];suite0=s['suite'];assert suite0 in (SUITE_OLD,SUITE_NEW),'unsupported Docker APT suite'
  if mode=='rehearse':assert suite0==SUITE_OLD,'rehearsal requires the original Bookworm sources'
  before=witnesses();r['pre_health']=health(profile);old=installed()
  assert PACKAGE not in [v.split(':')[0] for v in run(['apt-mark','showhold']).split()],'package is held'
  r['package_before']=old;r['version_before']=r['pre_health']['compose'];r['source_suite_before']=suite0;manifest=file_manifest();pkgs0=packages();proof=runtime_proof()
  assert proof['plugin']==str(BINARY),'Compose plugin is not the canonical package path'
  stage='backup'
  olddeb,oldsha=suite_download(old,suite0,backup/'original',manifest[str(BINARY)]['sha256'],manifest)
  (backup/'sources').mkdir(mode=0o700)
  for x in saved:(backup/'sources'/(x['path'].name+'.orig')).write_bytes(x['bytes'])
  (backup/'sources.json').write_text(json.dumps([{k:(str(v) if k=='path' else v) for k,v in x.items() if k not in ('bytes','unit')} for x in saved]))
  (backup/'original-files.json').write_text(json.dumps(manifest));(backup/'container-witnesses.json').write_text(json.dumps(before))
  r.update(package_backup_verified=True,sources_backup_verified=True,original_deb_sha256=oldsha,source_sha256_before=s['sha256'])
  assert file_manifest()==manifest and witnesses()==before and docker_sources()[0]['sha256']==s['sha256'],'package, sources or workload changed during backup'
  if suite0==SUITE_OLD:
   stage='source-switch';src_changed=True;write_source(s['path'],switched_bytes(s),s['uid'],s['gid'],s['mode'])
   n=docker_sources()[0];assert n['suite']==SUITE_NEW and n['path']==s['path'] and (n['uid'],n['gid'],n['mode'])==(s['uid'],s['gid'],s['mode']),'source normalization changed more than the suite'
  stage='refresh-metadata';apt_refresh()
  m=re.search(r'^\s*Candidate:\s*(\S+)',run(['apt-cache','policy',PACKAGE]),re.M);assert m,'missing APT candidate';candidate=m[1];r['package_candidate']=candidate
  official=[l.split('|')[1].strip() for l in run(['apt-cache','madison',PACKAGE]).splitlines() if l.count('|')>=2 and mark(SUITE_NEW) in l];assert official,'official stable version unavailable'
  latest=official[0]
  for v in official[1:]:
   if sp.run(['dpkg','--compare-versions',v,'gt',latest],capture_output=True).returncode==0:latest=v
  r['package_latest']=latest;assert candidate==latest,'APT pin prevents the official latest stable version'
  expected_version,_,expected_hash=qualified_candidate.partition('@')
  if expected_version:assert candidate==expected_version,'candidate changed after rehearsal'
  assert old.startswith('5.') and candidate.startswith('5.'),'major version outside qualified family'
  assert mark(SUITE_NEW) in origin_block(candidate),'candidate is not official Docker stable'
  if candidate==old and not src_changed and mode=='apply':
   assert mark(SUITE_NEW) in origin_block(old),'installed package is not from the Trixie suite'
   if expected_hash:
    _,verified=suite_download(old,SUITE_NEW,backup/'candidate');assert verified==expected_hash,'qualified package checksum changed'
    r.update(original_deb_sha256=verified,candidate_deb_sha256=verified)
   r.update(ok=True,status='CURRENT_NOOP',version_after=health(profile)['compose'],package_after=old,others_unchanged=witnesses()==before);assert r['others_unchanged'];return r
  assert candidate!=old,'candidate equals installed package after source migration'
  sim=run(['apt-get','-s','--only-upgrade','--no-install-recommends','install',PACKAGE+'='+candidate])
  assert not re.search(r'^Remv ',sim,re.M) and set(re.findall(r'^Inst (\S+)',sim,re.M))<=set([PACKAGE]),'dependency changes outside package scope'
  newdeb,newsha=suite_download(candidate,SUITE_NEW,backup/'candidate')
  if expected_hash:assert newsha==expected_hash,'qualified package checksum changed'
  r['candidate_deb_sha256']=newsha
  stage='install-candidate';pkg_changed=True
  (backup/'install.log').write_text(run(['dpkg','-i',str(newdeb)],90));assert installed()==candidate
  r['candidate_health']=health(profile);assert r['candidate_health']['compose'].lstrip('v')==candidate.split('-')[0]
  assert witnesses()==before,'container runtime changed'
  cp=runtime_proof();assert cp==proof,'runtime, mounts, compose configuration or service processes changed'
  assert {k:v for k,v in packages().items() if k!=PACKAGE}=={k:v for k,v in pkgs0.items() if k!=PACKAGE},'packages outside docker-compose-plugin changed'
  r['candidate_version']=r['candidate_health']['compose']
  if mode=='rehearse':stage='controlled-rejection';raise RuntimeError('intentional canary rejection')
  assert docker_sources()[0]['suite']==SUITE_NEW
  r.update(ok=True,status='PACKAGE_UPDATED',version_after=r['candidate_version'],package_after=installed(),others_unchanged=True,source_suite_after=SUITE_NEW)
 except Exception as exc:
  r.update(status='PACKAGE_FAILED',failed_stage=stage,error=str(exc) if isinstance(exc,AssertionError) else 'Fixed package stage failed: '+stage)
  if pkg_changed or src_changed:
   r['rollback']['attempted']=True;good=True
   if pkg_changed:
    try:
     assert olddeb and sha(olddeb)==r['original_deb_sha256'],'backup archive changed'
     (backup/'rollback.log').write_text(run(['dpkg','-i',str(olddeb)],90))
     assert installed()==r['package_before'] and file_manifest()==manifest,'original package not restored exactly';r['rollback']['original_files_restored']=True
    except Exception:good=False
   else:r['rollback']['original_files_restored']=True
   if src_changed:
    try:
     restore_sources(saved);r['sources_restored']=True;r['source_sha256_after']=saved[0]['sha256']
     apt_refresh();assert mark(saved[0]['suite']) in origin_block(r['package_before']),'APT state does not show the original signed suite'
     assert docker_sources()[0]['sha256']==saved[0]['sha256']
    except Exception:good=False
   if good:
    try:
     r['post_health']=health(profile);assert witnesses()==before and runtime_proof()==proof and packages()==pkgs0,'runtime or packages changed'
     r.update(version_after=r['post_health']['compose'],package_after=installed(),others_unchanged=True)
    except Exception:good=False
   r['rollback']['success']=good
   if good:r['status']='ROLLBACK_REHEARSAL_PASSED' if mode=='rehearse' and stage=='controlled-rejection' and r['sources_restored'] else 'PACKAGE_ROLLED_BACK'
   else:r['status']='PACKAGE_ROLLBACK_FAILED';r['ok']=False
  elif before:r.update(others_unchanged=witnesses()==before,version_after=r.get('version_before'))
 finally:r['changed']=pkg_changed or src_changed;(backup/'result.json').write_text(json.dumps(r,indent=2))
 return r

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

# CT106 conversion is pinned to independently verified signed artifacts.
CONVERSION_ROOT=Path('/var/backups/ct-plugin-conversion/ct106-artifacts-1797577034159268886')
CONVERSION_PROOF_SHA='4e423e5844fae78cd10b2964d0d0fed41c466ae0b5d91679227317803f1857dd'
OLD_PLUGINS=('docker-compose','docker-buildx')
NEW_PLUGINS=('docker-compose-plugin','docker-buildx-plugin')
def conversion_installed(name):
 x=sp.run(['dpkg-query','-W','-f=$'+'{Status}\\t$'+'{Version}',name],capture_output=True,text=True)
 fields=x.stdout.split(chr(9))
 return fields[1] if len(fields)==2 and fields[0]=='install ok installed' else None
def conversion_present(name):
 x=sp.run(['dpkg-query','-W','-f=$'+'{Status}',name],capture_output=True,text=True)
 return x.returncode==0 and x.stdout.strip().rsplit(' ',1)[-1] not in ['', 'not-installed']
def conversion_payload(deb):
 proc=sp.Popen(['dpkg-deb','--fsys-tarfile',str(deb)],stdout=sp.PIPE,stderr=sp.DEVNULL);out={}
 try:
  with tarfile.open(fileobj=proc.stdout,mode='r|') as arc:
   for m in arc:
    name='/'+m.name.removeprefix('./')
    assert '..' not in Path(name).parts and m.uid==0 and m.gid==0 and not m.mode&0o6000,'unsafe package payload'
    if m.isdir():continue
    assert name.startswith('/usr/') and (m.isfile() or m.issym()),'unsupported package payload'
    v={'uid':m.uid,'gid':m.gid,'mode':m.mode&0o777}
    if m.isfile():v.update(kind='file',sha256=hashlib.sha256(arc.extractfile(m).read()).hexdigest())
    else:v.update(kind='symlink',target=m.linkname)
    out[name]=v
  assert proc.wait(timeout=30)==0 and out
  return out
 finally:
  proc.stdout.close()
  if proc.poll() is None:
   proc.terminate()
   try:proc.wait(timeout=5)
   except sp.TimeoutExpired:proc.kill();proc.wait(timeout=5)

def conversion_files_match(expected):
 for name,v in expected.items():
  p=Path(name);s=p.lstat()
  assert (s.st_uid,s.st_gid,s.st_mode&0o777)==(v['uid'],v['gid'],v['mode']),'package metadata changed'
  if v['kind']=='symlink':assert p.is_symlink() and os.readlink(p)==v['target'],'package symlink changed'
  else:assert p.is_file() and not p.is_symlink() and sha(p)==v['sha256'],'package file changed'
 return True
def conversion_runtime_same(before):
 now=runtime_proof()
 assert {k:v for k,v in now.items() if k!='plugin'}=={k:v for k,v in before.items() if k!='plugin'},'runtime, configuration, mounts or daemon processes changed'
 assert now['plugin']==str(BINARY),'canonical Compose plugin not active'
 return True
def execute_conversion(profile,mode,eid,qualified_candidate=''):
 assert profile=='ct106-compose' and mode in ['rehearse','apply'] and eid.isdecimal()
 os.umask(0o077);lock=open(LOCKFILE,'a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 backup=BACKUP_ROOT/profile/(eid+'-'+mode);backup.mkdir(mode=0o700,parents=True)
 r={'ok':False,'profile':profile,'ct':106,'mode':mode,'execution_id':eid,'backup':str(backup),'changed':False,'rollback':{'attempted':False},'plugin_conversion':True}
 changed=False;stage='preflight';before=old_payload=original_packages=None;artifacts=None
 try:
  assert shutil.disk_usage(backup).free>512*1024**2 and debian13(),'guest or backup space not qualified'
  assert not apt_insecure(),'insecure APT configuration'
  assert docker_sources()[0]['suite']=='trixie','Docker source is not Trixie'
  proof=CONVERSION_ROOT/'artifact-proof.json';assert sha(proof)==CONVERSION_PROOF_SHA,'artifact proof changed'
  artifacts=json.loads(proof.read_text())['packages']
  assert set(artifacts)==set(OLD_PLUGINS+NEW_PLUGINS)
  for name,p in artifacts.items():
   deb=Path(p['deb']);assert deb.parent==CONVERSION_ROOT/name and sha(deb)==p['sha256'],'artifact archive changed'
   assert run(['dpkg-deb','-f',str(deb),'Package']).strip()==name
   assert run(['dpkg-deb','-f',str(deb),'Version']).strip()==p['version']
   control=backup/(name+'-control');control.mkdir(mode=0o700)
   run(['dpkg-deb','--control',str(deb),str(control)])
   assert not any((control/n).exists() and (control/n).stat().st_size for n in ['preinst','postinst','prerm','postrm','triggers','conffiles']),'package scripts or configuration require another method'
  assert all(conversion_installed(n)==artifacts[n]['version'] for n in OLD_PLUGINS),'original package state changed'
  assert all(not conversion_present(n) for n in NEW_PLUGINS),'conversion candidate package state already exists'
  assert not set(run(['apt-mark','showhold']).split())&set(OLD_PLUGINS+NEW_PLUGINS),'conversion package is held'
  if mode=='apply':assert qualified_candidate and '@' in qualified_candidate,'bound rehearsal candidate required for conversion apply'
  r['pre_health']=health(profile);r['version_before']=r['pre_health']['compose'];r['package_before']=artifacts[OLD_PLUGINS[0]]['version']
  before=runtime_proof();original_packages=packages()
  old_payload={n:conversion_payload(Path(artifacts[n]['deb'])) for n in OLD_PLUGINS}
  for v in old_payload.values():conversion_files_match(v)
  (backup/'runtime-proof.json').write_text(json.dumps(before));(backup/'original-package-files.json').write_text(json.dumps(old_payload))
  r.update(package_backup_verified=True,original_deb_sha256=artifacts[OLD_PLUGINS[0]]['sha256'])
  stage='refresh-metadata';apt_refresh()
  for name in NEW_PLUGINS:
   p=artifacts[name];policy=run(['apt-cache','policy',name]);m=re.search(r'^\s*Candidate:\s*(\S+)',policy,re.M)
   assert m and m[1]==p['version'],'qualified plugin candidate changed'
   assert mark(SUITE_NEW) in policy,'candidate is not official Docker Trixie'
   blocks=run(['apt-cache','show',name+'='+p['version']]).split('\n\n');hashes=set()
   for block in blocks:
    f=dict(l.split(': ',1) for l in block.splitlines() if ': ' in l and not l.startswith(' '))
    if f.get('Version')==p['version'] and f.get('Architecture')=='amd64' and f.get('SHA256'):hashes.add(f['SHA256'])
   assert hashes=={p['sha256']},'current signed-index checksum changed'
  p=artifacts['docker-compose-plugin'];expected_version,_,expected_hash=qualified_candidate.partition('@')
  if expected_version:assert expected_version==p['version'] and expected_hash==p['sha256'],'qualified Compose candidate changed'
  r.update(package_candidate=p['version'],package_latest=p['version'],candidate_deb_sha256=p['sha256'],conversion_proof_sha256=CONVERSION_PROOF_SHA)
  sim=run(['apt-get','-s','--no-install-recommends','install',*[n+'-' for n in OLD_PLUGINS],*[n+'='+artifacts[n]['version'] for n in NEW_PLUGINS]])
  assert set(re.findall(r'^Remv (\S+)',sim,re.M))==set(OLD_PLUGINS),'unexpected package removals'
  assert set(re.findall(r'^Inst (\S+)',sim,re.M))==set(NEW_PLUGINS),'unexpected package installations'
  stage='replace-plugins';changed=True
  (backup/'remove-old.log').write_text(run(['dpkg','--remove',*OLD_PLUGINS],90))
  (backup/'install.log').write_text(run(['dpkg','-i',*[artifacts[n]['deb'] for n in NEW_PLUGINS]],90))
  assert all(conversion_installed(n)==artifacts[n]['version'] for n in NEW_PLUGINS)
  r['candidate_health']=health(profile);assert r['candidate_health']['compose'].lstrip('v')==p['version'].split('-')[0]
  conversion_runtime_same(before)
  assert {k:v for k,v in packages().items() if k not in artifacts}=={k:v for k,v in original_packages.items() if k not in artifacts},'other packages changed'
  r['candidate_version']=r['candidate_health']['compose']
  if mode=='rehearse':stage='controlled-rejection';raise RuntimeError('intentional canary rejection')
  r.update(ok=True,status='PACKAGE_UPDATED',version_after=r['candidate_version'],package_after=p['version'],others_unchanged=True)
 except Exception as exc:
  r.update(status='PACKAGE_FAILED',failed_stage=stage,error=str(exc) if isinstance(exc,AssertionError) else 'Fixed conversion stage failed: '+stage)
  if changed:
   r['rollback']['attempted']=True
   try:
    for p in artifacts.values():assert sha(p['deb'])==p['sha256'],'archive changed'
    present=[n for n in NEW_PLUGINS if conversion_present(n)]
    if present:(backup/'remove-candidate.log').write_text(run(['dpkg','--remove',*present],90))
    (backup/'rollback.log').write_text(run(['dpkg','-i',*[artifacts[n]['deb'] for n in OLD_PLUGINS]],90))
    assert all(conversion_installed(n)==artifacts[n]['version'] for n in OLD_PLUGINS)
    assert all(conversion_installed(n) is None for n in NEW_PLUGINS)
    for v in old_payload.values():conversion_files_match(v)
    r['post_health']=health(profile);assert runtime_proof()==before,'original runtime not restored'
    assert {k:v for k,v in packages().items() if k not in artifacts}=={k:v for k,v in original_packages.items() if k not in artifacts},'other packages changed'
    r['rollback'].update(success=True,original_files_restored=True,both_original_packages_restored=True)
    r.update(status='ROLLBACK_REHEARSAL_PASSED' if mode=='rehearse' and stage=='controlled-rejection' else 'PACKAGE_ROLLED_BACK',version_after=r['post_health']['compose'],package_after=artifacts[OLD_PLUGINS[0]]['version'],others_unchanged=True)
   except Exception:r['status']='PACKAGE_ROLLBACK_FAILED';r['rollback']['success']=False
  elif before:r.update(others_unchanged=witnesses()==before['containers'],version_after=r.get('version_before'))
 finally:
  try:r['changed']=changed;(backup/'result.json').write_text(json.dumps(r,indent=2))
  finally:lock.close()
 return r


def execute(profile,mode,eid,qualified_candidate=''):
 assert profile in PROFILES and mode in ['rehearse','apply','normalize'] and eid.isdecimal()
 if profile=="ct106-compose" and conversion_installed(PACKAGE) is None:
  return execute_conversion(profile,mode,eid,qualified_candidate)
 if profile in SUITE_PROFILES:
  assert mode in ['rehearse','apply'];return execute_suite(profile,mode,eid,qualified_candidate)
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
