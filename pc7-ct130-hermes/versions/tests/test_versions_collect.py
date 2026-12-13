import importlib.util, json, os, tempfile, unittest
from unittest.mock import patch
P = os.path.join(os.path.dirname(__file__), "..", "versions_collect.py")
spec = importlib.util.spec_from_file_location("vc", P); vc = importlib.util.module_from_spec(spec); spec.loader.exec_module(vc)

class FakeResponse:
    def __init__(self, data, headers=None): self.data, self.headers = data, headers or {}
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return json.dumps(self.data).encode()

class CollectorTests(unittest.TestCase):
    def test_exact_allowlist_before_per_server_calls(self):
        calls=[]
        def api(kind, payload):
            calls.append((kind, payload))
            if payload[0] == "ListServers": return [{"id":"a","name":"pc7-ct999-bad"},{"id":"b","name":"pc7-ct130-hermes"}]
            if payload[0] == "ListDockerContainers": return [{"id":"ok","image":"library/nginx:1.2.3"}]
            return {"digest":"sha256:a"}
        with patch.object(vc, "_proxmox", return_value=[]), patch.object(vc, "_verified_targets", return_value=[{"vmid":130,"hostname":"pc7-ct130-hermes","node":"pc7","connect_as":"pc7-ct130-hermes"}]), patch.object(vc, "_komodo", side_effect=api), patch.object(vc, "_upstream", return_value={"complete":True,"tags":["1.2.3"]}): vc.collect()
        self.assertEqual([x[1][0] for x in calls], ["ListServers","ListDockerContainers","InspectDockerContainer"])

    def test_forbidden_server_never_gets_periphery_calls(self):
        calls=[]
        with patch.object(vc, "_proxmox", return_value=[]), patch.object(vc, "_komodo", side_effect=lambda kind, payload: calls.append(payload[0]) or []), patch.object(vc, "_verified_targets", return_value=[{"vmid":200,"hostname":"pc6-ct200-emby","node":"pc6"}]):
            result = vc.collect()
        self.assertEqual(calls, ["ListServers"])
        self.assertEqual(result["servers"], [])

    def test_rfc5988_link_and_limit(self):
        responses = [FakeResponse({"tags":["1.2.3"]}, {"Link":"<https://registry-1.docker.io/v2/library/nginx/tags/list?n=2>; rel=\"next\""}), FakeResponse({"tags":["1.2.4"]})]
        with patch("urllib.request.urlopen", side_effect=responses): self.assertEqual(vc._upstream("library/nginx")["tags"], ["1.2.3", "1.2.4"])
        with patch("urllib.request.urlopen", return_value=FakeResponse({"tags":[]}, {"Link":"<https://next>; rel=\"last\""})):
            self.assertFalse(vc._upstream("library/nginx")["complete"])
        with patch.object(vc, "_MAX_PAGES", 1), patch("urllib.request.urlopen", return_value=FakeResponse({"tags":[]}, {"Link":"<https://next>; rel=\"next\""})):
            self.assertFalse(vc._upstream("library/nginx")["complete"])

    def test_401_bearer_token(self):
        err = __import__("urllib.error", fromlist=["HTTPError"]).HTTPError("u", 401, "x", {"WWW-Authenticate":"Bearer realm=\"https://auth.docker.io/token\",service=\"registry-1.docker.io\",scope=\"repository:library/nginx:pull\""}, None)
        with patch("urllib.request.urlopen", side_effect=[err, FakeResponse({"token":"secret"}), FakeResponse({"tags":["1.2.3"]})]) as call:
            self.assertTrue(vc._upstream("library/nginx")["complete"])
            self.assertEqual(call.call_args.args[0].headers["Authorization"], "Bearer secret")

    def test_rules_and_status_names(self):
        with patch.object(vc, "_upstream", return_value={"complete":True,"tags":["1.2.3","1.2.4","2.0.0"]}):
            r=vc._upstream_status("library/nginx", "1.2.3", "now")
            self.assertEqual((r["status"], r["latest"]), ("newer_available", "1.2.4"))
        with patch.object(vc, "_upstream", return_value={"complete":True,"tags":["1.2.3"]}):
            self.assertEqual(vc._upstream_status("library/nginx", "1.2.3", "now")["status"], "installed_newest")
        with patch.object(vc, "_upstream", return_value={"complete":True,"tags":["16.1.0","17.0.0"]}):
            self.assertEqual(vc._upstream_status("library/postgres", "16-alpine", "now")["status"], "unknown")
        self.assertEqual(vc._upstream_status("library/nginx", "2026.01", "now")["status"], "unknown")
        self.assertEqual(vc._upstream_status("vendor/tool", "1.0.0", "now")["status"], "unknown")

    def test_registry_source_and_major_distro_are_unknown(self):
        with patch.object(vc, "_upstream", return_value={"complete":True,"tags":["16.1.0","16.2.0"]}):
            result = vc._upstream_status("library/postgres", "16.1.0", "now")
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["source_url"], "https://registry-1.docker.io/v2/library/postgres/tags/list")
        self.assertEqual(result["vendor_reference"], "https://github.com/docker-library/postgres")
        self.assertEqual(vc._upstream_status("vendor/tool", "1.0.0", "now")["status"], "unknown")

    def test_rejects_malicious_pagination_and_bearer_challenge(self):
        for link in (
            '<https://evil.example/v2/library/nginx/tags/list>; rel="next"',
            '<http://registry-1.docker.io/v2/library/nginx/tags/list>; rel="next"',
            '<https://registry-1.docker.io/v2/library/redis/tags/list>; rel="next"',
        ):
            with patch("urllib.request.urlopen", return_value=FakeResponse({"tags":[]}, {"Link":link})):
                self.assertFalse(vc._upstream("library/nginx")["complete"])
        err = __import__("urllib.error", fromlist=["HTTPError"]).HTTPError("u", 401, "x", {"WWW-Authenticate":"Bearer realm=\"https://evil.example/token\",service=\"registry-1.docker.io\",scope=\"repository:library/nginx:pull\""}, None)
        with patch("urllib.request.urlopen", side_effect=[err]) as call:
            self.assertFalse(vc._upstream("library/nginx")["complete"])
            self.assertEqual(call.call_count, 1)

    def test_preserve_last_valid_and_atomic_save(self):
        with tempfile.TemporaryDirectory() as d:
            p=os.path.join(d,"versions.json")
            old={"status":"verified","generated_at":"old","value":1}; vc.save(p, old)
            with patch.object(vc, "collect", return_value={"status":"unknown","errors":[{"error":"partial"}]}):
                r=vc.collect_and_store(p)
            self.assertEqual(r["generated_at"], "old"); self.assertEqual(r["collection_status"], "unknown")
            self.assertEqual(vc.load(p)["generated_at"], "old")
            with patch.object(vc, "collect", return_value={"status":"unknown","errors":[{"error":"x"}]}):
                p2=os.path.join(d,"new.json"); r=vc.collect_and_store(p2)
            self.assertEqual(r["status"], "unknown"); self.assertEqual(vc.load(p2)["status"], "unknown")

    def test_guest_identity_is_exact_and_json_word_is_not_enough(self):
        target = {"vmid":130,"hostname":"pc7-ct130-hermes","connect_as":"pc7-ct130-hermes"}
        self.assertTrue(vc._server_matches({"id":"any-id","name":"pc7-ct130-hermes","description":"connect_as"}, target))
        self.assertFalse(vc._server_matches({"id":"any-id","name":"other","description":"pc7-ct130-hermes connect_as"}, target))
        self.assertTrue(vc._server_matches({"id":"unknown","name":"pc7-ct130-hermes"}, target))

    def test_forbidden_and_stopped_targets_are_excluded_before_guest_read(self):
        with patch.object(vc, "_proxmox", side_effect=[[{"node":"pc7"}], [{"vmid":200,"name":"pc7-ct200-emby","status":"running"},{"vmid":203,"name":"pc7-ct203-emby","status":"running"},{"vmid":130,"name":"pc7-ct130-hermes","status":"stopped"}]]), patch.object(vc, "_guest_connect_as") as guest:
            self.assertEqual(vc._verified_targets(), [])
            guest.assert_not_called()

    def test_https_requires_explicit_ca(self):
        setattr(vc, "ENV", {"PROXMOX_URL":"https://pve.example:8006","PROXMOX_TOKEN_ID":"x","PROXMOX_TOKEN_SECRET":"y"})
        with self.assertRaisesRegex(RuntimeError, "cluster CA"):
            vc._proxmox("get", "nodes")
        setattr(vc, "ENV", None)

    def test_partial_identity_failure_marks_only_unknown_without_periphery_call(self):
        calls=[]
        with patch.object(vc, "_proxmox", return_value=[]), patch.object(vc, "_verified_targets", return_value=[{"vmid":130,"hostname":"pc7-ct130-hermes","node":"pc7","connect_as":"pc7-ct130-hermes"}]), patch.object(vc, "_komodo", side_effect=lambda kind,payload: calls.append(payload[0]) or ([{"id":"unknown","name":"pc7-ct130-hermes"},{"id":"duplicate","name":"pc7-ct130-hermes"}] if payload[0]=="ListServers" else [])):
            result=vc.collect()
        self.assertEqual(calls, ["ListServers"])
        self.assertEqual(len(result["unknown_targets"]), 1)

    def test_offline_node_skips_lxc_and_timeout_keeps_other_node(self):
        calls=[]
        def prox(kind, path):
            calls.append(path)
            if path == "nodes": return [{"node":"pc1","online":0,"status":"offline"},{"node":"pc7","online":1,"status":"online"}]
            if path == "nodes/pc7/lxc": return []
            raise TimeoutError(path)
        with patch.object(vc, "_proxmox", side_effect=prox), patch.object(vc, "_komodo", return_value=[]):
            r=vc.collect()
        self.assertNotIn("nodes/pc1/lxc", calls); self.assertIn("nodes/pc7/lxc", calls)
        self.assertEqual(r["nodes"][0]["status"], "offline")

    def test_two_exact_server_matches_are_allowed_without_static_id(self):
        targets=[{"vmid":130,"hostname":"pc7-ct130-hermes","node":"pc7","connect_as":"pc7-ct130-hermes"},{"vmid":310,"hostname":"pc8-ct310-n8n","node":"pc8","connect_as":"pc8-ct310-n8n"}]
        with patch.object(vc, "_proxmox", return_value=[]), patch.object(vc, "_verified_targets", return_value=targets), patch.object(vc, "_komodo", side_effect=lambda k,p: [{"id":"one","name":"pc7-ct130-hermes"},{"id":"two","name":"pc8-ct310-n8n"}] if p[0]=="ListServers" else []):
            r=vc.collect()
        self.assertEqual({x["id"] for x in r["servers"]},{"one","two"})

if __name__ == "__main__": unittest.main()