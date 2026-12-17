import ast,copy,json,os,re,sqlite3,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ENGINE=ROOT/'scripts/low-app-update-engine.py'
class NetalertxBehavior(unittest.TestCase):
 def setUp(self):
  ns={'Path':Path,'os':os,'re':re,'sqlite3':sqlite3,'json':json}
  names={'sqlite_identities','verify_sqlite_identities','mounts_key','runtime_key','restart_preserved_container','restore_original_runtime'}
  nodes=[n for n in ast.parse(ENGINE.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]
  exec(compile(ast.Module(body=nodes,type_ignores=[]),str(ENGINE),'exec'),ns);self.ns=ns
 def test_real_sqlite_inventory_allows_addition_rejects_loss(self):
  with tempfile.TemporaryDirectory() as directory:
   path=Path(directory)/'app.db';db=sqlite3.connect(path);db.execute('CREATE TABLE Devices(devMac TEXT)');db.executemany('INSERT INTO Devices VALUES(?)',[('AA:01',),('BB:02',)]);db.commit()
   p={'rw':[directory],'sqlite_identity_checks':[{'file':str(path),'table':'Devices','column':'devMac','casefold':True}]}
   before=self.ns['sqlite_identities'](p);db.execute("INSERT INTO Devices VALUES('CC:03')");db.commit()
   self.assertTrue(self.ns['verify_sqlite_identities'](before,self.ns['sqlite_identities'](p)))
   db.execute("DELETE FROM Devices WHERE devMac='AA:01'");db.commit()
   with self.assertRaises(AssertionError):self.ns['verify_sqlite_identities'](before,self.ns['sqlite_identities'](p))
   db.close()
 def test_inventory_outside_backup_and_unsafe_selector_rejected(self):
  with tempfile.TemporaryDirectory() as directory:
   path=Path(directory)/'app.db';sqlite3.connect(path).close()
   for roots,table in [(['/outside'],'Devices'),([directory],'Devices;DROP')]:
    p={'rw':roots,'sqlite_identity_checks':[{'file':str(path),'table':table,'column':'devMac'}]}
    with self.assertRaises(AssertionError):self.ns['sqlite_identities'](p)
 def fixture(self):
  return {'Id':'old-id','Image':'old-image','Name':'/netalertx','Config':{'Image':'old-tag'},'Mounts':[{'Source':'/opt/netalertx','Destination':'/data','RW':True,'Type':'bind'}],'HostConfig':{'NetworkMode':'host'},'State':{'Running':False}}
 def test_preserved_host_container_only_target_started(self):
  before=self.fixture();self.ns['inspect']=lambda name:copy.deepcopy(before);calls=[];self.ns['run']=lambda a,*args:calls.append(a)
  self.assertTrue(self.ns['restore_original_runtime']({'name':'netalertx','service':'netalertx'},before,'old-image',['docker','compose','-p','project'],Path('/backup')))
  self.assertEqual(calls,[['docker','start','netalertx']])
 def test_recreated_host_target_uses_no_deps_no_pull_rollback(self):
  before=self.fixture();current=copy.deepcopy(before);current.update(Id='candidate-id',Image='candidate-image');current['State']['Running']=True
  self.ns['inspect']=lambda name:current;calls=[];self.ns['run']=lambda a,*args:calls.append(a);cmd=['docker','compose','-p','project','-f','source.json']
  self.assertFalse(self.ns['restore_original_runtime']({'name':'netalertx','service':'netalertx'},before,'old-image',cmd,Path('/backup')))
  self.assertEqual(calls,[cmd+['up','-d','--no-deps','--force-recreate','--pull','never','netalertx']])
if __name__=='__main__':unittest.main()
