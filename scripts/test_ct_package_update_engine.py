import unittest,tempfile,tarfile,io,hashlib,importlib.util
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('pkgengine',Path(__file__).with_name('ct-package-update-engine.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ArchivePolicy(unittest.TestCase):
 def check(self,name='usr/libexec/docker/cli-plugins/docker-compose',script=False,link=False,binary_sha=None):
  stream=io.BytesIO()
  with tarfile.open(fileobj=stream,mode='w') as t:
   a=tarfile.TarInfo('./'+name)
   if link:a.type=tarfile.SYMTYPE;a.linkname='/etc/passwd';t.addfile(a)
   else:a.size=3;t.addfile(a,io.BytesIO(b'CLI'))
  data=stream.getvalue()
  class Process:
   def __init__(self,*a,**kw):self.stdout=io.BytesIO(data)
   def wait(self,**kw):return 0
  def fake(args,*a,**kw):
   if args[1]=='-f':return {'Package':'docker-compose-plugin','Version':'5.8.1','Architecture':'amd64'}[args[-1]]
   if args[1]=='--control' and script:(Path(args[-1])/'postinst').write_text('restart services')
   return ''
  with tempfile.TemporaryDirectory() as d,patch.object(m,'run',side_effect=fake),patch.object(m.sp,'Popen',Process):
   return m.validate_deb(Path(d)/'package.deb','5.8.1',binary_sha)
 def test_expected_cli_payload(self):self.check(binary_sha=hashlib.sha256(b'CLI').hexdigest())
 def test_system_file_rejected(self):
  with self.assertRaises(AssertionError):self.check(name='etc/passwd')
 def test_symlink_rejected(self):
  with self.assertRaises(AssertionError):self.check(link=True)
 def test_maintainer_script_rejected(self):
  with self.assertRaises(AssertionError):self.check(script=True)
 def test_original_binary_mismatch_rejected(self):
  with self.assertRaises(AssertionError):self.check(binary_sha='0'*64)
class PublishedTarget(unittest.TestCase):
 def render(self,vmid,node='pc9',target_ct=134,target_node='pc9'):
  import ast,re,html
  source=ast.parse(Path(__file__).with_name('ct-package-map-publish.py').read_text())
  fn=next(n for n in ast.walk(source) if isinstance(n,ast.FunctionDef) and n.name=='update')
  ns={'re':re,'html':html,'esc':lambda x:html.escape(str(x)),'eid':'123','r':{'ct':target_ct,'node':target_node,'version_after':'5.8.1','package_candidate':'5.8.1-1~debian.13~trixie','status':'PACKAGE_UPDATED'}}
  exec(compile(ast.Module(body=[fn],type_ignores=[]),'publisher-test','exec'),ns)
  row='<tr data-status="outdated"><td>Docker Compose<small>Systemtjeneste</small></td><td>'+node+' / '+str(vmid)+'<small>running</small></td><td>5.7.0</td><td>5.8.1</td><td>Utdatert</td><td>Risk</td><td>Sources</td></tr>'
  return row,ns['update'](re.match(r'.*',row))
 def test_running_suffix_updates_exact_ct(self):
  old,new=self.render(134);self.assertIn('data-status="current"',new);self.assertIn('v-current',new)
 def test_similar_vmid_untouched(self):
  old,new=self.render(1340);self.assertEqual(old,new)


class BatchControl(unittest.TestCase):
 def functions(self,one=None):
  import ast
  tree=ast.parse(Path(__file__).with_name('ct-package-update.py').read_text())
  names=['enrollment_proof','qualify']
  nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
  ns={'one':one};exec(compile(ast.Module(body=nodes,type_ignores=[]),'batch-test','exec'),ns);return ns
 def trial(self,profile='ct132-compose'):
  return {'profile':profile,'execution_id':'100','status':'ROLLBACK_REHEARSAL_PASSED','rollback':{'success':True,'original_files_restored':True},'package_backup_verified':True,'others_unchanged':True,'published':True,'package_candidate':'5.8.1','candidate_deb_sha256':'hash'}
 def apply(self,profile='ct132-compose'):
  return {'profile':profile,'execution_id':'100','ok':True,'published':True,'others_unchanged':True,'package_candidate':'5.8.1','candidate_deb_sha256':'hash'}
 def test_same_execution_uses_ordered_matching_phases(self):
  trial,applied=self.functions()['enrollment_proof']([self.trial(),self.apply()],'ct132-compose');self.assertEqual(trial['execution_id'],applied['execution_id'])
 def test_other_target_cannot_enable(self):
  with self.assertRaises(AssertionError):self.functions()['enrollment_proof']([self.trial(),self.apply('ct133-compose')],'ct132-compose')
 def test_apply_before_trial_cannot_enable(self):
  with self.assertRaises(AssertionError):self.functions()['enrollment_proof']([self.apply(),self.trial()],'ct132-compose')
 def test_failed_rollback_stops_before_apply(self):
  calls=[]
  def one(profile,mode,eid):
   calls.append(mode);r=self.trial();r['rollback']['success']=False;return r
  with self.assertRaises(AssertionError):self.functions(one)['qualify']('ct132-compose','100')
  self.assertEqual(calls,['rehearse'])
 def test_failed_apply_stops_before_enable(self):
  calls=[]
  def one(profile,mode,eid):
   calls.append(mode)
   if mode=='rehearse':return self.trial()
   r=self.apply();r['ok']=False;return r
  with self.assertRaises(AssertionError):self.functions(one)['qualify']('ct132-compose','100')
  self.assertEqual(calls,['rehearse','apply'])
 def test_verified_phases_advance_without_chat(self):
  calls=[]
  def one(profile,mode,eid):
   calls.append(mode)
   return self.trial() if mode=='rehearse' else self.apply() if mode=='apply' else {'ok':True,'published':True}
  result=self.functions(one)['qualify']('ct132-compose','100')
  self.assertTrue(result['ok']);self.assertEqual(calls,['rehearse','apply','enable'])
class CrossNodePublication(PublishedTarget):
 def test_pc7_target_updates(self):
  old,new=self.render(132,node='pc7',target_ct=132,target_node='pc7');self.assertIn('data-status="current"',new)
 def test_wrong_node_untouched(self):
  old,new=self.render(132,node='pc8',target_ct=132,target_node='pc7');self.assertEqual(old,new)


class ExplicitEmptyWorkload(unittest.TestCase):
 def health(self,profile,names):
  import ast
  source=ast.parse(Path(__file__).with_name('ct-package-update-engine.py').read_text())
  nodes=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='health']
  calls=[]
  def run(args,*rest):
   calls.append(args)
   if args==['systemctl','is-active','periphery']:return 'active'
   if args[:3]==['docker','ps','--format']:return names
   if args==['dpkg','--audit']:return ''
   if args==['docker','compose','version','--short']:return '5.8.1'
   raise AssertionError('Unexpected guest command')
  ns={'run':run,'json':__import__('json'),'EMPTY_WORKLOADS':['ct122-compose']}
  exec(compile(ast.Module(body=nodes,type_ignores=[]),'health-test','exec'),ns)
  return ns['health'](profile),calls
 def test_explicit_empty_profile_checks_cli_without_start(self):
  r,calls=self.health('ct122-compose','')
  self.assertEqual(r['running_containers'],0)
  self.assertTrue(r['configured_container_healthchecks_ok'])
  self.assertTrue(['dpkg','--audit'] in calls)
  self.assertFalse(any(a[:2] in [['docker','start'],['docker','restart']] for a in calls))
 def test_empty_profile_rejects_new_running_application(self):
  with self.assertRaises(AssertionError):self.health('ct122-compose','unexpected')
 def test_normal_profile_still_rejects_no_workload(self):
  with self.assertRaises(AssertionError):self.health('ct101-compose','')


class BatchQueuePublication(unittest.TestCase):
 def render(self,enrolled):
  import ast,re,html
  tree=ast.parse(Path(__file__).with_name('ct-package-map-publish.py').read_text())
  fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='update_batch_queue')
  ns={'re':re,'html':html,'esc':lambda x:html.escape(str(x))}
  exec(compile(ast.Module(body=[fn],type_ignores=[]),'queue-test','exec'),ns)
  source='<section id="update-batch-50"><p>0 av 50 er oppdatert</p><table><tr data-queue-state="pending"><td>Docker Compose</td><td>pc6 / 128</td><td>5.7.0</td><td>Ukjent</td><td>5.8.1</td><td>Venter</td></tr></table></section>'
  r={'ok':True,'profile':'ct128-compose','node':'pc6','ct':128,'version_after':'5.8.1','execution_id':'123'}
  return source,ns['update_batch_queue'](source,r,enrolled)
 def test_only_enrolled_target_counts(self):
  old,new=self.render({'ct128-compose':{}})
  self.assertIn('1 av 50 er oppdatert',new);self.assertIn('data-queue-state="updated"',new)
 def test_apply_without_enrollment_does_not_count(self):
  old,new=self.render({});self.assertEqual(old,new)


