#!/usr/bin/env python3
"""Collect a safe, read-only image version inventory from Komodo."""
import concurrent.futures, json, os, re, shlex, ssl, subprocess, tempfile, threading, urllib.error, urllib.parse, urllib.request
try:
    import fcntl
except ImportError:
    fcntl = None
from datetime import datetime, timezone

FORBIDDEN_CT_IDS = {200, 203}
_TIMEOUT = 20
_MAX_PAGES = 20
_LOCK = threading.Lock()
PRODUCT_MAPPINGS = {
    "library/nginx": {"source_url": "https://registry-1.docker.io/v2/library/nginx/tags/list", "vendor_reference": "https://github.com/nginxinc/docker-nginx", "source_type": "docker-registry", "release_channel": "stable", "comparison_rule": "semver-stable", "same_major": True},
    "library/redis": {"source_url": "https://registry-1.docker.io/v2/library/redis/tags/list", "vendor_reference": "https://github.com/redis/docker-library-redis", "source_type": "docker-registry", "release_channel": "stable", "comparison_rule": "semver-stable", "same_major": True},
    "library/postgres": {"source_url": "https://registry-1.docker.io/v2/library/postgres/tags/list", "vendor_reference": "https://github.com/docker-library/postgres", "source_type": "docker-registry", "release_channel": "stable", "comparison_rule": "major-distro", "same_major": False},
    "grafana/grafana": {"source_url": "https://registry-1.docker.io/v2/grafana/grafana/tags/list", "vendor_reference": "https://github.com/grafana/grafana", "source_type": "docker-registry", "release_channel": "stable", "comparison_rule": "semver-stable", "same_major": True},
    "traefik": {"source_url": "https://registry-1.docker.io/v2/library/traefik/tags/list", "vendor_reference": "https://github.com/traefik/traefik", "source_type": "docker-registry", "release_channel": "stable", "comparison_rule": "semver-stable", "same_major": True},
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
    without_digest = ref.split("@", 1)[0]; last = without_digest.rsplit("/", 1)[-1]
    return without_digest.rsplit(":", 1) if ":" in last else (without_digest, "latest")
def _mapping(repo):
    if "." in repo.split("/", 1)[0] or ":" in repo.split("/", 1)[0]: return None
    return PRODUCT_MAPPINGS.get(repo if "/" in repo else "library/" + repo)

def _bearer_challenge(value):
    if not value or not value.lower().startswith("bearer "): return None
    return {k.lower(): v for k, v in re.findall(r'(\w+)="([^"]*)"', value[7:])}
def _token(challenge, repository):
    realm = challenge.get("realm")
    if realm != "https://auth.docker.io/token" or challenge.get("service") != "registry-1.docker.io" or challenge.get("scope") != "repository:" + repository + ":pull": raise RuntimeError("invalid bearer challenge")
    query = urllib.parse.urlencode({"service": challenge["service"], "scope": challenge["scope"]})
    req = urllib.request.Request(realm + ("&" if "?" in realm else "?") + query)
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as response:
        data = json.loads(response.read())
    token = data.get("token") or data.get("access_token")
    if not token: raise RuntimeError("bearer token missing")
    return token

def _upstream(repo):
    mapping = _mapping(repo)
    if not mapping: return {"complete": False, "tags": [], "reason": "no explicit product mapping"}
    canonical = repo if "/" in repo else "library/" + repo
    url = "https://registry-1.docker.io/v2/%s/tags/list" % urllib.parse.quote(canonical, safe="/")
    tags, next_url, seen, auth = [], url, set(), None
    for _ in range(_MAX_PAGES):
        if next_url in seen: return {"complete": False, "tags": tags, "reason": "registry pagination loop"}
        seen.add(next_url); headers = {"Accept": "application/json"}
        if auth: headers["Authorization"] = "Bearer " + auth
        try:
            with urllib.request.urlopen(urllib.request.Request(next_url, headers=headers), timeout=_TIMEOUT) as r:
                data = json.loads(r.read()); link = r.headers.get("Link")
        except urllib.error.HTTPError as exc:
            if exc.code != 401 or auth: return {"complete": False, "tags": tags, "reason": "registry authentication failed"}
            try:
                auth = _token(_bearer_challenge(exc.headers.get("WWW-Authenticate")), canonical)
            except (RuntimeError, urllib.error.URLError, ValueError, json.JSONDecodeError):
                return {"complete": False, "tags": tags, "reason": "invalid registry authentication challenge"}
            seen.discard(next_url); continue
        tags.extend(str(x) for x in data.get("tags", []) if x)
        if not link: return {"complete": True, "tags": tags, "mapping": mapping, "repository": canonical}
        match = re.fullmatch(r"\s*<([^>]+)>\s*;\s*rel=\"next\"\s*", link)
        if not match: return {"complete": False, "tags": tags, "reason": "unhandled registry Link header"}
        next_url = urllib.parse.urljoin(next_url, match.group(1))
        parsed = urllib.parse.urlsplit(next_url)
        if parsed.scheme != "https" or parsed.netloc != "registry-1.docker.io" or parsed.path != "/v2/%s/tags/list" % canonical: return {"complete": False, "tags": tags, "reason": "invalid registry pagination URL"}
    return {"complete": False, "tags": tags, "reason": "registry pagination limit reached"}

def _version(tag):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag or "")
    return tuple(int(m.group(i)) for i in (1, 2, 3)) if m else None

