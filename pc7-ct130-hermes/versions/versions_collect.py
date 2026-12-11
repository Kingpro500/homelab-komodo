#!/usr/bin/env python3
"""Collect a safe, read-only image version inventory from Komodo."""
import json, os, re, tempfile, threading, urllib.parse, urllib.request
try:
    import fcntl
except ImportError:
    fcntl = None
from datetime import datetime, timezone

ALLOWED_SERVER_IDS = {"6abcbce68543c3aee6060079"}
_TIMEOUT = 20
_LOCK = threading.Lock()


def _env(): return globals().get("ENV", os.environ)

def _komodo(kind, payload):
    env = _env(); base = env.get("KOMODO_ADDRESS", "http://10.0.0.117:9120").rstrip("/")
    req = urllib.request.Request(base + "/" + kind + "/" + payload[0], data=json.dumps(payload[1]).encode(), method="POST", headers={"Content-Type":"application/json", "X-Api-Key": env.get("KOMODO_API_KEY", ""), "X-Api-Secret": env.get("KOMODO_API_SECRET", "")})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as response: return json.loads(response.read())

def _items(data):
    if isinstance(data, list): return data
    if isinstance(data, dict):
        for key in ("servers", "containers", "docker_containers", "data", "list"):
            if isinstance(data.get(key), list): return data[key]
    return []

def _server_id(s): return s.get("id") or s.get("_id") or s.get("server_id")
def _container_id(c): return c.get("id") or c.get("container_id") or c.get("name")
def _image(c): return c.get("image") or c.get("image_name") or c.get("config", {}).get("image")
def _forbidden(c):
    text = json.dumps(c, ensure_ascii=False).lower()
    return bool(re.search(r"(?:ct|vm)[ _-]?20[03](?:\b|[-_])", text) or "emby" in text)

def _image_parts(ref):
    if not isinstance(ref, str) or not ref: return None
    without_digest = ref.split("@", 1)[0]
    last = without_digest.rsplit("/", 1)[-1]
    if ":" in last: return without_digest.rsplit(":", 1)
    return without_digest, "latest"

def _upstream(repo):
    # Only unqualified names and explicit Docker Hub namespaces are mapped here.
    first = repo.split("/", 1)[0]
    if "." in first or ":" in first or first == "localhost":
        raise ValueError("unsupported registry; no explicit mapping")
    repo = "library/" + repo if "/" not in repo else repo
    url = "https://registry-1.docker.io/v2/%s/tags/list" % urllib.parse.quote(repo, safe="/")
    def fetch(headers=None):
        req = urllib.request.Request(url, headers=headers or {"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r: return json.loads(r.read())
    try: data = fetch()
    except Exception:
        token_url = "https://auth.docker.io/token?service=registry.docker.io&scope=" + urllib.parse.quote("repository:%s:pull" % repo)
        with urllib.request.urlopen(token_url, timeout=_TIMEOUT) as r: token = json.loads(r.read())["token"]
        data = fetch({"Authorization": "Bearer " + token, "Accept": "application/json"})
    return {"source": "dockerhub", "tags": [str(x) for x in data.get("tags", []) if x]}

def _version(tag):
    m = re.fullmatch(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-_.]([0-9A-Za-z.-]+))?", tag)
    if not m or m.group(4): return None
    return tuple(int(m.group(i) or 0) for i in (1, 2, 3))

def _upstream_status(name, installed, checked):
    if installed == "latest": return {"status":"unknown", "reason":"latest is not a version", "source":"dockerhub", "checked_at":checked}
    try:
        data = _upstream(name); versions = [(t, _version(t)) for t in data["tags"]]
        stable = [(t, v) for t, v in versions if v is not None]
        if not stable: reason = "no stable upstream version"
        elif installed not in data["tags"]: reason = "installed tag not verified upstream"
        else:
            newest = max(stable, key=lambda x: x[1])[0]
            return {"status":"verified", "installed":installed, "newest_stable":newest, "source":"dockerhub", "checked_at":checked}
        return {"status":"unknown", "reason":reason, "source":"dockerhub", "checked_at":checked}
    except Exception as exc:
        return {"status":"unknown", "reason":"upstream unavailable: " + type(exc).__name__, "source":"dockerhub", "checked_at":checked}

def collect():
    checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = {"generated_at": checked, "source":"Komodo read API and official Docker Hub", "servers":[], "identities":[], "images":[], "installed_tags":{}, "installed_digests":{}, "upstream":{}, "status":"verified", "errors":[]}
    try:
        servers = _items(_komodo("read", ("ListServers", {"limit":1000})))
        for s in servers:
            sid = _server_id(s)
            if sid not in ALLOWED_SERVER_IDS: continue
            result["servers"].append({"id":sid, "name":s.get("name"), "description":s.get("description")})
            try: containers = _items(_komodo("read", ("ListDockerContainers", {"server":sid, "limit":1000})))
            except Exception as exc: result["errors"].append({"server":sid,"error":type(exc).__name__}); continue
            for c in containers:
                if _forbidden(c): continue
                cid, image = _container_id(c), _image(c)
                if not cid or not image: result["errors"].append({"container":cid,"error":"identity or image unavailable"}); continue
                parts = _image_parts(image)
                if not parts: result["errors"].append({"container":cid,"error":"invalid image reference"}); continue
                name, tag = parts
                ident = {"server_id":sid,"container_id":cid,"name":c.get("name"),"image":image,"repository":name,"installed_tag":tag}
                result["identities"].append(ident); result["images"].append(image); result["installed_tags"][image] = tag
                upstream = _upstream_status(name, tag, checked)
                result["upstream"][image] = upstream
                if upstream.get("status") != "verified": result["status"] = "unknown"
                try:
                    detail = _komodo("read", ("InspectDockerContainer", {"server":sid,"container":cid}))
                    digest = detail.get("digest") or detail.get("image_digest")
                    if digest: result["installed_digests"][image] = digest; ident["installed_digest"] = digest
                except Exception as exc: result["errors"].append({"container":cid,"error":type(exc).__name__})
        if result["errors"]: result["status"] = "unknown"
    except Exception as exc:
        result["status"] = "unknown"; result["reason"] = "Komodo unavailable: " + type(exc).__name__; result["errors"].append({"error":type(exc).__name__})
    return result

def load(path):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception: return None

def save(path, result):
    directory = os.path.dirname(path) or "."; os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="versions.", dir=directory, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(result, f, ensure_ascii=False, indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def collect_and_store(path):
    with _LOCK:
        lock_path = path + ".lock"
        with open(lock_path, "a+", encoding="utf-8") as lock:
            if fcntl is not None: fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                previous = load(path); result = collect()
                if result.get("status") == "verified": save(path, result); return result
                if previous and previous.get("status") == "verified": return previous
                save(path, result); return result
            finally:
                if fcntl is not None: fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
