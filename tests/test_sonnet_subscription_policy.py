import ast,json,os,subprocess,tempfile,time,unittest,yaml,fcntl
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/'pc7-ct130-hermes/hermes-ko/hermes_ko.py'
class SubscriptionGuard(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.home=Path(self.tmp.name)
  (self.home/'.claude').mkdir();(self.home/'.claude/.credentials.json').write_text('fixture')
  (self.home/'.hermes').mkdir();(self.home/'.hermes/.env').write_text('')
  (self.home/'.claude.json').write_text(json.dumps({'oauthAccount':{'hasExtraUsageEnabled':False}}))
  (self.home/'.hermes/config.yaml').write_text('fallback_providers: []\n')
  self.ns={'HOME':str(self.home),'HERMES_ENV':str(self.home/'.hermes/.env'),'WORKER':('sonnet','claude-subscription-directsdk-experimental'),'json':json,'os':os,'subprocess':subprocess,'time':time,'env':lambda p:{}}
  node=next(n for n in ast.parse(WORKER.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='subscription_worker_ready')
  exec(compile(ast.Module(body=[node],type_ignores=[]),str(WORKER),'exec'),self.ns)
 def auth(self,logged=True,subscription='max'):
  return subprocess.CompletedProcess([],0,json.dumps({'loggedIn':logged,'apiProvider':'firstParty','subscriptionType':subscription}),'')
 def test_subscription_only_accepts_authenticated_account(self):
  with mock.patch.dict(os.environ,{},clear=True),mock.patch('subprocess.run',return_value=self.auth()) as call:
   self.assertTrue(self.ns['subscription_worker_ready']());self.assertEqual(call.call_args.args[0][-2:],['auth','status'])
 def test_missing_login_cached_without_model_calls(self):
  with mock.patch.dict(os.environ,{},clear=True),mock.patch('subprocess.run',return_value=self.auth(False)) as call:
   self.assertFalse(self.ns['subscription_worker_ready']());self.assertFalse(self.ns['subscription_worker_ready']());self.assertEqual(call.call_count,1)
 def test_paid_api_override_rejected_before_cli(self):
  with mock.patch.dict(os.environ,{'ANTHROPIC_API_KEY':'fixture'},clear=True),mock.patch('subprocess.run') as call:
   self.assertFalse(self.ns['subscription_worker_ready']());call.assert_not_called()
 def test_extra_usage_and_fallback_rejected(self):
  (self.home/'.claude.json').write_text(json.dumps({'oauthAccount':{'hasExtraUsageEnabled':True}}))
  with mock.patch.dict(os.environ,{},clear=True),mock.patch('subprocess.run') as call:
   self.assertFalse(self.ns['subscription_worker_ready']());call.assert_not_called()
 def test_unknown_subscription_rejected(self):
  with mock.patch.dict(os.environ,{},clear=True),mock.patch('subprocess.run',return_value=self.auth(True,None)):
   self.assertFalse(self.ns['subscription_worker_ready']())
 def test_guard_precedes_task_claim_and_all_hermes_roles_use_sonnet(self):
  source=WORKER.read_text();run=source[source.index('def run(lane='):source.index('def setup_n8n')]
  self.assertLess(run.index('subscription_worker_ready()'),run.index('ko("next"'))
  tree=ast.parse(source);values={}
  for n in tree.body:
   if isinstance(n,ast.Assign):
    for a in n.targets:
     if isinstance(a,ast.Name) and a.id in ['WORKER','REVIEWER']:values[a.id]=ast.literal_eval(n.value)
  self.assertEqual(values['WORKER'],('sonnet','claude-subscription-directsdk-experimental'))
  self.assertEqual(values['REVIEWER'],('sonnet','claude-subscription-directsdk-experimental'))
if __name__=='__main__':unittest.main()