def _upstream_status(name, installed, checked):
    mapping = _mapping(name); base = {"installed": installed, "latest": None, "status": "unknown", "checked_at": checked}
    if not mapping: base["reason"] = "no explicit product mapping"; return base
    base.update({k: mapping[k] for k in ("source_url", "vendor_reference", "source_type", "release_channel", "comparison_rule")})
    if installed == "latest" or "@" in installed: base["reason"] = "latest or digest has no confirmed identity"; return base
    try: data = _upstream(name)
    except Exception as exc: base["reason"] = "registry unavailable: " + type(exc).__name__; return base
    if not data.get("complete"): base["reason"] = data.get("reason", "tag list incomplete"); return base
    installed_v = _version(installed)
    if not installed_v: base["reason"] = "installed tag is not comparable under product rule"; return base
    valid = [(t, _version(t)) for t in data.get("tags", []) if _version(t) is not None]
    if installed not in data.get("tags", []): base["reason"] = "installed tag not verified upstream"; return base
    if mapping["comparison_rule"] != "semver-stable" or not mapping.get("same_major"):
        base["reason"] = "comparison policy is not comparable"; return base
    valid = [(t,v) for t,v in valid if v[0] == installed_v[0]]
    if not valid: base["reason"] = "no comparable stable tags"; return base
    newest, newest_v = max(valid, key=lambda x: x[1]); base["latest"] = newest
    base["status"] = "newer_available" if newest_v > installed_v else "installed_newest"
    return base

def _proxmox(kind, path):
    env = _env(); base = env.get("PROXMOX_URL", "").rstrip("/")
    token = env.get("PROXMOX_TOKEN_ID", "") + "=" + env.get("PROXMOX_TOKEN_SECRET", "")
    if not base or not token: raise RuntimeError("proxmox credentials unavailable")
    req = urllib.request.Request(base + "/api2/json/" + path, headers={"Authorization":"PVEAPIToken=" + token})
    context = None
    if urllib.parse.urlsplit(base).scheme == "https":
        cafile = env.get("PROXMOX_CA_FILE")
        if not cafile or not os.path.isfile(cafile): raise RuntimeError("explicit Proxmox cluster CA unavailable")
        context = ssl.create_default_context(cafile=cafile)
    with urllib.request.urlopen(req, timeout=_TIMEOUT, context=context) as response: return json.loads(response.read()).get("data", [])

