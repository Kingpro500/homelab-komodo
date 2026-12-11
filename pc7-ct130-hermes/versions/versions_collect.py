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

# Deliberately explicit: an image is official only when it is listed here.
PRODUCT_MAPPINGS = {
    "library/nginx": {"source_url": "https://github.com/nginxinc/docker-nginx", "source_type": "github", "release_channel": "stable", "comparison_rule": "semver-stable"},
    "library/redis": {"source_url": "https://github.com/redis/docker-library-redis", "source_type": "github", "release_channel": "stable", "comparison_rule": "semver-stable"},
    "library/postgres": {"source_url": "https://github.com/docker-library/postgres", "source_type": "github", "release_channel": "stable", "comparison_rule": "major-distro"},
    "grafana/grafana": {"source_url": "https://github.com/grafana/grafana", "source_type": "github", "release_channel": "stable", "comparison_rule": "semver-stable"},
    "traefik": {"source_url": "https://github.com/traefik/traefik", "source_type": "github", "release_channel": "stable", "comparison_rule": "semver-stable"},
}

def _env(): return globals().get("ENV", os.environ)
def _komodo(kind, payload):
    env = _env(); base = env.get("KOMODO_ADDRESS", "http://10.0.0.117:9120").rstrip("/")
    req = urllib.request.Request(base + "/" + kind + "/" + payload[0], data=json.dumps(payload[1]).encode(), method="POST", headers={"Content-Type":"application/json", "X-Api-Key":env.get("KOMODO_API_KEY",""), "X-Api-Secret":env.get("KOMODO_API_SECRET","")})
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
def _mapping(repo):
    if "." in repo.split("/", 1)[0] or ":" in repo.split("/", 1)[0]: return None
    return PRODUCT_MAPPINGS.get(repo if "/" in repo else "library/" + repo)

def _upstream(repo):
    mapping = _mapping(repo)
    if not mapping: return {"complete": False, "tags": [], "reason": "no explicit product mapping"}
    canonical = repo if "/" in repo else "library/" + repo
    url = "https://registry-1.docker.io/v2/%s/tags/list" % urllib.parse.quote(canonical, safe="/")
    tags, next_url, seen = [], url, set()
    headers = {"Accept": "application/json"}
    while next_url:
        if next_url in seen: return {"complete": False, "tags": tags, "reason": "registry pagination loop"}
        seen.add(next_url)
        req = urllib.request.Request(next_url, headers=headers)
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
            data = json.loads(r.read())
            tags.extend(str(x) for x in data.get("tags", []) if x)
            next_url = data.get("next") or data.get("next_url")
            if next_url and not str(next_url).startswith("http"): next_url = urllib.parse.urljoin(url, str(next_url))
    return {"complete": True, "tags": tags, "mapping": mapping, "repository": canonical}

def _version(tag):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag or "")
    return tuple(int(m.group(i)) for i in (1, 2, 3)) if m else None

def _upstream_status(name, installed, checked):
    mapping = _mapping(name)
    base = {"installed": installed, "latest": None, "status": "unknown", "checked_at": checked}
    if not mapping: base["reason"] = "no explicit product mapping"; return base
    base.update({"source_url": mapping["source_url"], "source_type": mapping["source_type"], "release_channel": mapping["release_channel"], "comparison_rule": mapping["comparison_rule"]})
    if installed == "latest" or "@" in installed: base["reason"] = "latest or digest has no confirmed identity"; return base
    try: data = _upstream(name)
    except Exception as exc: base["reason"] = "registry unavailable: " + type(exc).__name__; return base
    if not data.get("complete"): base["reason"] = data.get("reason", "tag list incomplete"); return base
    tags = data.get("tags", [])
    if installed not in tags: base["reason"] = "installed tag not verified upstream"; return base
    versions = [(t, _version(t)) for t in tags]
    valid = [(t, v) for t, v in versions if v is not None]
    if not valid: base["reason"] = "no valid stable semver tags"; return base
    newest, newest_v = max(valid, key=lambda x: x[1]); installed_v = _version(installed)
    if not installed_v: base["reason"] = "installed tag is not comparable semver"; return base
    base["latest"] = newest
    base["status"] = "updated" if newest_v == installed_v else ("newer" if newest_v > installed_v else "updated")
    return base

def collect():
    checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = {"generated_at": checked, "source":"Komodo read API", "servers":[], "identities":[], "images":[], "installed_tags":{}, "installed_digests":{}, "upstream":{}, "status":"verified", "errors":[]}
    try:
        for s in _items(_komodo("read", ("ListServers", {"limit":1000}))):
            sid = _server_id(s)
            if sid not in ALLOWED_SERVER_IDS: continue
            result["servers"].append({"id":sid,"name":s.get("name"),"description":s.get("description")})
            try: containers = _items(_komodo("read", ("ListDockerContainers", {"server":sid,"limit":1000})))
            except Exception as exc: result["errors"].append({"server":sid,"error":type(exc).__name__}); continue
            for c in containers:
                if _forbidden(c): continue
                cid, image = _container_id(c), _image(c); parts = _image_parts(image)
                if not cid or not image or not parts: result["errors"].append({"container":cid,"error":"identity or image unavailable"}); continue
                name, tag = parts; ident = {"server_id":sid,"container_id":cid,"name":c.get("name"),"image":image,"repository":name,"installed_tag":tag}
                result["identities"].append(ident); result["images"].append(image); result["installed_tags"][image] = tag
                u = _upstream_status(name, tag, checked); result["upstream"][image] = u
                if u.get("status") == "unknown": result["status"] = "unknown"
                try:
                    detail = _komodo("read", ("InspectDockerContainer", {"server":sid,"container":cid})); digest = detail.get("digest") or detail.get("image_digest")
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
    directory = os.path.dirname(path) or "."; os.makedirs(directory, exist_ok=True); fd, tmp = tempfile.mkstemp(prefix="versions.", dir=directory, text=True)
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
                if previous and previous.get("status") == "verified":
                    previous = dict(previous); previous["collection_status"] = result.get("status", "unknown"); previous["collection_errors"] = result.get("errors", []); return previous
                save(path, result); return result
            finally:
                if fcntl is not None: fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
