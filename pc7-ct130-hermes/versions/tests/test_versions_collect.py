import importlib.util, json, os, tempfile, unittest
from unittest.mock import patch

P = os.path.join(os.path.dirname(__file__), "..", "versions_collect.py")
spec = importlib.util.spec_from_file_location("vc", P); vc = importlib.util.module_from_spec(spec); spec.loader.exec_module(vc)

class CollectorTests(unittest.TestCase):
    def test_allowlist_and_forbidden_before_per_server_calls(self):
        calls=[]
        def api(kind, payload):
            calls.append((kind, payload))
            if payload[0] == "ListServers": return [{"id":"bad","name":"CT200"},{"id":next(iter(vc.ALLOWED_SERVER_IDS))}]
            if payload[0] == "ListDockerContainers": return [{"id":"x","name":"Emby","image":"x:1"},{"id":"ok","image":"x:1"}]
            return {"digest":"sha256:a"}
        with patch.object(vc, "_komodo", side_effect=api), patch.object(vc, "_upstream", return_value={"tags":["1","2"]}):
            r=vc.collect()
        self.assertEqual([x[1][0] for x in calls], ["ListServers","ListDockerContainers","InspectDockerContainer"])
        self.assertEqual(r["identities"][0]["container_id"], "ok")

    def test_latest_and_newest_stable(self):
        with patch.object(vc, "_upstream", return_value={"tags":["1.0.0","2.1.0","3.0.0-rc1","latest"]}):
            self.assertEqual(vc._upstream_status("library/x","1.0.0","now")["newest_stable"], "2.1.0")
            self.assertEqual(vc._upstream_status("library/x","latest","now")["status"], "unknown")

    def test_failure_preserves_valid_dataset(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"versions.json"); old={"status":"verified","generated_at":"old","value":1}
            vc.save(path, old)
            with patch.object(vc, "collect", return_value={"status":"unknown"}):
                self.assertEqual(vc.collect_and_store(path), old)
            self.assertEqual(vc.load(path), old)

    def test_atomic_save_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,"x.json"); vc.save(p,{"status":"verified"})
            with open(p) as f: self.assertEqual(json.load(f)["status"],"verified")

if __name__ == "__main__": unittest.main()
