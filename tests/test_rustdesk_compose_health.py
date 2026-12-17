import ast,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class RustdeskComposeHealth(unittest.TestCase):
 def health(self,extra=False,fail=False):
  p=ROOT/'scripts/ct-package-update-engine.py';t=ast.parse(p.read_text());node=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name=='health');empty=next(n for n in t.body if isinstance(n,ast.Assign) and any(isinstance(a,ast.Name) and a.id=='EMPTY_WORKLOADS' for a in n.targets));calls=[];names=['pc7-ct138-rustdesk-hbbs-1','pc7-ct138-rustdesk-hbbr-1']+(['unexpected'] if extra else [])
  def run(a,*args):
   calls.append(a)
   if a==['systemctl','is-active','periphery']:return 'active'
   if a[:2]==['docker','ps']:return '\n'.join(names)
   if a[:2]==['docker','inspect']:return json.dumps([{'State':{'Running':True}} for _ in names])
   if a[:2]==['docker','exec']:
    if fail:raise RuntimeError('version check failed')
    return 'rustdesk-server 1.1.14'
   if a==['dpkg','--audit']:return ''
   if a==['docker','compose','version','--short']:return '5.8.1'
   raise AssertionError(a)
  ns={'run':run,'json':json,'EMPTY_WORKLOADS':ast.literal_eval(empty.value)};exec(compile(ast.Module(body=[node],type_ignores=[]),str(p),'exec'),ns);return ns['health']('ct138-compose'),calls
 def test_known_rustdesk_workload_read_only_health(self):
  result,calls=self.health();self.assertEqual(result['running_containers'],2);self.assertEqual(sum(a[:2]==['docker','exec'] for a in calls),2)
 def test_unexpected_workload_rejected(self):
  with self.assertRaises(AssertionError):self.health(extra=True)
 def test_failed_rustdesk_version_rejected(self):
  with self.assertRaises(RuntimeError):self.health(fail=True)
if __name__=='__main__':unittest.main()
