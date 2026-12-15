import ast,datetime,io,json,os,subprocess,tempfile,unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
class FastDaily(unittest.TestCase):
 def setUp(self):
  p=ROOT/'scripts/ct-package-update.py';self.ns={'Path':Path,'os':os,'json':json,'PROFILES':{'ct250-compose':{'ct':250,'node':'pc6','address':'10.0.0.120'}}}
  names={'fresh_apt_evidence','readonly_current_code','daily_target','publish_fast_results'}
  nodes=[n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]
  exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),'exec'),self.ns)
  self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name);self.addCleanup(self.tmp.cleanup)
  self.now=datetime.datetime(2026,12,15,6,0,tzinfo=datetime.timezone.utc)
 def evidence(self,**kw):
  d={'schema':1,'node':'pc6','published':True,'execution_id':'123','checked':self.now.isoformat(),'ct':{'250':{'apt_refresh_ok':True,'errors':[]}}};d.update(kw)
  f=self.base/'pc6.json';f.write_text(json.dumps(d));f.chmod(0o600);return f
 def read(self):return self.ns['fresh_apt_evidence']('ct250-compose',now=self.now,base=self.base)
 def test_fresh_complete_evidence(self):self.evidence();self.assertEqual(self.read()['execution_id'],'123')
 def test_stale_or_future_or_naive(self):
  for checked in [(self.now-datetime.timedelta(seconds=7201)).isoformat(),(self.now+datetime.timedelta(seconds=61)).isoformat(),'2026-12-15T06:00:00']:
   with self.subTest(checked=checked):self.evidence(checked=checked);self.assertIsNone(self.read())
 def test_wrong_node_missing_ct_failed_refresh_and_errors(self):
  for kw in [{'node':'pc7'},{'ct':{}},{'ct':{'250':{'apt_refresh_ok':False,'errors':[]}}},{'ct':{'250':{'apt_refresh_ok':True,'errors':['error']}}},{'published':False}]:
   with self.subTest(kw=kw):self.evidence(**kw);self.assertIsNone(self.read())
 def test_unsafe_permissions_or_symlink(self):
  f=self.evidence();f.chmod(0o644);self.assertIsNone(self.read());f.unlink();g=self.base/'other';g.write_text('{}');f.symlink_to(g);self.assertIsNone(self.read())
 def test_uncertain_or_changed_target_calls_original_update_path(self):
  self.ns['fast_current']=mock.Mock(return_value=None);self.ns['one']=mock.Mock(return_value={'original':True})
  self.assertEqual(self.ns['daily_target']('ct250-compose','apply','999',True),{'original':True})
  self.ns['one'].assert_called_once_with('ct250-compose','apply','999')
 def test_current_target_never_calls_update_path(self):
  r={'read_only_check':True};self.ns['fast_current']=mock.Mock(return_value=r);self.ns['one']=mock.Mock()
  self.assertIs(self.ns['daily_target']('ct250-compose','apply','999',True),r);self.ns['one'].assert_not_called()
 def test_qualification_cannot_use_fast_lane(self):
  self.ns['fast_current']=mock.Mock();self.ns['one']=mock.Mock(return_value={'original':True})
  self.ns['daily_target']('ct250-compose','rehearse','999',False);self.ns['fast_current'].assert_not_called()
 def probe(self,candidate='5.8.1-1~debian.13~trixie',healthy=True):
  engine=(ROOT/'scripts/ct-package-update-engine.py').read_text();code=self.ns['readonly_current_code']('ct250-compose',engine)
  container={'Name':'/app','Id':'id','Image':'image','State':{'StartedAt':'unchanged','Status':'running','Running':True,'Health':{'Status':'healthy'}}}
  seen=[]
  def run(args,**kw):
   seen.append(args)
   if args[:2]==['dpkg-query','-W']:out='5.8.1-1~debian.13~trixie'
   elif args==['apt-cache','policy','docker-compose-plugin']:out=' Installed: 5.8.1-1~debian.13~trixie\n Candidate: '+candidate+'\n'
   elif args==['docker','ps','-aq']:out='id'
   elif args==['docker','inspect','id'] or args==['docker','inspect','app']:out=json.dumps([container])
   elif args==['systemctl','is-active','periphery']:return subprocess.CompletedProcess(args,0 if healthy else 3,'active' if healthy else 'inactive','')
   elif args==['docker','ps','--format','{{.Names}}']:out='app'
   elif args==['dpkg','--audit']:out=''
   elif args==['docker','compose','version','--short']:out='5.8.1'
   else:raise AssertionError('unexpected or mutating command: '+repr(args))
   return subprocess.CompletedProcess(args,0,out,'')
  output=io.StringIO()
  with mock.patch('subprocess.run',side_effect=run),redirect_stdout(output):exec(code,{})
  return json.loads(output.getvalue()),seen
 def test_generated_probe_is_read_only_and_checks_health(self):
  d,seen=self.probe();self.assertTrue(d['current']);self.assertIn(['dpkg','--audit'],seen);self.assertTrue(d['others_unchanged'])
 def test_new_candidate_is_not_reported_current(self):
  d,seen=self.probe(candidate='5.8.2-1~debian.13~trixie');self.assertFalse(d['current']);self.assertNotIn(['systemctl','is-active','periphery'],seen)
 def test_failed_health_is_not_current(self):
  with self.assertRaises(RuntimeError):self.probe(healthy=False)
 def test_combined_publication_once_and_no_false_publish_on_failure(self):
  r={'profile':'ct250-compose','execution_id':'999','read_only_check':True,'published':False}
  state={'history.json':[]};self.ns['load']=lambda name,default:state.get(name,default);self.ns['save']=lambda name,value:state.__setitem__(name,value);self.ns['publish']=mock.Mock()
  self.ns['publish_fast_results']([r],'999');self.ns['publish'].assert_called_once_with('999');self.assertTrue(r['published'])
  r['published']=False;self.ns['publish'].side_effect=RuntimeError('publisher failed')
  with self.assertRaises(RuntimeError):self.ns['publish_fast_results']([r],'999')
  self.assertFalse(r['published'])
