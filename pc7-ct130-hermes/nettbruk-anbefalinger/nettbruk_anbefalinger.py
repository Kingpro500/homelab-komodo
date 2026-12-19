#!/usr/bin/env python3
"""Ukentlig oppdatering av anbefalingene på nettbruk-siden (http://10.0.0.124:3020/nettbruk/).

Kjører uten AI-kall. Ber nettbruk-containeren på CT120 regne ut anbefalingene for personvern og sikkerhet
på nytt (skrivebeskyttet lesing av Pi-hole-data og -oppsett; ingenting i Pi-hole, OPNsense eller nettet endres),
og sender én kort melding via notify_ha.py.
"""
import argparse
import json
import subprocess
import sys

NOTIFY = "/home/hermes/.hermes/scripts/notify_ha.py"
CMD = ["ssh", "pc6", "pct", "exec", "120", "--", "docker", "exec", "nettbruk", "python", "-u", "/app/aggregate.py", "--anbefalinger", "hermes"]


def summary(line):
    r = json.loads(line)
    n = r["privacy"] + r["security"]
    txt = f"{n} anbefalinger ({r['privacy']} personvern, {r['security']} sikkerhet)"
    if r["high"]:
        txt += ". Høy prioritet: " + "; ".join(r["high"])
    return txt + ". Se http://10.0.0.124:3020/nettbruk/"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selvtest", action="store_true")
    a = ap.parse_args()
    if a.selvtest:
        s = summary('{"generated":"x","privacy":2,"security":1,"high":["A"]}')
        assert s.startswith("3 anbefalinger (2 personvern, 1 sikkerhet). Høy prioritet: A"), s
        print("selvtest ok")
        return 0
    r = subprocess.run(CMD, capture_output=True, text=True, timeout=600)
    lines = [l for l in r.stdout.splitlines() if l.startswith("{")]
    if r.returncode != 0 or not lines:
        print("Nettbruk-anbefalinger feilet:", (r.stderr or r.stdout).strip()[-500:])
        return 1
    txt = summary(lines[-1])
    print("Nettbruk-anbefalinger oppdatert:", txt)
    n = subprocess.run([sys.executable, NOTIFY, "Nettbruk: ukens anbefalinger", txt], capture_output=True, text=True)
    if n.returncode != 0:
        print("varsel feilet (ignoreres):", (n.stderr or n.stdout).strip()[-300:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
