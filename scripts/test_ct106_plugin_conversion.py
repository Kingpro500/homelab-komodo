import importlib.util,json,tempfile,hashlib,unittest,re,os
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location("conversion_engine",HERE/"ct-package-update-engine.py");m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Conversion(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);self.archive=self.root/"archives";self.archive.mkdir()
  self.artifacts={}
  for n in m.OLD_PLUGINS+m.NEW_PLUGINS:
   p=self.archive/n;p.mkdir();deb=p/(n+".deb");deb.write_text(n)
   self.artifacts[n]={"deb":str(deb),"version":"5.8.1-1~debian.13~trixie" if n=="docker-compose-plugin" else ("0.39.1-1~debian.13~trixie" if n=="docker-buildx-plugin" else "old-"+n),"sha256":m.sha(deb)}
  f=self.archive/"artifact-proof.json";f.write_text(json.dumps({"packages":self.artifacts}))
  self.versions={n:self.artifacts[n]["version"] for n in m.OLD_PLUGINS};self.events=[];self.extra=False;self.drift=False;self.partial_remove=False;self.partial_install=False;self.held=False
  for k,v in {"CONVERSION_ROOT":self.archive,"CONVERSION_PROOF_SHA":m.sha(f),"BACKUP_ROOT":self.root/"backup","LOCKFILE":str(self.root/"lock")}.items():
   p=patch.object(m,k,v);p.start();self.addCleanup(p.stop)
  for k,v in {"run":self.fake_run,"debian13":lambda:True,"apt_insecure":lambda:[],"docker_sources":lambda:[{"suite":"trixie"}],"apt_refresh":lambda:None,
   "conversion_installed":lambda n:self.versions.get(n),"conversion_present":lambda n:n in self.versions,"conversion_payload":lambda d:{"fixture":{}},"conversion_files_match":lambda x:True,
   "runtime_proof":self.runtime,"health":lambda profile:{"compose":"5.8.1" if "docker-compose-plugin" in self.versions else "2.26.1"},
   "packages":lambda:dict(self.versions,**{"docker-ce":"29.9.3"}),"witnesses":lambda:{}}.items():
   p=patch.object(m,k,v);p.start();self.addCleanup(p.stop)
 def runtime(self):
  return {"services":{"docker":1,"periphery":2},"mounts":{},"intent":{},"containers":{"drift":self.drift and "docker-compose-plugin" in self.versions},"plugin":str(m.BINARY)}
 def fake_run(self,a,timeout=45,cwd=None):
  self.events.append(a)
  if a[:2]==["dpkg-deb","-f"]:
   name=Path(a[2]).stem;return name if a[3]=="Package" else self.artifacts[name]["version"]
  if a[:2]==["dpkg-deb","--control"]:return ""
  if a[:2]==["apt-mark","showhold"]:return "docker-compose" if self.held else ""
  if a[:2]==["apt-cache","policy"]:
   n=a[2];return " Candidate: "+self.artifacts[n]["version"]+"\n "+m.mark("trixie")
  if a[:2]==["apt-cache","show"]:
   n=a[2].split("=")[0];d=self.artifacts[n];return "Version: "+d["version"]+"\nArchitecture: amd64\nSHA256: "+d["sha256"]
  if a[:2]==["apt-get","-s"]:
   self.assertTrue(set(n+"-" for n in m.OLD_PLUGINS)<=set(a),"simulation must explicitly request both intended removals")
   return "\n".join(["Remv "+n for n in m.OLD_PLUGINS]+["Inst "+n for n in m.NEW_PLUGINS]+(["Inst docker-ce"] if self.extra else []))
  if a[:2] in (["dpkg","--remove"],["dpkg","--purge"]):
   for n in a[2:]:
    self.versions.pop(n,None)
    if self.partial_remove and n==m.OLD_PLUGINS[0]:self.partial_remove=False;raise RuntimeError("partial remove")
   return ""
  if a[:2]==["dpkg","-i"]:
   for p in a[2:]:
    n=Path(p).stem;self.versions[n]=self.artifacts[n]["version"]
    if self.partial_install and n==m.NEW_PLUGINS[0]:self.partial_install=False;raise RuntimeError("partial install")
   return ""
  raise AssertionError("unexpected fixed command "+repr(a))
 def binding(self):return self.artifacts["docker-compose-plugin"]["version"]+"@"+self.artifacts["docker-compose-plugin"]["sha256"]
 def test_unbound_conversion_apply_is_rejected(self):
  old=dict(self.versions);r=m.execute_conversion("ct106-compose","apply","6")
  self.assertFalse(r["changed"]);self.assertIn("bound rehearsal",r["error"]);self.assertEqual(old,self.versions)
 def test_mismatched_bound_hash_is_rejected(self):
  r=m.execute_conversion("ct106-compose","apply","7",self.binding()+"bad")
  self.assertFalse(r["changed"]);self.assertIn("candidate changed",r["error"])
 def test_partial_original_removal_is_recovered(self):
  self.partial_remove=True;old=dict(self.versions);r=m.execute_conversion("ct106-compose","apply","8",self.binding())
  self.assertEqual(r["status"],"PACKAGE_ROLLED_BACK");self.assertEqual(old,self.versions)
 def test_partial_candidate_installation_is_recovered(self):
  self.partial_install=True;old=dict(self.versions);r=m.execute_conversion("ct106-compose","apply","9",self.binding())
  self.assertEqual(r["status"],"PACKAGE_ROLLED_BACK");self.assertEqual(old,self.versions)
 def test_held_package_is_not_changed(self):
  self.held=True;r=m.execute_conversion("ct106-compose","apply","10",self.binding())
  self.assertFalse(r["changed"]);self.assertIn("held",r["error"])
 def test_rehearsal_restores_both_original_packages(self):
  old=dict(self.versions);r=m.execute_conversion("ct106-compose","rehearse","1")
  self.assertEqual(r["status"],"ROLLBACK_REHEARSAL_PASSED");self.assertTrue(r["rollback"]["success"] and r["rollback"]["both_original_packages_restored"]);self.assertEqual(old,self.versions)
 def test_apply_only_changes_the_two_plugins(self):
  r=m.execute_conversion("ct106-compose","apply","2",self.binding())
  self.assertTrue(r["ok"]);self.assertEqual(set(self.versions),set(m.NEW_PLUGINS));self.assertFalse(any(a[0]=="systemctl" or a[0]=="docker" and any(v in a for v in ["stop","restart","up"]) for a in self.events))
 def test_engine_dependency_change_is_rejected_before_mutation(self):
  self.extra=True;old=dict(self.versions);r=m.execute_conversion("ct106-compose","apply","3",self.binding())
  self.assertFalse(r["changed"]);self.assertEqual(old,self.versions);self.assertIn("unexpected package installations",r["error"])
 def test_runtime_drift_restores_plugins(self):
  self.drift=True;old=dict(self.versions);r=m.execute_conversion("ct106-compose","apply","4",self.binding())
  self.assertEqual(r["status"],"PACKAGE_ROLLED_BACK");self.assertEqual(old,self.versions)
 def test_changed_archive_rejected_before_mutation(self):
  Path(self.artifacts["docker-buildx"]["deb"]).write_text("tampered")
  r=m.execute_conversion("ct106-compose","apply","5",self.binding());self.assertFalse(r["changed"]);self.assertIn("archive changed",r["error"])
