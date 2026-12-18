import importlib.util,json,tempfile,unittest,concurrent.futures,sys
from pathlib import Path
p=Path(__file__).parents[1]/"pc7-ct130-hermes/hermes-ko/hermes_budget.py"
spec=importlib.util.spec_from_file_location("budget",p);b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
class Budgets(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.b=b.Budget(self.tmp.name,"task-1")
 def request(self,**kw):return self.b.reserve(dict(model="sonnet",messages=[],**kw))
 def test_seventh_call_stops_before_provider(self):
  calls=[]
  for _ in range(6):calls.append(self.request()["max_tokens"])
  with self.assertRaises(b.BudgetStop):self.request()
  self.assertEqual(len(calls),6);self.assertLessEqual(sum(calls),5000)
 def test_new_process_view_does_not_reset_task(self):
  for _ in range(6):self.request()
  same=b.Budget(self.tmp.name,"task-1")
  with self.assertRaises(b.BudgetStop):same.reserve(dict(model="sonnet"))
 def test_concurrent_clients_share_limit(self):
  def one(_):
   try:self.request();return True
   except b.BudgetStop:return False
  with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:got=list(pool.map(one,range(20)))
  self.assertEqual(sum(got),6)
 def test_auxiliary_and_primary_calls_share_reservation(self):
  for _ in range(3):
   self.request(max_tokens=20000);self.request(max_completion_tokens=10000,extra_body={"max_tokens":20000})
  d=json.loads(self.b.path.read_text());self.assertEqual(d["calls"],6);self.assertEqual(d["reserved_output_tokens"],4800)
 def test_provider_override_rejected_without_budget_consumption(self):
  with self.assertRaises(b.BudgetStop):self.b.reserve({"model":"gpt-5.6","messages":[]})
  self.assertFalse(self.b.path.exists())
 def test_huge_context_rejected_before_provider(self):
  with self.assertRaises(b.BudgetStop):self.b.reserve({"model":"sonnet","messages":["x"*120001]})
  self.assertFalse(self.b.path.exists())
 def test_smaller_token_cap_preserved(self):self.assertEqual(self.request(max_tokens=64)["max_tokens"],64)
 def test_invalid_token_cap_rejected(self):
  for value in [True,0,-1,"900"]:
   with self.assertRaises(b.BudgetStop):self.request(max_tokens=value)
 def test_symlink_budget_rejected(self):
  p=Path(self.tmp.name)/"victim";p.write_text("{}");self.b.path.symlink_to(p)
  with self.assertRaises(OSError):self.request()
 def test_corrupt_budget_not_reset(self):
  self.b.path.write_text("bad")
  with self.assertRaises(ValueError):self.request()
 def test_invalid_counters_never_reset(self):
  for calls,tokens in [(-1,0),(True,0),(0,-1),(7,0),(0,5001)]:
   self.b.path.write_text(json.dumps({"schema":1,"provider":b.PROVIDER,"calls":calls,"reserved_output_tokens":tokens}))
   with self.assertRaises(b.BudgetStop):self.request()
 def test_guard_covers_two_clients_and_stops_before_seventh_transport(self):
  from types import SimpleNamespace
  from unittest.mock import patch
  calls=[]
  class Client:
   def effective_output_cap(self,**kw):return kw["max_tokens"]
   def _create(self,request=None,**kw):calls.append(kw);return "ok"
  fake=SimpleNamespace(_directsdk=SimpleNamespace(Client=Client))
  cls=type("Profile",(),{"__module__":"fake_sonnet_profile"});profile=cls()
  p=Path(self.tmp.name)/".hermes/plugins/claude-subscription-directsdk-experimental/directsdk.py";p.parent.mkdir(parents=True);p.write_text("env.update(CLAUDE_CODE_MAX_RETRIES='0', DISABLE_AUTO_COMPACT='1', DISABLE_COMPACT='1')\ncommand=['--max-turns','1','--tools','']\nasyncio.to_thread(self._create, request)")
  fake._directsdk.__file__=str(p)
  with patch.dict(sys.modules,{"fake_sonnet_profile":fake}),patch.object(Path,"home",return_value=Path(self.tmp.name)):
   b.install_guard(profile,self.b)
  primary,auxiliary=Client(),Client()
  for i in range(6):[primary,auxiliary][i%2]._create(model="sonnet",messages=[],max_tokens=20000)
  with self.assertRaises(b.BudgetStop):primary._create(model="sonnet",messages=[])
  self.assertEqual(len(calls),6);self.assertEqual(sum(k["max_tokens"] for k in calls),4800)
 def test_native_hidden_retry_and_compaction_are_refused(self):
  good="env.update(CLAUDE_CODE_MAX_RETRIES='0',DISABLE_AUTO_COMPACT='1',DISABLE_COMPACT='1')\ncommand=['--max-turns','1','--tools','']\nasyncio.to_thread(self._create, request)"
  b.native_contract(good)
  for bad in [good.replace("MAX_RETRIES='0'","MAX_RETRIES='1'"),good.replace("'--max-turns','1'","'--max-turns','2'"),good.replace("AUTO_COMPACT='1'","AUTO_COMPACT='0'"),good.replace("self._create","self.unguarded")]:
   with self.assertRaises(b.BudgetStop):b.native_contract(bad)
if __name__=="__main__":unittest.main()