def _guest_connect_as(node, vmid):
    """Read Periphery config inside the identified CT through the Proxmox node."""
    command = "if systemctl is-active --quiet periphery 2>/dev/null; then sed -n 's/^connect_as *= *\\\"\\(.*\\\)\\\"/\\1/p' /etc/komodo/periphery.config.toml; else P=$(docker ps --format '{{.Names}}' 2>/dev/null | grep -i '^komodo-periphery' | head -1); [ -n \"$P\" ] && docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' \"$P\" | sed -n 's/^PERIPHERY_CONNECT_AS=//p'; fi"
    try:
        completed = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", str(node), "pct", "exec", str(vmid), "--", "sh", "-lc", command], capture_output=True, text=True, timeout=_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired): return None
    if completed.returncode != 0: return None
    values = [line.strip() for line in completed.stdout.splitlines() if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{2,127}", line.strip())]
    return values[0] if len(values) == 1 else None

def _verified_targets():
    """Return running CT identities while preserving per-node coverage."""
    targets = []
    for node in _proxmox("get", "nodes"):
        node_name = str(node.get("node", ""))
        if node.get("online") in (0, "0", False) or node.get("status") == "offline":
            continue
        try:
            guests = _proxmox("get", "nodes/%s/lxc" % urllib.parse.quote(node_name, safe=""))
        except Exception:
            continue
        if not isinstance(guests, list):
            continue
        for guest in guests:
            try: vmid = int(guest.get("vmid"))
            except (TypeError, ValueError): continue
            hostname = guest.get("name") or ""
            if vmid in FORBIDDEN_CT_IDS or "emby" in hostname.lower() or guest.get("status") != "running": continue
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", hostname): continue
            connect_as = _guest_connect_as(node_name, vmid)
            if connect_as: targets.append({"vmid": vmid, "hostname": hostname, "node": node_name, "connect_as": connect_as})
    return targets

def _server_matches(server, target):
    return bool(_server_id(server)) and server.get("name") == target.get("connect_as")

def collect():
    checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = {"generated_at": checked, "checked_at": checked, "source":"Proxmox hostname and Komodo read API", "servers":[], "targets":[], "images":[], "installed_tags":{}, "installed_digests":{}, "upstream":{}, "status":"verified", "collection_status":"verified", "unknown_targets":[], "nodes":[], "coverage":{"nodes_total":0,"nodes_checked":0,"nodes_unknown":0,"cts_total":0,"cts_verified":0,"cts_unknown":0,"images_verified":0}, "errors":[], "last_valid":None}
    try:
        nodes = _proxmox("get", "nodes")
        result["coverage"]["nodes_total"] = len(nodes) if isinstance(nodes, list) else 0
        for n in nodes if isinstance(nodes, list) else []:
            online = n.get("online") not in (0, "0", False) and n.get("status") != "offline"
            item = {"node": n.get("node"), "status": "online" if online else "offline", "source":"proxmox", "checked_at":checked}
            if not online: item["reason"] = "node offline; lxc listing skipped"
            result["nodes"].append(item)
        targets = _verified_targets()
        result["coverage"]["nodes_checked"] = sum(1 for n in result["nodes"] if n["status"] == "online")
        result["coverage"]["nodes_unknown"] = sum(1 for n in result["nodes"] if n["status"] != "online")
        result["coverage"]["cts_total"] = len(targets)
        listed = _items(_komodo("read", ("ListServers", {"limit":1000})))
        for target in targets:
            matches = [s for s in listed if _server_matches(s, target)]
            base = {"vmid":target["vmid"],"hostname":target["hostname"],"node":target["node"],"connect_as":target["connect_as"],"checked_at":checked}
            if len(matches) != 1:
                result["unknown_targets"].append(dict(base, reason="no unique verified Komodo server name")); result["coverage"]["cts_unknown"] += 1; continue
            s = matches[0]; sid = _server_id(s)
            server = {"id":sid,"name":s.get("name"),"description":s.get("description"),"vmid":target["vmid"],"hostname":target["hostname"],"node":target["node"]}
            result["servers"].append(server); base["server_id"] = sid; result["targets"].append(base)
            try: containers = _items(_komodo("read", ("ListDockerContainers", {"server":sid,"limit":1000})))
            except Exception as exc: result["errors"].append({"server":sid,"error":type(exc).__name__}); result["coverage"]["cts_unknown"] += 1; continue
            result["coverage"]["cts_verified"] += 1
            for c in containers:
                if _forbidden(c): continue
                cid, image = _container_id(c), _image(c); parts = _image_parts(image)
                if not cid or not image or not parts: result["errors"].append({"container":cid,"error":"identity or image unavailable"}); continue
                name, tag = parts; ident = {"server_id":sid,"container_id":cid,"name":c.get("name"),"image":image,"repository":name,"installed_tag":tag,"source":"Komodo ListDockerContainers","checked_at":checked}
                result["targets"].append(ident); result["images"].append(image); result["installed_tags"][image] = tag
                u = _upstream_status(name, tag, checked); result["upstream"][image] = u
                if u.get("status") == "unknown": result["status"] = "partial"
                try:
                    detail = _komodo("read", ("InspectDockerContainer", {"server":sid,"container":cid})); digest = detail.get("digest") or detail.get("image_digest")
                    if digest: result["installed_digests"][image] = digest; ident["installed_digest"] = digest
                except Exception as exc: result["errors"].append({"container":cid,"error":type(exc).__name__})
        result["coverage"]["images_verified"] = len(result["installed_tags"])
        if result["errors"] or result["unknown_targets"] or result["coverage"]["nodes_unknown"]: result["status"] = "partial"
        result["collection_status"] = result["status"]
    except Exception as exc:
        result["status"] = result["collection_status"] = "unknown"; result["errors"].append({"error":type(exc).__name__})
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
                    preserved = dict(previous); preserved["collection_status"] = result.get("status", "unknown"); preserved["collection_errors"] = result.get("errors", []); return preserved
                save(path, result); return result
            finally:
                if fcntl is not None: fcntl.flock(lock.fileno(), fcntl.LOCK_UN)