class RealPayload(unittest.TestCase):
 def test_file_tampering_is_detected(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/"fixture";p.write_text("old");st=p.stat();expected={str(p):{"kind":"file","uid":st.st_uid,"gid":st.st_gid,"mode":st.st_mode&0o777,"sha256":m.sha(p)}}
   self.assertTrue(m.conversion_files_match(expected));p.write_text("tampered")
   with self.assertRaises(AssertionError):m.conversion_files_match(expected)
 def test_actual_deb_payload_metadata_and_privilege_gate(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t)/"pkg";(root/"DEBIAN").mkdir(parents=True);(root/"DEBIAN").chmod(0o755)
   (root/"DEBIAN/control").write_text("Package: ct106-fixture\nVersion: 1\nArchitecture: amd64\nMaintainer: Fixture <fixture@example.invalid>\nDescription: isolated payload test\n")
   f=root/"usr/libexec/docker/cli-plugins/fixture";f.parent.mkdir(parents=True);f.write_text("fixture");f.chmod(0o755);deb=Path(t)/"fixture.deb"
   m.sp.run(["dpkg-deb","--root-owner-group","-b",str(root),str(deb)],check=True,capture_output=True)
   payload=m.conversion_payload(deb);self.assertEqual(payload["/usr/libexec/docker/cli-plugins/fixture"]["sha256"],m.sha(f));self.assertEqual(payload["/usr/libexec/docker/cli-plugins/fixture"]["uid"],0)
   f.chmod(0o4755);m.sp.run(["dpkg-deb","--root-owner-group","-b",str(root),str(deb)],check=True,capture_output=True)
   with self.assertRaises(AssertionError):m.conversion_payload(deb)
if __name__=="__main__":unittest.main()
