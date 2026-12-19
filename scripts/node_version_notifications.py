"""Queue version findings through n8n's existing digest; never notify phones directly."""
import fcntl
import json
import os
import tempfile
import urllib.request
from pathlib import Path

QUEUE_URL = "http://10.0.0.119:5678/webhook/varsel-ko"
STATE_DIR = Path("/var/lib/node-version-check")


def findings(record):
    result = []
    for guest in record["rows"]:
        ct = str(guest["ct"])
        for error in guest.get("errors", []):
            result.append({"ct": ct, "name": "Kontrollfeil", "reason": "Innsamling feilet"})
        for warning in guest.get("warnings", []):
            result.append({"ct": ct, "name": "APT", "reason": warning})
        candidates = guest.get("apt_candidates", [])
        if guest.get("apt_ok") and candidates:
            result.append({"ct": ct, "name": "APT", "reason": f"{len(candidates)} pakkekandidater",
                           "candidates": sorted(candidates)})
        for app in guest.get("apps", []):
            reasons = []
            if app.get("status") == "outdated":
                reasons.append(f"{app['version']} → {app['latest']}")
            if app.get("image_update"):
                reasons.append("endret image for samme tag; alder må bekreftes")
            if app.get("image") and not app.get("registry_checked"):
                reasons.append("registry-kontroll uavklart")
            if reasons:
                result.append({"ct": ct, "name": app["name"], "reason": "; ".join(reasons),
                               "version": app.get("version"), "latest": app.get("latest"),
                               "digest": app.get("digest"), "remote_manifest": app.get("remote_manifest")})
    return sorted(result, key=lambda x: (x["ct"], x["name"], x["reason"]))


def payload(record, current):
    node = record["node"]
    title = f"Versjonsfunn {node}"
    if current:
        lines = [f"{len(current)} funn. Kontroll n8n {record['execution_id']}."]
        # Put app findings before APT counts; the digest shows the beginning of the message.
        for finding in sorted(current, key=lambda x: (x["name"] == "APT", x["ct"], x["name"])):
            lines.append(f"CT{finding['ct']} {finding['name']}: {finding['reason']}")
    else:
        lines = ["Tidligere versjonsfunn er ikke lenger til stede i den siste kontrollen.",
                 f"Kontroll n8n {record['execution_id']}."]
    lines.append("Detaljer: http://10.0.0.124:3020/appversjoner.html#automatic-versions-" + node)
    return {"title": title, "message": "\n".join(lines)[:2000], "kilde": "node-version-check/" + node}


def enqueue(body):
    request = urllib.request.Request(
        QUEUE_URL, data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        rows = json.load(response)
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        raise RuntimeError("Queue did not acknowledge a stored row")
    matches = [r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), int)
               and r.get("title") == body["title"] and r.get("kilde") == body["kilde"]]
    if len(matches) != 1:
        raise RuntimeError("Queue did not acknowledge the expected stored row")
    return matches[0]["id"]


def notify(record, state_dir=STATE_DIR, send=enqueue):
    node = record["node"]
    if node not in ("pc6", "pc7", "pc8", "pc9"):
        raise ValueError("Invalid version-check node")
    state_dir = Path(state_dir)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = state_dir.stat()
    if state_dir.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise RuntimeError("Unsafe notification state directory")
    current = findings(record)
    target = state_dir / (node + "-notifications.json")
    with (state_dir / ".notifications.lock").open("a") as lock:
        os.chmod(lock.name, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = json.loads(target.read_text()) if target.exists() else None
        if previous is not None and previous["findings"] == current:
            return {"status": "unchanged", "findings": len(current)}
        row_id = send(payload(record, current)) if current or previous else None
        state = {"findings": current, "execution_id": str(record["execution_id"]), "queue_row_id": row_id}
        with tempfile.NamedTemporaryFile("w", dir=state_dir, delete=False) as output:
            temporary = Path(output.name)
            try:
                os.chmod(temporary, 0o600)
                json.dump(state, output)
                output.flush()
                os.fsync(output.fileno())
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        temporary.replace(target)
        return {"status": "queued" if row_id is not None else "no_findings",
                "findings": len(current), "queue_row_id": row_id}
