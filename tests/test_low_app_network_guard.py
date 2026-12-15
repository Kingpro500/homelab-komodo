import ast,copy,json,unittest
from pathlib import Path
SOURCE=Path(__file__).resolve().parents[1]/'scripts/low-app-update-engine.py'
class NetworkGuard(unittest.TestCase):
 def setUp(self):
  self.ns={'json':json};tree=ast.parse(SOURCE.read_text())
  keep={'mounts_key','runtime_key','check_networks','restart_preserved_container','restore_original_runtime'}
  exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep],type_ignores=[]),str(SOURCE),'exec'),self.ns)
  self.calls=[];self.live=[{'Name':'seerr_default','Id':'network-original'}]
  self.ns['run']=self.run_command
  self.p={'project':'seerr','name':'seerr','service':'seerr'}
  self.before={'Id':'container-original','Image':'image-original','Config':{'Env':['PORT=5055']},'State':{'Running':False},'HostConfig':{'NetworkMode':'seerr_default'},'Mounts':[{'Source':'/opt/seerr/config','Destination':'/app/config','RW':True,'Type':'bind'}],'NetworkSettings':{'Networks':{'seerr_default':{'NetworkID':'network-original'}}}}
  self.ns['inspect']=lambda name:copy.deepcopy(self.existing)
  self.existing=copy.deepcopy(self.before)
  self.svc={'networks':{'default':None}}
  self.config={'networks':{'default':{'name':'seerr_default','external':True}}}
 def run_command(self,args,timeout=60,log=None):
  self.calls.append(args)
  return json.dumps(self.live) if args[:3]==['docker','network','inspect'] else ''
 def check(self):self.ns['check_networks'](self.p,self.before,self.svc,self.config)
 def test_matching_named_network(self):
  self.check();self.assertEqual(self.calls,[['docker','network','inspect','seerr_default']])
 def test_wrong_external_network_rejected_without_mutating_command(self):
  self.config['networks']['default']['name']='pc6-ct109-seerr_default'
  with self.assertRaises(AssertionError):self.check()
  self.assertEqual(self.calls,[])
 def test_missing_network_rejected(self):
  self.live=[]
  with self.assertRaises(AssertionError):self.check()
  self.assertTrue(all(c[:3]==['docker','network','inspect'] for c in self.calls))
 def test_same_name_different_identity_rejected(self):
  self.live[0]['Id']='recreated-network'
  with self.assertRaises(AssertionError):self.check()
 def test_extra_attached_network_rejected(self):
  self.before['NetworkSettings']['Networks']['extra']={'NetworkID':'other'}
  with self.assertRaises(AssertionError):self.check()
  self.assertEqual(self.calls,[])
 def test_multiple_networks_and_external_without_explicit_name(self):
  self.svc['networks']['shared']=None;self.config['networks']['shared']={'external':True}
  self.before['NetworkSettings']['Networks']['shared']={'NetworkID':'shared-original'}
  self.live.append({'Name':'shared','Id':'shared-original'});self.check()
 def test_preserved_stopped_container_is_only_container_started(self):
  self.assertTrue(self.ns['restart_preserved_container'](self.p,self.before,'image-original','protected.log'))
  self.assertEqual(self.calls,[['docker','start','seerr']])
 def test_running_original_needs_no_start(self):
  self.existing['State']['Running']=True
  self.assertTrue(self.ns['restart_preserved_container'](self.p,self.before,'image-original','protected.log'));self.assertEqual(self.calls,[])
 def test_altered_identity_image_environment_or_mount_does_not_start(self):
  for change in ['Id','Image','Config','Mounts','HostConfig']:
   with self.subTest(change=change):
    self.existing=copy.deepcopy(self.before);self.calls.clear()
    if change in ['Id','Image']:self.existing[change]='different'
    elif change=='Config':self.existing['Config']['Env']=['PORT=9999']
    elif change=='Mounts':self.existing['Mounts'][0]['Source']='/other/data'
    else:self.existing['HostConfig']['NetworkMode']='other'
    self.assertFalse(self.ns['restart_preserved_container'](self.p,self.before,'image-original','protected.log'));self.assertEqual(self.calls,[])
 def test_recreated_candidate_uses_validated_compose_rollback(self):
  self.existing['Id']='new-candidate';self.existing['Image']='candidate-image'
  cmd=['docker','compose','-p','seerr','-f','validated.json']
  self.assertFalse(self.ns['restore_original_runtime'](self.p,self.before,'image-original',cmd,Path('/protected')))
  self.assertEqual(self.calls,[cmd+['up','-d','--no-deps','--force-recreate','--pull','never','seerr']])
 def test_missing_original_uses_validated_compose_rollback(self):
  def missing(name):raise RuntimeError('original removed by force recreate')
  self.ns['inspect']=missing;cmd=['docker','compose','-p','seerr']
  self.assertFalse(self.ns['restore_original_runtime'](self.p,self.before,'image-original',cmd,Path('/protected')))
  self.assertEqual(self.calls,[cmd+['up','-d','--no-deps','--force-recreate','--pull','never','seerr']])
 def test_preserved_original_does_not_recreate(self):
  self.assertTrue(self.ns['restore_original_runtime'](self.p,self.before,'image-original',['docker','compose'],Path('/protected')))
  self.assertEqual(self.calls,[['docker','start','seerr']])
if __name__=='__main__':unittest.main()
