import ast,json,unittest,urllib.request
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
class CtOpsRetry(unittest.TestCase):
 def functions(self):
  for filename in ['ct-package-update.py','low-app-update.py']:
   p=ROOT/'scripts'/filename;ns={'urllib':urllib,'json':json};parsed=ast.parse(p.read_text())
   fun=next(n for n in parsed.body if isinstance(n,ast.FunctionDef) and n.name=='ctops_request')
   exec(compile(ast.Module(body=[fun],type_ignores=[]),str(p),'exec'),ns);yield filename,ns['ctops_request']
 def response(self,value):
  response=mock.Mock();response.read.return_value=json.dumps(value).encode();return response
 def busy(self):return {'ok':False,'status':'BLOKKERT','resultat':{'error':'en annen ct-ops-endring kjører allerede – vent og prøv igjen'}}
 def test_busy_then_success(self):
  for name,f in self.functions():
   with self.subTest(name=name),mock.patch('urllib.request.urlopen',side_effect=[self.response(self.busy()),self.response({'ok':True})]) as call,mock.patch('time.sleep') as sleep:
    self.assertTrue(f({'action':'mark','vmid':123},90)['ok']);self.assertEqual(call.call_count,2);sleep.assert_called_once_with(2)
 def test_real_blocker_not_retried(self):
  for name,f in self.functions():
   with self.subTest(name=name),mock.patch('urllib.request.urlopen',return_value=self.response({'ok':False,'status':'BLOKKERT','resultat':{'error':'unexpected identity'}})) as call,mock.patch('time.sleep') as sleep:
    with self.assertRaisesRegex(AssertionError,'unexpected identity'):f({'action':'mark'},90)
    self.assertEqual(call.call_count,1);sleep.assert_not_called()
 def test_network_timeout_not_retried(self):
  for name,f in self.functions():
   with self.subTest(name=name),mock.patch('urllib.request.urlopen',side_effect=TimeoutError) as call:
    with self.assertRaises(TimeoutError):f({'action':'mark'},90)
    self.assertEqual(call.call_count,1)
 def test_busy_is_bounded(self):
  for name,f in self.functions():
   with self.subTest(name=name),mock.patch('urllib.request.urlopen',side_effect=lambda *a,**kw:self.response(self.busy())) as call,mock.patch('time.sleep') as sleep:
    with self.assertRaisesRegex(AssertionError,'bounded retries'):f({'action':'unmark'},90)
    self.assertEqual(call.call_count,30);self.assertEqual(sleep.call_count,29)
 def test_malformed_rejection_not_retried(self):
  for name,f in self.functions():
   with self.subTest(name=name),mock.patch('urllib.request.urlopen',return_value=self.response({})) as call:
    with self.assertRaises(AssertionError):f({'action':'mark'},90)
    self.assertEqual(call.call_count,1)
if __name__=='__main__':unittest.main()
