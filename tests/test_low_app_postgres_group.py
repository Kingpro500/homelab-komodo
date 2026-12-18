import importlib.util,json,copy,unittest
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).parents[1]/"scripts/low-app-update-engine.py"
spec=importlib.util.spec_from_file_location("pg_engine",P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class PostgresGroups(unittest.TestCase):
 def setUp(self):
  self.p=copy.deepcopy(m.PROFILES["semaphore-109"]);self.spec=self.p["postgres_dependency"]
  self.db={"Id":"d"*64,"Image":self.spec["image_id"],"Config":{"Image":self.spec["image"]},"State":{"Running":True},"Mounts":[{"Source":x[0],"Destination":x[1],"RW":x[2],"Type":x[3]} for x in self.spec["mounts"]]}
  self.calls=[]
 def fake_run(self,args,*a,**kw):
  self.calls.append(args)
  if args[:2]==["docker","stop"]:self.db["State"]["Running"]=False
  if args[:2]==["docker","start"]:self.db["State"]["Running"]=True
  return ""
 def test_unqualified_profile_cannot_exclude_dependency(self):
  p=copy.deepcopy(self.p);p["id"]="unqualified"
  with self.assertRaises(AssertionError):m.pg_group(p)
 def test_wrong_ct_or_database_name_is_rejected(self):
  for key,value in [("ct",400),("node","pc8")]:
   p=copy.deepcopy(self.p);p[key]=value
   with self.assertRaises(AssertionError):m.pg_group(p)
  self.p["postgres_dependency"]["name"]="someone-elses-db"
  with self.assertRaises(AssertionError):m.pg_group(self.p)
 def test_only_declared_db_is_excluded_from_neighbors(self):
  with patch.object(m,"witnesses",return_value={"/semaphore-postgres":[1],"/neighbor":[2]}):
   self.assertEqual(m.group_witnesses(self.p),{"/neighbor":[2]})
 def test_stop_start_preserves_database_identity(self):
  old=copy.deepcopy(self.db)
  with patch.object(m,"inspect",side_effect=lambda n:copy.deepcopy(self.db)),patch.object(m,"run",side_effect=self.fake_run),patch.object(m,"mounts_key",return_value=[]),patch.object(m,"runtime_key",return_value=[]):
   m.pg_stop(self.p,old,None);self.assertFalse(self.db["State"]["Running"])
   m.pg_start(self.p,old,None);self.assertTrue(self.db["State"]["Running"])
  self.assertEqual(self.db["Id"],old["Id"]);self.assertEqual(self.db["Image"],old["Image"])
  self.assertEqual(self.calls[0][:2],["docker","stop"]);self.assertEqual(self.calls[1][:2],["docker","start"])
 def test_image_change_prevents_start(self):
  old=copy.deepcopy(self.db);self.db["Image"]="sha256:"+"f"*64
  with patch.object(m,"inspect",return_value=self.db),patch.object(m,"run",side_effect=self.fake_run):
   with self.assertRaises(AssertionError):m.pg_start(self.p,old,None)
  self.assertEqual(self.calls,[])
 def test_identities_allow_additions_but_not_loss(self):
  m.pg_verify_ids({"users":{"1"}},{"users":{"1","2"}})
  with self.assertRaises(AssertionError):m.pg_verify_ids({"users":{"1"}},{"users":set()})
  with self.assertRaises(AssertionError):m.pg_verify_ids({"users":{"1"}},{"users":{"1","2"}},exact=True)
 def test_other_database_clients_block_before_stop(self):
  app={"Mounts":[{"Source":x,"RW":True} for x in self.p["rw"] if x not in self.spec["rw"]],"NetworkSettings":{"Networks":{"default":{"IPAddress":"172.1.0.2"}}}}
  with patch.object(m,"inspect",return_value=self.db),patch.object(m,"check_policy"),patch.object(m,"pg_query",return_value="172.1.0.99"):
   with self.assertRaises(AssertionError):m.pg_check(self.p,app,{"services":{self.spec["service"]:{}}})
 def test_missing_db_data_root_is_rejected(self):
  self.p["postgres_dependency"]["rw"]=[]
  app={"Mounts":[],"NetworkSettings":{"Networks":{}}}
  with patch.object(m,"inspect",return_value=self.db),patch.object(m,"check_policy"):
   with self.assertRaises(AssertionError):m.pg_check(self.p,app,{"services":{self.spec["service"]:{}}})
 def test_pre_candidate_failure_requires_unchanged_offline_data(self):
  import tempfile
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);f=p/"data";f.write_text("original");roots={str(p):m.tree(p)}
   m.pg_verify_untouched(roots);f.write_text("changed")
   with self.assertRaises(AssertionError):m.pg_verify_untouched(roots)
 def test_scheduled_work_blocks_only_the_first_rehearsal(self):
  def query(p,sql):
   if "ILIKE" in sql:return "project__schedule"
   if "WHERE status" in sql:return "0"
   return "1"
  with patch.object(m,"pg_query",side_effect=query):
   with self.assertRaises(AssertionError):m.pg_rehearsal_idle(self.p,"rehearse")
   m.pg_rehearsal_idle(self.p,"apply")
 def test_active_task_blocks_all_changes(self):
  with patch.object(m,"pg_query",return_value="1"):
   with self.assertRaises(AssertionError):m.pg_rehearsal_idle(self.p,"apply")
 def test_pre_stop_activity_is_explicitly_recorded_at_snapshot(self):
  before={"users":{"1"}};after={"users":{"1","2"}};r={}
  self.assertEqual(m.pg_snapshot_baseline(before,after,r),after)
  self.assertTrue(r["postgres_presnapshot_activity"])
  self.assertEqual(r["postgres_identity_counts_before_stop"],{"users":1})
  self.assertEqual(r["postgres_identity_counts_at_backup"],{"users":2})
if __name__=="__main__":unittest.main()
