import unittest,tempfile,os,importlib.util,hashlib,re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).parent
def load(name,file):
 spec=importlib.util.spec_from_file_location(name,HERE/file);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
m=load('pkgengine310','ct-package-update-engine.py')
VER={'bookworm':'5.8.0-1~debian.12~bookworm','trixie':'5.8.1-1~debian.13~trixie'}
LIST='deb [arch=amd64 signed-by=%s] https://download.docker.com/linux/debian bookworm stable\n'

class World:
 def __init__(self,root,source=None,name='docker.list'):
  self.root=Path(root);self.apt=self.root/'etc/apt';(self.apt/'sources.list.d').mkdir(parents=True);(self.apt/'apt.conf.d').mkdir()
  self.keydir=self.root/'keyrings';self.keydir.mkdir();self.key=self.keydir/'docker.asc';self.key.write_text('KEY');os.chmod(self.key,0o644)
  (self.root/'os-release').write_text('VERSION_ID="13"\nVERSION_CODENAME=trixie\n')
  self.src=self.apt/'sources.list.d'/name;self.src.write_text(source if source is not None else LIST%self.key);os.chmod(self.src,0o644)
  self.version=VER['bookworm'];self.visible='bookworm';self.refresh_fail=0;self.refresh_always=False;self.sim_extra=False;self.runtime_drift=False
  self.dpkg=[];self.events=[];self.refreshes=0;self.runtime=0
 def suite(self):return 'trixie' if 'trixie' in self.src.read_text() else 'bookworm'
 def policy(self):
  mk=lambda s:'        500 https://download.docker.com/linux/debian %s/stable amd64 Packages\n'%s
  out=' docker-compose-plugin:\n  Installed: %s\n  Candidate: %s\n  Version table:\n'%(self.version,VER[self.visible])
  rows={VER[self.visible]:mk(self.visible)}
  rows.setdefault(self.version,'');rows[self.version]+='        100 /var/lib/dpkg/status\n'
  for v,o in sorted(rows.items(),reverse=True):out+=' %s%s 500\n%s'%('*** ' if v==self.version else '    ',v,o)
  return out
 def run(self,args,timeout=45,cwd=None):
  a=list(args)
  if a[:2]==['apt-cache','policy']:return self.policy()
  if a[:2]==['apt-cache','madison']:return ' docker-compose-plugin | %s | https://download.docker.com/linux/debian %s/stable amd64 Packages\n'%(VER[self.visible],self.visible)
  if a[:2]==['apt-mark','showhold']:return ''
  if a[:2]==['apt-get','-s']:return 'Inst docker-compose-plugin [x] (y)\n'+('Inst docker-ce [1] (2)\n' if self.sim_extra else '')
  if a[0]=='dpkg' and a[1]=='-i':
   v=Path(a[2]).read_text();self.events.append('dpkg:'+v);self.dpkg.append(v);self.version=v;return ''
  raise AssertionError('unexpected command '+repr(a))
 def refresh(self):
  self.refreshes+=1;self.events.append('refresh')
  if self.refresh_always or self.refresh_fail>0:
   self.refresh_fail-=1;raise AssertionError('incomplete APT metadata')
  self.visible=self.suite()
 def download(self,version,folder,binary_sha=None,expected_files=None):
  assert version==VER[self.visible],'download version not in visible index'
  folder.mkdir(mode=0o700);p=folder/'x.deb';p.write_text(version);self.events.append('download:'+version)
  return p,hashlib.sha256(version.encode()).hexdigest()
 def manifest(self):return {str(m.BINARY):{'sha256':hashlib.sha256(self.version.encode()).hexdigest()}}
 def proof(self):
  self.runtime+=1
  return {'plugin':str(m.BINARY),'drift':self.runtime if self.runtime_drift and self.version!=VER['bookworm'] and self.dpkg else 0}
 def write_source(self,*a,**k):
  self.events.append('source-write');return REAL_WRITE(*a,**k)
