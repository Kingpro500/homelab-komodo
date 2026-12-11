import importlib.util, json, os, tempfile, unittest
from unittest.mock import patch
P = os.path.join(os.path.dirname(__file__), "..", "versions_collect.py")
spec = importlib.util.spec_from_file_location("vc", P); vc = importlib.util.module_from_spec(spec); spec.loader.exec_module(vc)

class CollectorTests(unittest.TestCase):
    def test_allowlist_and_forbidden_before_per_server_calls(self):
        calls=[]
        def api(kind, payload):
            calls.append((kind, payload))
            if payload[0] == "ListServers": return [{"id":"bad"},{"id":next(iter(vc.ALLOWED_SERVER_IDS))}]
            if payload[0] == "ListDockerContainers": return [{"id":"x","name":"Emby","image":"library/nginx:1.0.0"},{"id":"ok","image":"library/nginx:1.0.0"}]
            return {"digest":"sha256:a"}
        with patch.object(vc, "_komodo", side_effect=api), patch.object(vc, "_upstream", return_value={"complete":True,"tags":["1.0.0"]}):
            r=vc.collect()
        self.assertEqual([x[1][0] for x in calls], ["ListServers","ListDockerContainers","InspectDockerContainer"])
        self.assertEqual(r["identities"][0]["container_id"], "ok")

    def test_pagination_and_failure_registry(self):
        with patch.object(vc, "_mapping", return_value=vc.PRODUCT_MAPPINGS["library/nginx"]), patch("urllib.request.urlopen", side_effect=[FakeResponse({"tags":["1.0.0"],"next":"https://next"}), FakeResponse({"tags":["2.0.0"]})]):
            self.assertEqual(vc._upstream("library/nginx")["tags"], ["1.0.0", "2.0.0"])
        with patch.object(vc, "_mapping", return_value=vc.PRODUCT_MAPPINGS["library/nginx"]), patch("urllib.request.urlopen", side_effect=OSError()):
            self.assertEqual(vc._upstream_status("library/nginx", "1.0.0", "now")["status"], "unknown")

    def test_mapping_and_rules(self):
        self.assertEqual(vc._upstream_status("vendor/tool", "1.0.0", "now")["reason"], "no explicit product mapping")
        with patch.object(vc, "_upstream", return_value={"complete":True,"tags":["1.0.0","2.1.0","3.0.0-rc1","2026.01","latest"]}):
            r=vc._upstream_status("library/nginx", "1.0.0", "now")
            self.assertEqual((r["status"], r["latest"]), ("newer", "2.1.0"))
            self.assertEqual(vc._upstream_status("library/nginx", "3.0.0-rc1", "now")["status"], "unknown")
            self.assertEqual(vc._upstream_status("library/nginx", "latest", "now")["status"], "unknown")

    def test_major_distro_and_uncomparable(self):
        with patch.object(vc, "_upstream", return_value={"complete":True,"tags":["16.1.0","17.0.0"]}):
            self.assertEqual(vc._upstream_status("library/postgres", "16-alpine", "now")["status"], "unknown")
        with patch.object(vc, "_upstream", return_value={"complete":False,"tags":[],"reason":"incomplete"}):
            self.assertEqual(vc._upstream_status("library/nginx", "1.0.0", "now")["status"], "unknown")

    def test_no_last_valid_and_partial_failure(self):
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,"versions.json")
            with patch.object(vc, "collect", return_value={"status":"unknown","errors":[{"error":"x"}]}):
                r=vc.collect_and_store(p)
            self.assertEqual(r["status"], "unknown"); self.assertEqual(vc.load(p)["status"], "unknown")
            old={"status":"verified","generated_at":"old","value":1}; vc.save(p, old)
            with patch.object(vc, "collect", return_value={"status":"unknown","errors":[{"error":"partial"}]}):
                r=vc.collect_and_store(p)
            self.assertEqual(r["generated_at"], "old"); self.assertEqual(r["collection_errors"][0]["error"], "partial")

    def test_unknown_servers_never_called(self):
        with patch.object(vc, "_komodo", return_value=[{"id":"unknown"}]) as api:
            vc.collect()
        self.assertEqual(api.call_count, 1)

    def test_atomic_save_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,"x.json"); vc.save(p,{"status":"verified"})
            with open(p) as f: self.assertEqual(json.load(f)["status"],"verified")

class FakeResponse:
    def __init__(self, data): self.data=data
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return json.dumps(self.data).encode()

if __name__ == "__main__": unittest.main()
