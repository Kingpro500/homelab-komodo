import ast,tempfile,threading,time,fcntl,unittest
from pathlib import Path
ROOT=Path(__file__).parents[1]
class LockWait(unittest.TestCase):
 def funcs(self):
  for name in ["ct-package-update.py","low-app-update.py"]:
   p=ROOT/"scripts"/name;n=next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=="acquire_coordinator_lock")
   ns={"fcntl":fcntl};exec(compile(ast.Module(body=[n],type_ignores=[]),str(p),"exec"),ns);yield ns["acquire_coordinator_lock"]
 def test_waits_then_obtains_same_lock(self):
  for fn in self.funcs():
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"lock";held=open(p,"a");fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
    release=threading.Thread(target=lambda:(time.sleep(.03),fcntl.flock(held,fcntl.LOCK_UN)));release.start()
    got=fn(str(p),timeout=1,poll=.01);got.close();release.join();held.close()
 def test_timeout_does_not_bypass_existing_lock(self):
  for fn in self.funcs():
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"lock"
    with open(p,"a") as held:
     fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
     with self.assertRaises(TimeoutError):fn(str(p),timeout=.02,poll=.01)
if __name__=="__main__":unittest.main()
