"""Pi-hole-leser for nettbruk-siden (http://10.0.0.124:3020/nettbruk/).

Leser Pi-hole-databasen SKRIVEBESKYTTET (volumet er montert :ro, SQLite åpnes med mode=ro)
og gir DNS-oppslag videre til aggregatoren i pc6-ct120-web (containeren nettbruk).
Endrer ingenting i Pi-hole. Bare standardbibliotek. Svarer bare til adressene i ALLOW.

  GET /health                -> {"max_id": …, "min_ts": …, "max_ts": …}
  GET /config                -> blokkeringslister (gravity.db) og noen innstillinger fra pihole.toml
  GET /rows?after=ID&limit=N -> TSV: id, tid, type, status, domene, klient (bare A/AAAA/HTTPS)
                                hodet X-Next forteller hvor neste kall skal starte
"""
import json
import os
import sqlite3
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = os.environ.get("DB", "/pihole/pihole-FTL.db")
ALLOW = {a.strip() for a in os.environ.get("ALLOW", "10.0.0.124").split(",") if a.strip()}
PORT = int(os.environ.get("PORT", "8095"))
TYPES = "1,2,16"  # A, AAAA, HTTPS – PTR og annen støy tas ikke med


def connect():
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=15)
        c.execute("select 1 from query_storage limit 1")
    except sqlite3.OperationalError:  # skrivebeskyttet mappe uten -shm: les siste sjekkpunkt
        c = sqlite3.connect(f"file:{DB}?immutable=1", uri=True, timeout=15)
    c.text_factory = lambda b: b.decode("utf-8", "replace")  # noen domener i Pi-hole er ikke gyldig UTF-8
    return c


def pihole_config():
    base = os.path.dirname(DB)
    out = {"adlists": [], "settings": {}}
    g = sqlite3.connect(f"file:{os.path.join(base, 'gravity.db')}?mode=ro", uri=True, timeout=15)
    try:
        out["adlists"] = [{"address": a, "enabled": bool(e), "number": n, "status": st}
                          for a, e, n, st in g.execute("select address, enabled, number, status from adlist")]
    finally:
        g.close()
    try:
        import tomllib
        with open(os.path.join(base, "pihole.toml"), "rb") as f:
            t = tomllib.load(f)
        dns = t.get("dns", {})
        out["settings"] = {"dnssec": dns.get("dnssec"), "blockESNI": dns.get("blockESNI"),
                           "iCloudPrivateRelay": dns.get("specialDomains", {}).get("iCloudPrivateRelay"),
                           "mozillaCanary": dns.get("specialDomains", {}).get("mozillaCanary"),
                           "maxDBdays": t.get("database", {}).get("maxDBdays"), "privacylevel": t.get("misc", {}).get("privacylevel")}
    except Exception as e:
        out["settings"] = {"error": f"{type(e).__name__}: {e}"}
    return out


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="text/plain; charset=utf-8", headers=None):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.client_address[0] not in ALLOW:
            return self.send(403, "forbidden\n")
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            c = connect()
            try:
                if u.path == "/health":
                    r = c.execute("select (select max(id) from query_storage), (select timestamp from query_storage order by id limit 1), "
                                  "(select timestamp from query_storage order by id desc limit 1)").fetchone()
                    return self.send(200, json.dumps({"max_id": r[0], "min_ts": r[1], "max_ts": r[2]}), "application/json")
                if u.path == "/config":  # blokkeringslister + noen innstillinger, for anbefalingene på nettbruk-siden
                    return self.send(200, json.dumps(pihole_config()), "application/json")
                if u.path == "/rows":
                    after = int(q.get("after", 0))
                    limit = max(1, min(int(q.get("limit", 20000)), 100000))
                    top = c.execute("select max(id) from query_storage").fetchone()[0] or 0
                    rows = c.execute(f"select id, cast(timestamp as int), type, status, domain, client from queries "
                                     f"where id > ? and id <= ? and type in ({TYPES}) order by id limit ?", (after, top, limit)).fetchall()
                    nxt = rows[-1][0] if len(rows) == limit else top  # ingen flere treff til og med top
                    body = "".join(f"{r[0]}\t{r[1]}\t{r[2]}\t{r[3]}\t{(r[4] or '').replace(chr(9), ' ')}\t{r[5]}\n" for r in rows)
                    return self.send(200, body, headers={"X-Next": str(nxt)})
            finally:
                c.close()
        except Exception as e:
            return self.send(503, f"{type(e).__name__}: {e}\n")
        self.send(404, "not found\n")


if __name__ == "__main__":
    print("pihole-leser på port", PORT, "– tillatt:", ", ".join(sorted(ALLOW)), flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