class ExistingBindDefaults(unittest.TestCase):
 def fn(self):
  import ast,json
  tree=ast.parse(Path(__file__).with_name('ct-package-update-engine.py').read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='normalize_existing_bind_defaults')
  ns={'Path':Path,'json':json};exec(compile(ast.Module(body=[node],type_ignores=[]),'bind-test','exec'),ns);return ns['normalize_existing_bind_defaults']
 def test_existing_short_bind_keeps_source_and_access(self):
  import tempfile
  with tempfile.TemporaryDirectory() as d:
   a={'volumes':[{'type':'bind','source':d,'target':'/media','read_only':True,'bind':{'create_host_path':True}}]}
   result=self.fn()(a);self.assertTrue(result['volumes'][0]['read_only']);self.assertEqual(result['volumes'][0]['source'],d);self.assertEqual(result['volumes'][0]['bind'],{})
 def test_missing_source_is_not_normalized(self):
  with self.assertRaises(AssertionError):self.fn()({'volumes':[{'type':'bind','source':'/definitely-missing-bound-source','bind':{'create_host_path':True}}]})
 def test_explicit_no_create_is_preserved(self):
  import tempfile
  with tempfile.TemporaryDirectory() as d:
   a={'volumes':[{'type':'bind','source':d,'target':'/data','bind':{'create_host_path':False}}]};self.assertEqual(self.fn()(a),a)
class ShadowQualifier(BatchControl):
 def test_shadow_repair_failure_stops_before_package_trial(self):
  calls=[]
  def one(profile,mode,eid):calls.append(mode);return {'ok':False,'published':False,'others_unchanged':True}
  with self.assertRaises(AssertionError):self.functions(one)['qualify']('ct250-compose','100')
  self.assertEqual(calls,['normalize'])

if __name__=='__main__':unittest.main()
