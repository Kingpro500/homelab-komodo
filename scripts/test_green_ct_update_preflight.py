import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('gate',Path(__file__).with_name('green-ct-update-preflight.py'))
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)

def base():
 return {'ok':True,'result':{'ok':True,'vmid':340,'deviations':[],'inventory':{'vmid':340,'node':'pc6','name':'pc6-ct340-krusader-tools','periphery':{'kind':'systemd','connect_as':'pc6-ct340-krusader-tools','docker':'ja','docker_source':'docker-ce','compose':'5'},'server':{'name':'pc6-ct340-krusader-tools','state':'Ok'}}}}
def mapr():
 return {'ok':True,'result':{'ok':True,'source_equals_live':True,'wrong':0,'rows':[{'vmid':340,'ok':True,'expected':{'color':'grønn'},'current':{'color':'grønn'}}]}}
for name,mutate in [('yellow',lambda x:x['result']['rows'][0]['current'].__setitem__('color','gul')),('deviations',lambda x:x['result'].__setitem__('deviations',['x'])),('wrong-node',lambda x:x['result']['inventory'].__setitem__('node','pc7')),('bad-connect-as',lambda x:x['result']['inventory']['periphery'].__setitem__('connect_as','wrong')),('bad-periphery',lambda x:x['result']['inventory']['periphery'].__setitem__('kind','container')),('bad-komodo',lambda x:x['result']['inventory']['server'].__setitem__('state','Disabled')),('stale-map',lambda x:x['result'].__setitem__('source_equals_live',False)),('transport',None)]:
 if name=='transport':
  g.placement=lambda _: {'status':'running','node':'pc6','name':'pc6-ct340-krusader-tools'}
  g.call=lambda *_: (_ for _ in ()).throw(RuntimeError('transport'))
 else:
  v=base();m=mapr();mutate(m if name in ('yellow','stale-map') else v)
  g.placement=lambda _: {'status':'running','node':'pc6','name':'pc6-ct340-krusader-tools'}
  g.call=lambda action,_: v if action=='verify' else m
 assert g.run(340)['status']=='PREFLIGHT_BLOCKED',name
print('negative preflight tests passed')