REAL_WRITE=m.write_source
class Base(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.w=World(self.tmp.name);self.patches=[]
 def start(self):
  w=self.w
  def p(*a,**k):
   x=patch.object(*a,**k);x.start();self.addCleanup(x.stop)
  p(m,'APT',w.apt);p(m,'OSREL',w.root/'os-release');p(m,'ROOT_UID',os.getuid());p(m,'KEYDIRS',(str(w.keydir),))
  p(m,'BACKUP_ROOT',w.root/'backup');p(m,'LOCKFILE',str(w.root/'lock'))
  p(m,'run',w.run);p(m,'apt_refresh',w.refresh);p(m,'download',w.download);p(m,'write_source',w.write_source)
  p(m,'health',lambda profile:{'compose':'v'+re.match(r'[\d.]+',w.version)[0]});p(m,'witnesses',lambda:{'c':1})
  p(m,'file_manifest',w.manifest);p(m,'installed',lambda:w.version);p(m,'packages',lambda:{'docker-compose-plugin':w.version,'docker-ce':'29'})
  p(m,'runtime_proof',w.proof)
  p(m.sp,'run',lambda a,**k:SimpleNamespace(returncode=0 if a[:2]==['dpkg','--compare-versions'] else 1,stdout='',stderr=''))
  return w
 def go(self,mode='rehearse',cand=''):
  r=m.execute('ct310-compose',mode,'7',cand)
  if os.environ.get('DBG'):print(r)
  return r
 def assertSourceOriginal(self,orig,mode=0o644):
  self.assertEqual(self.w.src.read_text(),orig);self.assertEqual(os.stat(self.w.src).st_mode&0o777,mode);self.assertFalse(list(self.w.src.parent.glob('*.ct-update')))

class Rehearsal(Base):
 def test_rehearsal_proves_source_and_package_restore(self):
  w=self.start();orig=w.src.read_text();r=self.go()
  self.assertEqual(r['status'],'ROLLBACK_REHEARSAL_PASSED');self.assertTrue(r['rollback']['success'] and r['rollback']['original_files_restored'] and r['sources_restored'] and r['package_backup_verified'] and r['sources_backup_verified'])
  self.assertSourceOriginal(orig);self.assertEqual(w.version,VER['bookworm']);self.assertEqual(w.visible,'bookworm')
  self.assertEqual(w.dpkg,[VER['trixie'],VER['bookworm']])
  self.assertEqual(r['candidate_deb_sha256'],hashlib.sha256(VER['trixie'].encode()).hexdigest())
  self.assertLess(w.events.index('download:'+VER['bookworm']),w.events.index('source-write'),'old deb must be captured before source mutation')
 def test_apply_migrates_to_trixie_only_the_suite(self):
  w=self.start();orig=w.src.read_text();r=self.go('apply')
  self.assertTrue(r['ok']);self.assertEqual(r['status'],'PACKAGE_UPDATED');self.assertEqual(w.version,VER['trixie'])
  self.assertEqual(w.src.read_text(),orig.replace('bookworm','trixie'));self.assertEqual(os.stat(w.src).st_mode&0o777,0o644)
 def test_apply_requires_qualified_hash(self):
  self.start();r=self.go('apply',VER['trixie']+'@'+'0'*64)
  self.assertFalse(r['ok']);self.assertIn('checksum',r['error'])
  self.assertSourceOriginal(self.w.src.read_text() if False else LIST%self.w.key)
 def test_sources_list_d_sources_format(self):
  src='Types: deb\nURIs: https://download.docker.com/linux/debian\nSuites: bookworm\nComponents: stable\nSigned-By: %s\n'
  self.w=World(self.tmp.name+'/s',None,'docker.sources');self.w.src.write_text(src%self.w.key);self.w.src.chmod(0o644)
  w=self.start();orig=w.src.read_text();r=self.go()
  self.assertEqual(r['status'],'ROLLBACK_REHEARSAL_PASSED');self.assertSourceOriginal(orig)

class Failures(Base):
 def test_refresh_failure_restores_sources_without_candidate(self):
  w=self.start();orig=w.src.read_text();w.refresh_fail=1;r=self.go()
  self.assertFalse(r['ok']);self.assertEqual(r['failed_stage'],'refresh-metadata');self.assertEqual(r['status'],'PACKAGE_ROLLED_BACK')
  self.assertEqual(w.dpkg,[]);self.assertSourceOriginal(orig);self.assertTrue(r['sources_restored'] and r['rollback']['success'])
 def test_failed_restore_refresh_stays_failed_and_keeps_mark(self):
  w=self.start();orig=w.src.read_text();w.refresh_always=True;r=self.go()
  self.assertEqual(r['status'],'PACKAGE_ROLLBACK_FAILED');self.assertFalse(r['ok']);self.assertFalse(r['rollback']['success'])
  self.assertSourceOriginal(orig)
 def test_runtime_change_rolls_back_package_and_sources(self):
  w=self.start();orig=w.src.read_text();w.runtime_drift=True;r=self.go('apply')
  self.assertFalse(r['ok']);self.assertEqual(r['status'],'PACKAGE_ROLLED_BACK');self.assertIn('changed',r['error'])
  self.assertEqual(w.dpkg,[VER['trixie'],VER['bookworm']]);self.assertSourceOriginal(orig);self.assertEqual(w.version,VER['bookworm'])
 def test_package_scope_exact_only(self):
  w=self.start();orig=w.src.read_text();w.sim_extra=True;r=self.go('apply')
  self.assertIn('outside package scope',r['error']);self.assertEqual(w.dpkg,[]);self.assertSourceOriginal(orig)
 def test_dpkg_install_only_ever_one_package_deb(self):
  w=self.start();self.go();self.assertTrue(all(e.startswith(('dpkg:5.','download:','refresh','source-write')) for e in w.events))

class SourceSafety(Base):
 def untouched(self,msg=None):
  r=self.go();self.assertFalse(r['ok']);self.assertFalse(r['changed']);self.assertEqual(r['status'],'PACKAGE_FAILED')
  self.assertEqual(self.w.dpkg,[]);self.assertNotIn('source-write',self.w.events)
  if msg:self.assertIn(msg,r['error'])
 def test_symlink_source_rejected(self):
  real=self.w.root/'real.list';real.write_text(LIST%self.w.key);self.w.src.unlink();self.w.src.symlink_to(real);self.start();self.untouched('symlink')
 def test_ambiguous_second_docker_source_rejected(self):
  (self.w.apt/'sources.list.d'/'other.list').write_text(LIST%self.w.key);self.start();self.untouched('ambiguous')
 def test_two_docker_lines_rejected(self):
  self.w.src.write_text((LIST%self.w.key)*2);self.start();self.untouched('ambiguous')
 def test_trusted_yes_rejected(self):
  self.w.src.write_text('deb [trusted=yes signed-by=%s] https://download.docker.com/linux/debian bookworm stable\n'%self.w.key);self.start();self.untouched('insecure')
 def test_allow_insecure_apt_conf_rejected(self):
  (self.w.apt/'apt.conf.d'/'99x').write_text('Acquire::AllowInsecureRepositories "true";\n');self.start();self.untouched('insecure')
 def test_foreign_host_rejected(self):
  self.w.src.write_text('deb [signed-by=%s] https://evil.example/linux/debian bookworm stable\ndeb https://download.docker.com/linux/debian bookworm stable\n'%self.w.key);self.start();self.untouched()
 def test_key_outside_trusted_dirs_rejected(self):
  self.w.src.write_text(LIST%'/tmp/key.asc');self.start();self.untouched('key')
 def test_not_debian13_rejected(self):
  (self.w.root/'os-release').write_text('VERSION_ID="12"\nVERSION_CODENAME=bookworm\n');self.start();self.untouched('Debian 13')
 def test_unknown_suite_rejected(self):
  self.w.src.write_text((LIST%self.w.key).replace('bookworm','bullseye'));self.start();self.untouched('suite')
 def test_write_source_refuses_arbitrary_paths(self):
  self.start()
  with self.assertRaises(AssertionError):REAL_WRITE(self.w.root/'passwd',b'x',0,0,0o644)
  with self.assertRaises(AssertionError):REAL_WRITE(self.w.apt/'sources.list.d'/'x.txt',b'x',0,0,0o644)

class Suites(Base):
 def test_download_after_switch_checks_original_suite(self):
  w=self.start();w.visible='trixie'
  with self.assertRaises(AssertionError):m.suite_download(VER['bookworm'],'bookworm',Path(self.tmp.name)/'f')
 def test_still_bookworm_is_not_current_even_if_versions_equal(self):
  w=self.start();self.assertFalse(m.suite_current(w.version))
  w.version=VER['trixie'];w.visible='trixie';w.src.write_text(w.src.read_text().replace('bookworm','trixie'));self.assertTrue(m.suite_current(w.version))
 def test_trixie_version_with_bookworm_sources_not_current(self):
  w=self.start();w.version=VER['trixie'];w.visible='trixie';self.assertFalse(m.suite_current(w.version))
 def test_other_profiles_not_routed_to_suite_flow(self):
  self.start()
  with self.assertRaises(AssertionError):m.execute_suite('ct250-compose','apply','7')
 def test_coordinator_registers_ct310_everywhere(self):
  self.assertEqual(m.PROFILES['ct310-compose'],310)
  c=(HERE/'ct-package-update.py').read_text();self.assertIn('"ct310-compose":{"ct":310,"node":"pc8","address":"10.0.0.102"}',c)
  self.assertIn('|ct310-compose)',(HERE/'ct-ops-n8n').read_text())
  self.assertIn('ct310-compose',(HERE.parent/'automations/ct-package-update/workflow.json').read_text())
  self.assertIn('ct310-compose',(HERE.parent/'automations/ct-package-update/README.md').read_text())
 def test_fastpath_code_includes_suite_check_for_ct310_only(self):
  import ast
  f=HERE/'ct-package-update.py'
  nodes=[n for n in ast.parse(f.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='readonly_current_code']
  ns={'Path':Path,'os':os,'json':__import__('json'),'re':re};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(f),'exec'),ns)
  eng=(HERE/'ct-package-update-engine.py').read_text()
  a=ns['readonly_current_code']('ct310-compose',eng);b=ns['readonly_current_code']('ct250-compose',eng)
  self.assertIn('suite_current(installed)',a);self.assertIn('def suite_current',a);self.assertNotIn('def suite_current',b)
  compile(a,'a','exec')
if __name__=='__main__':unittest.main()
