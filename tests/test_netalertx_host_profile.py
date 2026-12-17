import ast,copy,json,re,unittest
from pathlib import Path
R=Path(__file__).resolve().parents[1]
SRC=R/'scripts/low-app-update-engine.py'
HOST_ID='net-host-id'
class HostProfile(unittest.TestCase):
 def setUp(self):
  self.ns={'json':json};tree=ast.parse(SRC.read_text())
  keep={'host_network_profile','check_host_network'}
  body=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in keep) or (isinstance(n,ast.Assign) and n.targets[0].id=='HOST_PROFILES')]
  exec(compile(ast.Module(body=body,type_ignores=[]),str(SRC),'exec'),self.ns)
  self.live=[{'Id':HOST_ID,'Name':'host','Driver':'host'}]
  self.ns['run']=lambda a,t=60,l=None:json.dumps(self.live)
  self.p=json.loads((R/'scripts/low-app-profiles.json').read_text())['netalertx-340']
  self.before={'HostConfig':{'NetworkMode':'host'},'NetworkSettings':{'Networks':{'host':{'NetworkID':HOST_ID}}}}
  self.svc={'network_mode':'host'}
 def check(self):self.ns['check_host_network'](self.p,self.before,self.svc)
 def test_profile_works(self):self.check()
 def test_host_without_explicit_profile_rejected(self):
  self.p=dict(self.p);del self.p['network_profile']
  with self.assertRaises(AssertionError):self.check()
  self.p=dict(self.p,id='krusader-340',network_profile='host')
  with self.assertRaises(AssertionError):self.check()
 def test_wrong_network_id_rejected(self):
  self.before['NetworkSettings']['Networks']['host']['NetworkID']='other'
  with self.assertRaises(AssertionError):self.check()
 def test_changed_modes_rejected(self):
  for sm,rm in [('bridge','host'),('host','bridge'),('none','none'),('container:x','container:x')]:
   self.svc={'network_mode':sm};self.before['HostConfig']['NetworkMode']=rm
   with self.assertRaises(AssertionError):self.check()
 def test_extra_network_or_ports_rejected(self):
  self.before['NetworkSettings']['Networks']['bridge']={}
  with self.assertRaises(AssertionError):self.check()
  self.before=copy.deepcopy(self.before);del self.before['NetworkSettings']['Networks']['bridge']
  self.svc['ports']=[{'target':1}]
  with self.assertRaises(AssertionError):self.check()
 def test_policy_bridge_guard_unchanged(self):
  t=SRC.read_text()
  self.assertIn("assert not svc.get('network_mode'),'custom network namespace requires separate plan'",t)
  self.assertIn('intended_networks==actual',t)
  profs=json.loads((R/'scripts/low-app-profiles.json').read_text())
  self.assertEqual([k for k,v in profs.items() if v.get('network_profile')],['netalertx-340'])
 def test_profile_content(self):
  p=self.p;self.assertEqual(p['rw'],['/opt/netalertx']);self.assertEqual(p['allowed_previous_images'],['ghcr.io/netalertx/netalertx:26.10.0'])
  s=p['managed_compose']['services']['netalertx'];self.assertEqual(s['network_mode'],'host');self.assertNotIn('ports',s)
  self.assertEqual(sorted(tuple(x) for x in p['mounts']),sorted((v['source'],v['target'],not v.get('read_only',False),'bind') for v in s['volumes']))
 def test_rollback_restarts_only_target(self):
  t=SRC.read_text();self.assertNotIn("'restart','krusader",t)
  self.assertIn("run(['docker','stop','--time','30',p['name']]",t)
 def test_forced_command(self):
  src=(R/'scripts/ct-ops-n8n').read_text()
  p=R/'scripts/ct-ops-n8n';nodes=[]
  for n in ast.parse(src).body:
   if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ['V','ALLOWED'] for t in n.targets):nodes.append(n)
   elif isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and isinstance(n.value.func.value,ast.Name) and n.value.func.value.id=='ALLOWED':nodes.append(n)
  ns={};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),'exec'),ns);pats=ns['ALLOWED']
  ok=lambda c:any(re.fullmatch(x,c) for x in pats)
  for m in ['rehearse','apply','enable','qualify']:self.assertTrue(ok('low-app-update netalertx-340 '+m+' 123'))
  for c in ['low-app-update netalertx-340 apply 1;id','low-app-update netalertx-340 apply $(id)','low-app-update netalertx-341 apply 1','low-app-update netalertx-340 daily 1','low-app-update netalertx-340 apply','low-app-update netalertx-340 apply 1 x','low-app-update unknown apply 1']:self.assertFalse(ok(c),c)
 def test_workflow_validator(self):
  w=(R/'automations/low-app-update/workflow.json').read_text()
  self.assertEqual(w.count('netalertx-340'),1)
if __name__=='__main__':unittest.main()
