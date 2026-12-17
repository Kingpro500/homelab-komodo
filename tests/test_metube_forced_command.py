import ast,re,unittest
from pathlib import Path
class MetubeForcedCommand(unittest.TestCase):
 def test_only_fixed_metube_commands(self):
  p=Path(__file__).resolve().parents[1]/'scripts/ct-ops-n8n';nodes=[]
  for n in ast.parse(p.read_text()).body:
   if isinstance(n,ast.Assign) and any(isinstance(a,ast.Name) and a.id in ['V','ALLOWED'] for a in n.targets):nodes.append(n)
   elif isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and isinstance(n.value.func.value,ast.Name) and n.value.func.value.id=='ALLOWED':nodes.append(n)
  ns={};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),'exec'),ns)
  allowed=lambda c:any(re.fullmatch(x,c) for x in ns['ALLOWED'])
  for mode in ['rehearse','apply','enable','qualify']:self.assertTrue(allowed('low-app-update metube '+mode+' 123'))
  for c in ['low-app-update metube qualify 123;id','low-app-update metube qualify $(id)','low-app-update unknown qualify 123','low-app-update metube daily 123','low-app-update all qualify 123']:self.assertFalse(allowed(c))
if __name__=='__main__':unittest.main()