class VersionEvidence(unittest.TestCase):
 def setUp(self):
  p=ROOT/'scripts/node-version-collector.py';node=next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='persist_apt_refresh_evidence');ns={'json':json};exec(compile(ast.Module(body=[node],type_ignores=[]),str(p),'exec'),ns);self.persist=ns['persist_apt_refresh_evidence']
  self.record={'node':'pc6','execution_id':'123','checked':'2026-12-15T06:00:00+00:00','expected_ct':1,'checked_ct':1,'errors':[],'rows':[{'ct':'250','apt_refresh_ok':True,'errors':[],'apps':[{'private':'excluded'}]}]};self.result={'ok':True,'published':True,'published_execution_id':'123'}
 def test_private_published_evidence_omits_app_details(self):
  with tempfile.TemporaryDirectory() as d:
   self.persist(self.record,self.result,base=d);f=Path(d)/'pc6.json';self.assertEqual(f.stat().st_mode&0o777,0o600);data=json.loads(f.read_text());self.assertNotIn('apps',data['ct']['250'])
 def test_failed_publisher_or_execution_mismatch_not_saved(self):
  for result in [{**self.result,'published':False},{**self.result,'published_execution_id':'456'}]:
   with tempfile.TemporaryDirectory() as d,self.assertRaises(AssertionError):self.persist(self.record,result,base=d)
 def test_incomplete_or_duplicate_collection_not_saved(self):
  for record in [{**self.record,'checked_ct':0},{**self.record,'expected_ct':2,'checked_ct':2,'rows':self.record['rows']*2}]:
   with tempfile.TemporaryDirectory() as d,self.assertRaises(AssertionError):self.persist(record,self.result,base=d)
if __name__=='__main__':unittest.main()
