#!/usr/bin/env python3
"""Read-only Komodo version collection for the Hermes audit service."""
import json, os, re, tempfile, threading, time, urllib.parse, urllib.request
from datetime import datetime, timezone

_LOCK = threading.Lock()
_TIMEOUT = 20


def _env():
    return globals().get("ENV", os.environ)


def _komodo(kind, payload):
    env = _env()
    base = env.get("KOMODO_ADDRESS", "http://10.0.0.117:9120").rstrip("/")
    req = urllib.request.Request(base + "/" + kind + "/" + payload[0],
        data=json.dumps(payload[1]).encode(), method="POST",
        headers={"Content-Type":"application/json", "X-Api-Key":env.get("KOMODO_API_KEY", ""),
                 "X-Api-Secret":env.get("KOMODO_API_SECRET", "")})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as response:
        return json.loads(response.read())


def _items(data):
    if isinstance(data, list): return data
    for key in ("servers", "containers", "docker_containers", "data", "list"):
        if isinstance(data, dict) and isinstance(data.get(key), list): return data[key]
    return []


def _server_id(server):
    return server.get("id") or server.get("_id") or server.get("server_id")


def _container_id(c):
    return c.get("id") or c.get("container_id") or c.get("name")


def _image(c):
    return c.get("image") or c.get("image_name") or c.get("config", {}).get("image")


def _is_forbidden(c):
    text = json.dumps(c, ensure_ascii=False).lower()
    return any(re.search(r"(?:ct|vm)[ _-]?20[03](?:\b|[-_])", text) for _ in [0]) or "emby" in text


def _image_parts(ref):
    if not isinstance(ref, str) or not ref: return None
    ref = ref.split("@", 1)[0]
    last = ref.rsplit("/", 1)[-1]
    if ":" in last: name, tag = ref.rsplit(":", 1)
    else: name, tag = ref, "latest"
    return name, tag


def _upstream(name):
    # Official Docker Hub tags are the only authoritative source for Docker Hub images.
    if "/" not in name: repo = "library/" + name
    else: repo = name
    url = "https://registry-1.docker.io/v2/%s/tags/list" % urllib.parse.quote(repo, safe="/")
    req = urllib.request.Request(url, headers={"Accept":"application/json"})
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r: data = json.loads(r.read())
        tags = [str(t) for t in data.get("tags", []) if t]
        return {"source":"dockerhub", "tags":tags}
    except Exception:
        # Docker Hub often requires a bearer token. Use its documented token endpoint.
        token_url = "https://auth.docker.io/token?service=registry.docker.io&scope=" + urllib.parse.quote("repository:%s:pull" % repo)
        with urllib.request.urlopen(token_url, timeout=_TIMEOUT) as r: token = json.loads(r.read()).get("token")
        req = urllib.request.Request(url, headers={"Authorization":"Bearer " + token, "Accept":"application/json"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r: data = json.loads(r.read())
        return {"source":"dockerhub", "tags":[str(t) for t in data.get("tags", []) if t]}


def _status(name, tag):
    if tag == "latest": return "unknown", "latest is not a version"
    try:
        data = _upstream(name)
        if tag not in data["tags"]: return "unknown", "installed tag not verified upstream"
        return "verified", None
    except Exception as exc:
        return "unknown", "upstream unavailable: " + type(exc).__name__


def collect():
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = {"generated_at":now, "source":"Komodo read API and official Docker Hub tags",
              "servers":[], "identities":[], "images":[], "installed_tags":{},
              "installed_digests":{}, "upstream_verified_version":{}, "status":"verified",
              "errors":[], "previous_valid_at":None}
    try:
        servers = _items(_komodo("read", ("ListServers", {"limit":1000})))
        result["servers"] = [{"id":_server_id(s), "name":s.get("name"), "description":s.get("description")} for s in servers]
        for s in servers:
            sid = _server_id(s)
            if not sid: continue
            try:
                containers = _items(_komodo("read", ("ListDockerContainers", {"server":sid, "limit":1000})))
            except Exception as exc:
                result["errors"].append({"server":sid,"error":type(exc).__name__}); continue
            for c in containers:
                if _is_forbidden(c): continue
                cid, image = _container_id(c), _image(c)
                ident = {"server_id":sid, "container_id":cid, "name":c.get("name"), "image":image}
                result["identities"].append(ident)
                if not image: result["errors"].append({"container":cid,"error":"image unavailable"}); continue
                parts = _image_parts(image)
                if not parts: continue
                name, tag = parts
                result["images"].append(image); result["installed_tags"][image] = tag
                item_status, item_reason = _status(name, tag)
                if item_status != "verified":
                    result["status"] = item_status
                    result["reason"] = item_reason
                else:
                    result["upstream_verified_version"][image] = tag
                try:
                    detail = _komodo("read", ("InspectDockerContainer", {"server":sid,"container":cid}))
                    digest = detail.get("digest") or detail.get("image_digest")
                    if digest: result["installed_digests"][image] = digest
                except Exception as exc: result["errors"].append({"container":cid,"error":type(exc).__name__})
        if result["errors"] and result["status"] == "verified": result["status"] = "unknown"
    except Exception as exc:
        result["status"] = "unavailable"; result["reason"] = "Komodo unavailable: " + type(exc).__name__
        result["errors"].append({"error":type(exc).__name__})
    return result


def load(path):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception: return None


def save(path, result):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="versions.", dir=os.path.dirname(path), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def collect_and_store(path):
    with _LOCK:
        previous = load(path)
        result = collect()
        if previous and previous.get("status") == "verified" and result.get("status") != "verified":
            result["previous_valid_at"] = previous.get("generated_at")
            result["last_valid"] = previous
        save(path, result)
        return result
