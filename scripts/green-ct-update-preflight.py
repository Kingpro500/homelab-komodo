#!/usr/bin/env python3
"""Fail-closed gate for low-risk application updates.

No repair is attempted here. A failed measurement blocks before any mark, pull,
backup mutation, or deployment.
"""
import json, subprocess, sys, urllib.request

API = "http://10.0.0.119:5678/webhook/ct-ops"
NODES = {"pc6": "10.0.0.120", "pc7": "10.0.0.107", "pc8": "10.0.0.102", "pc9": "10.0.0.103"}

def call(action, vmid):
    body = json.dumps({"action": action, "vmid": int(vmid)}).encode()
    req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=200) as response:
        return json.load(response)

def placement(vmid):
    rows = json.loads(subprocess.check_output(
        ["pvesh", "get", "/cluster/resources", "--type", "vm", "--output-format", "json"],
        text=True, timeout=30))
    return next((x for x in rows if x.get("type") == "lxc" and int(x.get("vmid", -1)) == int(vmid)), None)

def fail(vmid, deviations, identity=None):
    result = {"ok": False, "status": "PREFLIGHT_BLOCKED", "vmid": int(vmid),
              "deviations": deviations}
    if identity:
        result["identity"] = identity
    return result

def run(vmid):
    deviations = []
    try:
        p = placement(vmid)
    except Exception as exc:
        return fail(vmid, ["placement transport failed: " + type(exc).__name__])
    if not p:
        return fail(vmid, ["exact running VMID not found"])
    if p.get("status") != "running":
        deviations.append("Proxmox status is not running")
    node = p.get("node")
    identity = {"vmid": int(vmid), "node": node, "name": p.get("name"), "status": p.get("status")}
    try:
        vr = call("verify", vmid)
        mr = call("map-check", vmid)
    except Exception as exc:
        return fail(vmid, ["ct-ops transport failed: " + type(exc).__name__], identity)
    v = vr.get("resultat", vr.get("result", {}))
    m = mr.get("resultat", mr.get("result", {}))
    if vr.get("ok") is not True or v.get("ok") is not True:
        deviations.append("verify outer or inner ok is not true")
    if v.get("deviations") != []:
        deviations.append("verify deviations is not empty")
    inv = v.get("inventory", {})
    per = inv.get("periphery", {})
    server = inv.get("server", {})
    for key, expected in [("vmid", int(vmid)), ("node", node), ("name", p.get("name"))]:
        if inv.get(key) != expected:
            deviations.append("verify identity mismatch: " + key)
    if per.get("connect_as") != p.get("name") or server.get("name") != p.get("name"):
        deviations.append("name and connect_as are not synchronized")
    if per.get("kind") != "systemd":
        deviations.append("Periphery is not systemd")
    if per.get("docker_source") != "docker-ce":
        deviations.append("Docker source is not docker-ce")
    if not per.get("docker") == "ja" or not str(per.get("compose", "")).isdigit() or int(per.get("compose", 0)) < 2:
        deviations.append("Docker Compose is not working v2 or newer")
    if server.get("state") != "Ok":
        deviations.append("Komodo server state is not Ok")
    if mr.get("ok") is not True or m.get("ok") is not True:
        deviations.append("map-check outer or inner ok is not true")
    if m.get("source_equals_live") is not True:
        deviations.append("map source does not equal live")
    if m.get("wrong") != 0:
        deviations.append("map-check wrong is not zero")
    rows = m.get("rows", [])
    if len(rows) != 1 or rows[0].get("vmid") != int(vmid) or rows[0].get("ok") is not True:
        deviations.append("map-check row identity or ok mismatch")
    elif rows[0].get("expected", {}).get("color") != "grønn" or rows[0].get("current", {}).get("color") != "grønn":
        deviations.append("map expected/current color is not grønn")
    if deviations:
        return fail(vmid, sorted(set(deviations)), identity)
    return {"ok": True, "status": "PREFLIGHT_OK", "vmid": int(vmid), "identity": identity,
            "verify": {"ok": True, "deviations": []}, "map_check": {"source_equals_live": True, "wrong": 0, "color": "grønn"}}

def main():
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print(json.dumps({"ok": False, "status": "PREFLIGHT_BLOCKED", "deviations": ["invalid VMID"]}))
        return 2
    result = run(int(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1

if __name__ == "__main__":
    raise SystemExit(main())
