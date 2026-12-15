import ast,hashlib,json,os,shutil,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
ENGINE=ROOT/'scripts/low-app-update-engine.py'
class CrossFilesystemRestore(unittest.TestCase):
 def setUp(self):
  parsed=ast.parse(ENGINE.read_text());names={'digest_file','tree','root_guard','atomic_restore_roots','restore_workspace','metube_idle'}
  self.ns={'Path':Path,'os':os,'json':json,'hashlib':hashlib,'shutil':shutil}
  exec(compile(ast.Module(body=[n for n in parsed.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),str(ENGINE),'exec'),self.ns)
 def test_real_cross_filesystem_workspace_and_restore(self):
  with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory(dir='/dev/shm') as b:
   backup=Path(a);src=Path(b)/'data';src.mkdir();(src/'history').write_text('old');(src/'link').symlink_to('history')
   self.assertNotEqual(src.stat().st_dev,backup.stat().st_dev)
   p={'id':'metube','rw':[str(src)],'per_root_restore':True}
   workspace=self.ns['restore_workspace'](p,src,backup,0)
   self.assertEqual(workspace.stat().st_dev,src.stat().st_dev);self.assertEqual(workspace.stat().st_mode&0o777,0o700)
   original=self.ns['tree'](src);staged=workspace/'staged';shutil.copytree(src,staged,symlinks=True)
   (src/'history').write_text('candidate')
   self.ns['atomic_restore_roots']([(src,staged,workspace/'candidate',original)],backup/'journal.json')
   self.assertEqual(self.ns['tree'](src),original);self.assertEqual((workspace/'candidate/history').read_text(),'candidate')
 def test_cross_filesystem_requires_explicit_profile(self):
  with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory(dir='/dev/shm') as b:
   src=Path(b)/'data';src.mkdir()
   with self.assertRaisesRegex(AssertionError,'not enabled'):self.ns['restore_workspace']({'id':'other','rw':[str(src)]},src,Path(a),0)
 def test_local_restore_location_remains_backup(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);src=root/'data';backup=root/'backup';src.mkdir();backup.mkdir()
   self.assertEqual(self.ns['restore_workspace']({'id':'old','rw':[str(src)]},src,backup,0),backup)
 def test_mountpoint_and_symlink_rejected(self):
  with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory(dir='/dev/shm') as b:
   src=Path(b)/'data';src.mkdir();link=Path(b)/'link';link.symlink_to(src)
   p={'id':'metube','rw':[str(src),str(link)],'per_root_restore':True}
   with self.assertRaises(AssertionError):self.ns['restore_workspace'](p,link,Path(a),0)
   with mock.patch.object(os.path,'ismount',side_effect=lambda x:Path(x)==src):
    with self.assertRaises(AssertionError):self.ns['restore_workspace'](p,src,Path(a),0)
 def test_second_root_failure_restores_first_root(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d);prepared=[];original={}
   for i in range(2):
    root=base/('root'+str(i));root.mkdir();(root/'data').write_text('candidate')
    stage=base/('stage'+str(i));stage.mkdir();(stage/'data').write_text('original')
    original[root]=self.ns['tree'](root);prepared.append((root,stage,base/('quarantine'+str(i)),self.ns['tree'](stage)))
   rename=Path.rename
   def failing(path,target):
    if path==prepared[1][1]:raise OSError('injected second-root rename failure')
    return rename(path,target)
   with mock.patch.object(Path,'rename',failing):
    with self.assertRaises(OSError):self.ns['atomic_restore_roots'](prepared,base/'journal.json')
   for root,expected in original.items():self.assertEqual(self.ns['tree'](root),expected)
 def idle(self,history=None,subscriptions=None):
  responses={'history':history if history is not None else {'done':[{'id':str(i)} for i in range(46)],'queue':[],'pending':[]},'subscriptions':subscriptions if subscriptions is not None else [],'version':{'version':'2026.11.10'}}
  class Response:
   status=200
   def __init__(self,data):self.data=data
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self):return json.dumps(self.data).encode()
  fake=mock.Mock();fake.request.urlopen.side_effect=lambda url,**kwargs:Response(responses[url.rsplit('/',1)[-1]])
  self.ns['urllib']=fake
  return self.ns['metube_idle']({'url':'http://localhost:8081/'})
 def test_idle_history_preserved(self):self.assertEqual(self.idle()['history_count'],46)
 def test_active_queue_rejected(self):
  for key in ['queue','pending']:
   h={'done':[],'queue':[],'pending':[]};h[key]=[{}]
   with self.assertRaisesRegex(AssertionError,'active work'):self.idle(h)
 def test_subscriptions_rejected(self):
  with self.assertRaisesRegex(AssertionError,'subscriptions'):self.idle(subscriptions=[{'enabled':False}])
 def test_history_shape_rejected(self):
  with self.assertRaises(AssertionError):self.idle({'done':[],'queue':0,'pending':[]})
if __name__=='__main__':unittest.main()
