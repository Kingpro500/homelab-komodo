"""Nettbruk: Rogers egen internettbruk sett med en sporers øyne (http://10.0.0.124:3020/nettbruk/).

Henter DNS-oppslag fra Pi-hole-leserne (pihole/leser.py i Pi-hole-stackene, skrivebeskyttet),
slår sammen kildene i tidsrekkefølge, og lagrer bare aggregater i /data/nettbruk.db:
  daily  (dag, enhet, nettsted)  -> oppslag, blokkert, sporing, aktive minutter
  hourly (time, enhet)           -> oppslag, blokkert, sporing, aktive minutter
  trk    (dag, enhet, sporer)    -> oppslag, blokkert
Hvert INTERVAL sekund skrives /data/data.json, som siden (index.html) og Claude leser.
Servere (CT-er, Proxmox) tas ikke med. Ingenting sendes ut av huset. Bare standardbibliotek.
"""
import bisect
import json
import os
import sys
import re
import urllib.parse
import sqlite3
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone

APP = os.environ.get("APP_DIR", "/app")
DATA = os.environ.get("DATA_DIR", "/data")
# navn=adresse[@start-id]: CT103-databasen startet som kopi av CT101 (like rader til og med id 1618047, 19.10.2026),
# så CT103 leses først fra der den ble egen – ellers telles den gamle historikken to ganger.
SOURCES = []
for _s in os.environ.get("SOURCES", "ct101=http://10.0.0.115:8095,ct103=http://10.0.0.118:8095@1618047").split(","):
    if "=" in _s:
        _n, _u = _s.split("=", 1)
        _u, _, _start = _u.partition("@")
        SOURCES.append((_n, _u, int(_start or 0)))
DB_VERSION = "4"  # øk når aggregatene må bygges på nytt fra Pi-hole (gammel nettbruk.db tømmes da selv)
INTERVAL = int(os.environ.get("INTERVAL", "300"))
CHUNK = int(os.environ.get("CHUNK", "50000"))
KEEP_DAYS = int(os.environ.get("KEEP_DAYS", "400"))
BLOCKED = {1, 4, 5, 6, 7, 8, 9, 10, 11, 15, 16, 18}  # Pi-hole FTL-status som betyr blokkert
LOCAL_SUFFIX = (".lan.local", ".local", ".arpa", ".internal", ".lan", ".localdomain", ".home", ".localhost", ".invalid", ".test", ".example")  # .invalid = nettleserens testoppslag
SLD = {"co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "co.nz", "co.jp", "ne.jp", "com.br", "com.ar", "com.mx", "co.kr", "com.tr", "co.in",
       "co.za", "com.cn", "com.hk", "com.tw", "com.sg", "co.il", "com.pk", "com.py", "com.pl", "eu.org", "github.io", "appspot.com", "blogspot.com"}
DB = os.path.join(DATA, "nettbruk.db")
REC_FILE = os.path.join(DATA, "anbefalinger.json")  # skrives bare av «--anbefalinger» (ukentlig Hermes-jobb) og ved første oppstart
# Domener som avslører at en enhet prøver å gå utenom Pi-hole (kryptert DNS / iCloud Privat relé). Telles per enhet for anbefalingene.
SPECIAL = {"dns.google", "dns.google.com", "cloudflare-dns.com", "mozilla.cloudflare-dns.com", "chrome.cloudflare-dns.com", "one.one.one.one",
           "dns.quad9.net", "dns9.quad9.net", "dns11.quad9.net", "doh.opendns.com", "dns.nextdns.io", "dns.adguard.com", "dns.adguard-dns.com",
           "doh.dns.apple.com", "doh.cleanbrowsing.org", "dns.mullvad.net", "use-application-dns.net", "mask.icloud.com", "mask-h2.icloud.com"}
CN_CLOUD = ("aliyun.com", "alibaba.com", "alibabadns.com", "alicdn.com", "mmstat.com", "dreame.tech", "xiaomi.com", "xiaomi.net", "mi.com", "miot-spec.org",
            "tuya.com", "tuyaeu.com", "tuyaus.com", "izatcloud.net", "baidu.com", "qq.com", "huawei.com", "hicloud.com", "bytedance.com")
# OPNsense sine DHCP-tildelinger (Kea) i VictoriaLogs: gir hvilken MAC som hadde en IP når, så oppslag knyttes til riktig enhet selv om DHCP flytter adresser.
DHCP_LOGS = os.environ.get("DHCP_LOGS", "http://10.0.0.211:9428")
_LEASE = re.compile(r"\[hwtype=1 ([0-9a-f:]{17})\].*?lease (\d+\.\d+\.\d+\.\d+) has been (?:allocated|reused)")


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def load(name):
    with open(os.path.join(APP, name), encoding="utf-8") as f:
        return json.load(f)


# ---------- klassifisering ----------
class Classifier:
    def __init__(self):
        t = load("tjenester.json")
        self.map = {}
        for name, cat, doms in t["services"]:
            for d in doms:
                self.map[d] = ("svc", name, cat)
        for d in t["infra"]:
            self.map[d] = ("infra", "Infrastruktur/CDN", "Infrastruktur/CDN")
        for company, doms in t["trackers"].items():  # sporing vinner ved likt domene
            for d in doms:
                self.map[d] = ("trk", company, "Sporing/reklame")
        self.cache = {}

    def match(self, dom):
        r = self.cache.get(dom)
        if r is None:
            parts = dom.split(".")
            r = ("", "", "")
            for i in range(len(parts)):
                hit = self.map.get(".".join(parts[i:]))
                if hit:
                    r = hit + (".".join(parts[i:]),)
                    break
            if len(self.cache) > 300000:
                self.cache.clear()
            self.cache[dom] = r
        return r


def site_of(dom):
    p = dom.split(".")
    if len(p) >= 3 and ".".join(p[-2:]) in SLD:
        return ".".join(p[-3:])
    return ".".join(p[-2:])


def is_local(dom):
    return "." not in dom or dom.endswith(LOCAL_SUFFIX) or dom == "localhost"


class Devices:
    def __init__(self):
        self.reload()

    def reload(self):
        self.d = load("enheter.json")["devices"]
        self.t = time.time()

    def info(self, ip):
        if time.time() - self.t > 600:
            self.reload()
        i = self.d.get(ip)
        if i:
            return i
        if ":" in ip:  # MAC uten oppføring
            if ip.startswith("bc:24:11"):
                return {"name": ip, "kind": "server", "owner": "felles"}
            priv = int(ip[:2], 16) & 2
            return {"name": f"Ukjent enhet ({'privat MAC ' if priv else ''}{ip})", "kind": "personlig", "owner": "ukjent"}
        try:
            last = int(ip.rsplit(".", 1)[1])
        except (ValueError, IndexError):
            last = 999
        if not ip.startswith("10.0.0.") or last >= 100:
            return {"name": ip, "kind": "server", "owner": "felles"}
        return {"name": f"Ukjent enhet {ip}", "kind": "personlig", "owner": "ukjent"}


class Leases:
    """IP -> [(tid, MAC)] fra DHCP-loggen; who(ip, ts) gir MAC-en som hadde IP-en da (eller IP-en selv)."""

    def __init__(self, c):
        self.c = c
        self.load()

    def load(self):
        self.m = defaultdict(list)
        for ip, ts, mac in self.c.execute("select ip, ts, mac from dhcp order by ip, ts"):
            self.m[ip].append((ts, mac))
        self.cache = {}

    def sync(self):
        last = self.c.execute("select max(ts) from dhcp").fetchone()[0]
        since = datetime.fromtimestamp((last or 0) - 300, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if last else None
        q = "app_name:kea-dhcp4 (DHCP4_LEASE_ALLOC or DHCP4_LEASE_REUSE)" + (f" _time:>{since}" if since else "") + " | fields _time, _msg"
        body = urllib.parse.urlencode({"query": q}).encode()
        n = 0
        try:
            with urllib.request.urlopen(urllib.request.Request(DHCP_LOGS + "/select/logsql/query", data=body), timeout=120) as r:
                rows = []
                for ln in r:
                    try:
                        e = json.loads(ln)
                    except ValueError:
                        continue
                    m = _LEASE.search(e.get("_msg", ""))
                    if not m:
                        continue
                    ts = int(datetime.fromisoformat(e["_time"].replace("Z", "+00:00")).timestamp())
                    rows.append((m.group(2), ts, m.group(1)))
            self.c.executemany("insert or ignore into dhcp values(?,?,?)", rows)
            self.c.commit()
            n = len(rows)
        except Exception as ex:
            log(f"DHCP-logg utilgjengelig ({type(ex).__name__}: {ex}) – bruker lagrede tildelinger")
        self.load()
        return n

    def who(self, ip, ts):
        L = self.m.get(ip)
        if not L:
            return ip
        k = (ip, ts // 600)
        r = self.cache.get(k)
        if r is None:
            i = bisect.bisect_right(L, (ts, "~")) - 1
            r = L[max(i, 0)][1]  # før første kjente tildeling: anta første MAC
            if len(self.cache) > 500000:
                self.cache.clear()
            self.cache[k] = r
        return r


# ---------- lagring ----------
def db():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("create table if not exists meta(k text primary key, v text)")
    ver = c.execute("select v from meta where k='version'").fetchone()
    if not ver or ver[0] != DB_VERSION:
        for t in ("cursor", "daily", "hourly", "trk", "firstseen", "special", "srvcat"):  # dhcp beholdes (VictoriaLogs har bare 30 dager)
            c.execute(f"drop table if exists {t}")
        c.execute("insert or replace into meta values('version', ?)", (DB_VERSION,))
        c.commit()
        log("nettbruk.db bygges på nytt (versjon", DB_VERSION + ")")
    c.executescript("""
    pragma journal_mode=wal;
    create table if not exists cursor(src text primary key, last_id integer);
    create table if not exists daily(day text, ip text, site text, q integer, blk integer, trk integer, mins integer, primary key(day, ip, site)) without rowid;
    create table if not exists hourly(hour integer, ip text, q integer, blk integer, trk integer, mins integer, imins integer, primary key(hour, ip)) without rowid;
    create table if not exists trk(day text, ip text, tdom text, company text, q integer, blk integer, primary key(day, ip, tdom)) without rowid;
    create table if not exists firstseen(site text primary key, ts integer, ip text) without rowid;
    create table if not exists dhcp(ip text, ts integer, mac text, primary key(ip, ts, mac)) without rowid;
    create table if not exists special(day text, ip text, dom text, q integer, blk integer, primary key(day, ip, dom)) without rowid;
    create table if not exists srvcat(day text, ip text, cat text, q integer, primary key(day, ip, cat)) without rowid;
    """)
    return c


class Agg:
    """Samler opp i minnet og skriver til SQLite i klumper."""

    def __init__(self, cls, devs, leases=None):
        self.cls, self.devs, self.leases = cls, devs, leases
        self.reset()
        self.seen_min = {}      # (ip, site) -> siste minutt telt
        self.seen_hmin = {}     # ip -> siste minutt telt (enhetens aktive minutter)
        self.burst = {}         # ip -> [minutt, {nettsteder}, telt] for «interaktive minutter» (>= 3 ulike nettsteder samme minutt)
        self.first = {}

    def reset(self):
        self.daily = defaultdict(lambda: [0, 0, 0, 0])
        self.hourly = defaultdict(lambda: [0, 0, 0, 0, 0])
        self.trk = {}
        self.special = defaultdict(lambda: [0, 0])
        self.srvcat = defaultdict(int)

    def add(self, ts, status, dom, ip):
        dom = dom.lower().rstrip(".")
        if not dom or is_local(dom):
            return
        key = self.leases.who(ip, ts) if self.leases else ip
        info = self.devs.info(key)
        if info["kind"] == "server" or (key == ip and self.devs.info(ip)["kind"] == "server"):
            k, _n, cat, *_ = self.cls.match(dom)
            if cat == "Fildeling":  # servere tas ellers ikke med; fildeling fra en server er et sikkerhetsfunn
                self.srvcat[(time.strftime("%Y-%m-%d", time.localtime(ts)), ip, cat)] += 1
            return
        dev = "andre" if info["owner"] == "andre" else key
        lt = time.localtime(ts)
        day = time.strftime("%Y-%m-%d", lt)
        hour = ts // 3600
        minute = ts // 60
        blk = 1 if status in BLOCKED else 0
        kind, name, cat, *mdom = self.cls.match(dom)
        is_trk = 1 if (kind == "trk" or blk) else 0
        h = self.hourly[(hour, dev)]
        h[0] += 1
        h[1] += blk
        h[2] += is_trk
        if not is_trk and kind != "infra":
            if self.seen_hmin.get(dev) != minute:
                self.seen_hmin[dev] = minute
                h[3] += 1
            b = self.burst.get(dev)
            if not b or b[0] != minute:
                b = self.burst[dev] = [minute, set(), False]
            if not b[2]:
                b[1].add(site_of(dom))
                if len(b[1]) >= 3:
                    b[2] = True
                    h[4] += 1
        if dev == "andre":  # bare totaler for andre i husstanden
            return
        if dom in SPECIAL:
            sp = self.special[(day, dev, dom)]
            sp[0] += 1
            sp[1] += blk
        site = site_of(dom)
        dd = self.daily[(day, dev, site)]
        dd[0] += 1
        dd[1] += blk
        dd[2] += is_trk
        if self.seen_min.get((dev, site)) != minute:
            self.seen_min[(dev, site)] = minute
            dd[3] += 1
        if is_trk:
            if kind == "trk":
                tdom, company = mdom[0], name
            else:  # blokkert av Pi-hole uten å stå i listen: vis de tre siste leddene (uten tall), selskap etter tjenesten
                p = dom.split(".")[-3:] if len(dom.split(".")) > 2 else dom.split(".")
                p[0] = re.sub(r"\d+", "", p[0]) or p[0]
                tdom = ".".join(p)
                company = name if kind == "svc" else site
            t = self.trk.setdefault((day, dev, tdom), [company, 0, 0])
            t[1] += 1
            t[2] += blk
        if site not in self.first:
            self.first[site] = (ts, dev)

    def flush(self, c):
        c.executemany("""insert into daily values(?,?,?,?,?,?,?) on conflict(day,ip,site) do update set
            q=q+excluded.q, blk=blk+excluded.blk, trk=trk+excluded.trk, mins=mins+excluded.mins""",
                      [(k[0], k[1], k[2], *v) for k, v in self.daily.items()])
        c.executemany("""insert into hourly values(?,?,?,?,?,?,?) on conflict(hour,ip) do update set
            q=q+excluded.q, blk=blk+excluded.blk, trk=trk+excluded.trk, mins=mins+excluded.mins, imins=imins+excluded.imins""",
                      [(k[0], k[1], *v) for k, v in self.hourly.items()])
        c.executemany("""insert into trk values(?,?,?,?,?,?) on conflict(day,ip,tdom) do update set
            q=q+excluded.q, blk=blk+excluded.blk""", [(k[0], k[1], k[2], *v) for k, v in self.trk.items()])
        c.executemany("""insert into special values(?,?,?,?,?) on conflict(day,ip,dom) do update set q=q+excluded.q, blk=blk+excluded.blk""",
                      [(k[0], k[1], k[2], *v) for k, v in self.special.items()])
        c.executemany("""insert into srvcat values(?,?,?,?) on conflict(day,ip,cat) do update set q=q+excluded.q""",
                      [(k[0], k[1], k[2], v) for k, v in self.srvcat.items()])
        c.executemany("insert or ignore into firstseen values(?,?,?)", [(s, v[0], v[1]) for s, v in self.first.items()])
        self.first = {}
        self.reset()
        if len(self.seen_min) > 200000:
            self.seen_min.clear()


# ---------- henting ----------
def fetch(base, after):
    req = urllib.request.Request(f"{base}/rows?after={after}&limit={CHUNK}")
    with urllib.request.urlopen(req, timeout=120) as r:
        nxt = int(r.headers.get("X-Next", after))
        rows = []
        for ln in r.read().decode("utf-8", "replace").splitlines():
            p = ln.split("\t")
            if len(p) == 6:
                rows.append((int(p[0]), int(p[1]), int(p[3]), p[4], p[5]))
    return rows, nxt


def ingest(c, agg):
    """Fletter kildene i tidsrekkefølge, så aktive minutter ikke telles dobbelt når en enhet bruker begge Pi-hole-ene."""
    cur = dict(c.execute("select src, last_id from cursor").fetchall())
    st = {n: {"base": b, "next": max(cur.get(n, 0), start), "last": max(cur.get(n, 0), start), "buf": [], "done": False, "ok": True} for n, b, start in SOURCES}
    total, t0, logged = 0, time.time(), 0
    while True:
        for name, s in st.items():
            if s["buf"] or s["done"]:
                continue
            try:
                rows, nxt = fetch(s["base"], s["next"])
            except Exception as e:
                log(f"{name}: henting feilet ({type(e).__name__}: {e}) – prøver igjen neste runde")
                s["done"], s["ok"] = True, False
                continue
            s["next"] = nxt
            if rows:
                s["buf"] = rows
            else:  # ingenting mer nå; hopp over id-er som bare var PTR o.l.
                s["done"] = True
                s["last"] = max(s["last"], nxt)
        live = [s for s in st.values() if s["buf"]]
        if not live:
            break
        # vannmerke: eldste «siste tidspunkt» blant kilder som kan ha mer å hente
        lim = [s["buf"][-1][1] for s in live if not s["done"]]
        wm = min(lim) if lim else float("inf")
        batch = []
        for s in live:
            k = 0
            while k < len(s["buf"]) and s["buf"][k][1] <= wm:
                k += 1
            if k:
                batch.extend(s["buf"][:k])
                s["last"] = s["buf"][k - 1][0]
                s["buf"] = s["buf"][k:]
        batch.sort(key=lambda r: r[1])
        for _id, ts, status, dom, ip in batch:
            agg.add(ts, status, dom, ip)
        total += len(batch)
        agg.flush(c)
        for name, s in st.items():
            if s["ok"]:
                c.execute("insert into cursor values(?,?) on conflict(src) do update set last_id=excluded.last_id", (name, s["last"]))
        c.commit()
        if total - logged >= CHUNK * 10:
            logged = total
            log(f"… {total} oppslag lest ({int(time.time() - t0)} s)")
    return total, {n: s["ok"] for n, s in st.items()}


def fetch_config():
    """Pi-hole-oppsett fra leserne (/config): blokkeringslister og noen innstillinger. Brukes bare til anbefalingene."""
    out = {}
    for name, base, _start in SOURCES:
        try:
            with urllib.request.urlopen(base + "/config", timeout=30) as r:
                out[name] = json.loads(r.read())
        except Exception as e:
            out[name] = {"error": f"{type(e).__name__}: {e}"}
    return out


def recommendations(c, d30, names, dinfo, svc, trackers, devices, src_ok, cfg):
    """Anbefalinger for personvern og sikkerhet, regnet ut av dataene. Hver: prioritet, tittel, funn (tall), tiltak, hvem/hvor."""
    priv, sec = [], []
    fmt = lambda n: f"{n:,}".replace(",", " ")
    add = lambda L, pri, title, finding, action, where: L.append({"priority": pri, "title": title, "finding": finding, "action": action, "where": where})

    # --- personvern ---
    free = [t for t in trackers if t["blocked_share"] < 0.2 and t["queries"] >= 300]
    if free:
        tot = sum(t["queries"] for t in free)
        add(priv, "høy" if tot > 10000 else "middels", "Sporere som slipper gjennom Pi-hole",
            f"{len(free)} sporings-/analysedomener ble ikke blokkert siste 30 d ({fmt(tot)} oppslag), størst: " +
            ", ".join(f"{t['tracker']} ({fmt(t['queries'])})" for t in free[:6]) + ".",
            "Legg dem i Pi-hole sin sperreliste (Domains → deny), eller bruk en strengere liste som fanger dem. Test etterpå at tjenesten (f.eks. ChatGPT) fortsatt virker.",
            "Pi-hole CT101 og CT103")
    pers = [e for e in devices if e["kind"] == "personlig" and e["id"] != "andre" and e["queries"] > 5000]
    if pers:
        w = max(pers, key=lambda e: e["tracker_share"])
        apps = [s["service"] for s in w.get("top_services", []) if s["category"] == "Sosiale medier"]
        comp = sorted({t["company"] for t in w.get("top_trackers", [])})[:5]
        add(priv, "høy" if w["tracker_share"] > 0.1 else "middels", f"Mest sporet enhet: {w['name']}",
            f"{round(100 * w['tracker_share'])} % av oppslagene går til sporing ({w.get('unique_trackers', 0)} ulike sporere: {', '.join(comp)})" +
            (f"; sosiale apper på enheten: {', '.join(apps)}." if apps else "."),
            "Slå av at apper kan be om sporing (iPhone: Innstillinger → Personvern og sikkerhet → Sporing), slå av personlig tilpasset reklame, og vurder å slette eller begrense appene som står for mest sporing.",
            "på enheten")
    sp = dict(c.execute("select dom, sum(q - blk) from special where day>=? and dom in ('mask.icloud.com','mask-h2.icloud.com') group by dom", (d30,)).fetchall())
    if sum(sp.values()):
        devs = [names(ip) for (ip,) in c.execute("select ip from special where day>=? and dom like 'mask%icloud.com' group by ip having sum(q - blk) > 0", (d30,))]
        setting = [n for n, v in cfg.items() if (v.get("settings") or {}).get("iCloudPrivateRelay") is True]
        add(priv, "middels", "iCloud Privat relé er i bruk (Pi-hole ser ikke Safari-trafikken)",
            f"{fmt(sum(sp.values()))} vellykkede oppslag mot mask.icloud.com siste 30 d fra {len(devs)} enheter"
            + (f". Pi-hole har iCloudPrivateRelay = true ({', '.join(setting)}), men oppslagene besvares likevel – blokkeringen virker ikke, årsak ikke avklart." if setting else "."),
            "Velg bevisst: behold Privat relé (skjuler surfingen for nettleverandøren, men Pi-hole kan ikke filtrere Safari), eller få blokkeringen til å virke så Pi-hole filtrerer alt. Feilsøk Pi-hole-innstillingen før noe endres.",
            "Pi-hole / Apple-enhetene")
    iot = [e for e in devices if e["kind"] == "smarthjem" and e["queries"] > 20000]
    if iot:
        add(priv, "lav", "Smarthjem-enheter som ringer hjem hele døgnet",
            "Mest: " + ", ".join(f"{e['name']} ({fmt(e['queries'])})" for e in iot[:5]) + " oppslag siste 30 d.",
            "Slå av deling av bruks- og diagnostikkdata i appene (Google Home, Dreame, Hue), og blokker telemetridomenene de bruker i Pi-hole når de ikke trengs for funksjonen.",
            "appene / Pi-hole")
    mac = next((e for e in devices if e["name"] == "Rogers Mac mini"), None)
    if mac and mac.get("unique_trackers", 0) > 100:
        add(priv, "middels", "Nettleserblokkering på Mac minien",
            f"Mac minien kontakter {mac['unique_trackers']} ulike sporingsdomener og er aktiv hele døgnet ({round(mac['active_min_per_day'] / 60)} t/døgn).",
            "Bruk en innholdsblokker i nettleseren (f.eks. uBlock Origin) – den fanger sporing inne på sidene som DNS-blokkering ikke ser – og se over hvilke apper/agenter som går i bakgrunnen.",
            "Mac minien")
    lists = [(n, a) for n, v in cfg.items() for a in (v.get("adlists") or [])]
    bad = sorted({a["address"] for n, a in lists if a["enabled"] and (a["status"] not in (1, 2) or not a["number"])})
    if bad:
        add(priv, "høy", "Blokkeringsliste som ikke virker",
            "Aktiv liste med feil/0 domener: " + ", ".join(bad) + ".",
            "Rett adressen eller fjern listen, og kjør «pihole -g» (oppdater gravity) etterpå.", "Pi-hole CT101 og CT103")

    # --- sikkerhet ---
    for n, ok in src_ok.items():
        if not ok:
            add(sec, "høy", f"DNS-kilde {n} svarer ikke", "Leseren eller Pi-hole er nede.", "Sjekk Pi-hole og leser-stacken i Komodo.", n)
    off = sorted({a["address"] for n, a in lists if not a["enabled"] and "tif" in a["address"]})
    if off:
        add(sec, "høy", "Trusselliste mot skadevare og phishing er slått av",
            "Lagt inn men av: " + ", ".join(off) + " (hagezi Threat Intelligence Feeds: skadevare, phishing, C2, kryptomining).",
            "Slå den på i Pi-hole (Lists) på begge Pi-hole-ene og oppdater gravity. Den gir få falske treff.", "Pi-hole CT101 og CT103")
    dnssec = [n for n, v in cfg.items() if (v.get("settings") or {}).get("dnssec") is False]
    if dnssec:
        add(sec, "middels", "DNSSEC er av i Pi-hole",
            f"dnssec = false på {', '.join(dnssec)}; oppslagene går videre til OPNsense (Unbound).",
            "Sjekk at Unbound i OPNsense validerer DNSSEC. Gjør den ikke det, slå på DNSSEC i Pi-hole (eller Unbound) så forfalskede DNS-svar avvises.",
            "OPNsense (Roger) / Pi-hole")
    cn = {}
    for site, ip, q in c.execute("select site, ip, sum(q) from daily where day>=? group by site, ip", (d30,)):
        if dinfo(ip)["kind"] == "smarthjem" and (site in CN_CLOUD or any(site.endswith("." + x) for x in CN_CLOUD)):
            cn[ip] = cn.get(ip, 0) + q
    if cn:
        top = sorted(cn.items(), key=lambda x: -x[1])
        add(sec, "høy", "Smarthjem i samme nett som PC-er og telefoner",
            f"{len(top)} enheter kontakter skytjenester i Kina (Dreame, Xiaomi, Alibaba/Aliyun m.fl.) – mest " +
            ", ".join(f"{names(ip)} ({fmt(q)})" for ip, q in top[:4]) + " oppslag siste 30 d. Alle står på samme LAN (10.0.0.0/24).",
            "Flytt smarthjem/IoT til et eget VLAN/gjestenett som bare får nå internett (ikke LAN, Proxmox eller NAS), og gi enheter som ikke trenger sky (f.eks. luftrenseren) ingen internettilgang.",
            "OPNsense + UniFi (Rogers beslutning)")
    doh = c.execute("select ip, dom, sum(q - blk) from special where day>=? and dom not like 'mask%' and dom!='use-application-dns.net' group by ip, dom having sum(q - blk) > 0 order by 3 desc", (d30,)).fetchall()
    if doh:
        add(sec, "middels", "Enheter som kan gå utenom Pi-hole med kryptert DNS",
            "Oppslag mot DNS-over-HTTPS-tjenester siste 30 d: " + ", ".join(f"{names(ip)} → {d} ({fmt(q)})" for ip, d, q in doh[:5]) + ".",
            "Tving all DNS via Pi-hole i OPNsense: omdiriger port 53 til Pi-hole, blokker DNS-over-TLS (port 853) ut, og legg kjente DoH-domener i Pi-hole sin sperreliste.",
            "OPNsense (Rogers beslutning) / Pi-hole")
    fs = c.execute("select ip, sum(q) from srvcat where day>=? and cat='Fildeling' group by ip order by 2 desc", (d30,)).fetchall()
    if fs:
        add(sec, "middels", "Torrent-trafikk fra server",
            "Torrent-trackere kontaktes fra " + ", ".join(f"{names(ip)} ({ip}, {fmt(q)} oppslag)" for ip, q in fs[:3]) + " siste 30 d.",
            "Sjekk at torrentklienten går via VPN med «kill switch», at den ikke har åpne porter mot internett, og at DNS-oppslagene ikke lekker utenom VPN-en (de ses her i Pi-hole).",
            "serveren")
    unk = [e for e in devices if e["owner"] == "ukjent" and e["queries"] > 1000]
    if unk:
        add(sec, "lav", "Enheter uten kjent eier",
            f"{len(unk)} aktive enheter er ikke navngitt (mange med privat MAC): " + ", ".join(e["name"] for e in unk[:6]) + ".",
            "Gi dem navn og eier i NetAlertX og i nettbruk/enheter.json, og slå på varsel i NetAlertX når en ny enhet dukker opp.",
            "NetAlertX / enheter.json")
    order = {"høy": 0, "middels": 1, "lav": 2}
    return sorted(priv, key=lambda r: order[r["priority"]]), sorted(sec, key=lambda r: order[r["priority"]])


# ---------- rapport ----------
def write_json(c, cls, devs, src_ok, recs_by=None):
    """recs_by=None: skriv data.json med siste lagrede anbefalinger. recs_by="hermes"/"oppstart"/…: regn ut anbefalingene på nytt og lagre dem først."""
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    d7 = (now - timedelta(days=6)).strftime("%Y-%m-%d")
    d30 = (now - timedelta(days=29)).strftime("%Y-%m-%d")
    p7a, p7b = (now - timedelta(days=13)).strftime("%Y-%m-%d"), (now - timedelta(days=7)).strftime("%Y-%m-%d")
    first_day = c.execute("select min(day) from daily").fetchone()[0]
    if not first_day:
        return
    names = lambda ip: "Andre i husstanden" if ip == "andre" else devs.info(ip)["name"]
    dinfo = lambda ip: {"kind": "personlig", "owner": "andre"} if ip == "andre" else devs.info(ip)

    def svc(site):
        k, name, cat, *_ = cls.match(site)
        if k == "trk":
            return name + " (sporing)", "Sporing/reklame"
        return (name, cat) if k else (site, "Annet")

    allp = [ip for (ip,) in c.execute("select distinct ip from hourly") if ip != "andre" and dinfo(ip)["kind"] == "personlig"]
    inp = ",".join("?" * len(allp)) or "''"

    # nettsteder (personlige enheter)
    def sites(since, limit):
        out = []
        for site, q, blk, trk, mins, ndev in c.execute(
                f"select site, sum(q), sum(blk), sum(trk), sum(mins), count(distinct ip) from daily where day>=? and ip in ({inp}) group by site order by sum(mins) desc, sum(q) desc limit ?",
                (since, *allp, limit)):
            s, cat = svc(site)
            out.append({"site": site, "service": s, "category": cat, "queries": q, "blocked": blk, "tracker_queries": trk, "active_min": mins, "devices": ndev})
        return out

    # tjenester og kategorier (fra alle nettsteder siste 30 d)
    services, cats = {}, {}
    for site, ip, q, blk, trk, mins in c.execute("select site, ip, sum(q), sum(blk), sum(trk), sum(mins) from daily where day>=? group by site, ip", (d30,)):
        if dinfo(ip)["kind"] != "personlig":  # tjenester og brukstid gjelder bare personlige enheter (smarthjem står under enheter)
            continue
        s, cat = svc(site)
        e = services.setdefault(s, {"service": s, "category": cat, "queries": 0, "blocked": 0, "active_min": 0, "devices": set(), "sites": set()})
        e["queries"] += q
        e["blocked"] += blk
        e["active_min"] += mins
        e["devices"].add(names(ip))
        e["sites"].add(site)
        k = cats.setdefault(cat, {"category": cat, "queries": 0, "active_min": 0, "blocked": 0})
        k["queries"] += q
        k["active_min"] += mins
        k["blocked"] += blk
    svc_list = sorted(services.values(), key=lambda e: (-e["active_min"], -e["queries"]))
    for e in svc_list:
        e["devices"] = sorted(e["devices"])
        e["sites"] = sorted(e["sites"])[:8]

    # enheter (nøkkel = MAC når DHCP-loggen kjenner den, ellers IP)
    last_ip = {mac: ip for ip, mac in c.execute("select ip, mac from dhcp d where ts=(select max(ts) from dhcp where mac=d.mac)")}
    devices = []
    for ip, q, blk, trk in c.execute("select ip, sum(q), sum(blk), sum(trk) from hourly where hour>=? group by ip order by sum(q) desc",
                                     (int((now - timedelta(days=30)).timestamp()) // 3600,)):
        info = dinfo(ip)
        mins, imins = c.execute("select coalesce(sum(mins),0), coalesce(sum(imins),0) from hourly where ip=? and hour>=?", (ip, int((now - timedelta(days=30)).timestamp()) // 3600)).fetchone()
        e = {"id": ip, "name": names(ip), "kind": info["kind"], "owner": info["owner"], "last_ip": last_ip.get(ip, ip if ":" not in ip else None), "queries": q, "blocked": blk, "tracker_queries": trk,
             "tracker_share": round(trk / q, 3) if q else 0, "contact_min": mins, "active_min": imins,
             "active_min_per_day": round(imins / max(1, min(30, (now - datetime.strptime(first_day, "%Y-%m-%d")).days + 1))), "hourly_active": [0] * 24}
        for hour, im in c.execute("select hour, imins from hourly where ip=? and hour>=?", (ip, int((now - timedelta(days=30)).timestamp()) // 3600)):
            e["hourly_active"][time.localtime(hour * 3600).tm_hour] += im
        if ip != "andre":
            e["top_services"] = []
            agg = {}
            for site, sq, sm in c.execute("select site, sum(q), sum(mins) from daily where ip=? and day>=? group by site", (ip, d30)):
                s, cat = svc(site)
                if cat in ("Sporing/reklame", "Infrastruktur/CDN"):
                    continue
                a = agg.setdefault(s, [0, 0, cat])
                a[0] += sm
                a[1] += sq
            e["top_services"] = [{"service": s, "category": v[2], "active_min": v[0], "queries": v[1]} for s, v in sorted(agg.items(), key=lambda x: -x[1][0])[:8]]
            e["top_trackers"] = [{"tracker": t, "company": co, "queries": tq, "blocked": tb} for t, co, tq, tb in c.execute(
                "select tdom, company, sum(q), sum(blk) from trk where ip=? and day>=? group by tdom order by sum(q) desc limit 8", (ip, d30))]
            e["unique_trackers"] = c.execute("select count(distinct tdom) from trk where ip=? and day>=?", (ip, d30)).fetchone()[0]
        devices.append(e)

    # sporere
    trackers = []
    for tdom, company, q, blk, ndev in c.execute(
            "select tdom, company, sum(q), sum(blk), count(distinct ip) from trk where day>=? group by tdom order by sum(q) desc limit 60", (d30,)):
        per = {names(ip): n for ip, n in c.execute("select ip, sum(q) from trk where tdom=? and day>=? group by ip order by sum(q) desc limit 6", (tdom, d30))}
        trackers.append({"tracker": tdom, "company": company, "queries": q, "blocked": blk, "blocked_share": round(blk / q, 3) if q else 0, "devices": per})
    companies = [{"company": co, "queries": q, "blocked": blk, "domains": nd, "devices": ndev} for co, q, blk, nd, ndev in c.execute(
        "select company, sum(q), sum(blk), count(distinct tdom), count(distinct ip) from trk where day>=? group by company order by sum(q) desc", (d30,))]

    # døgn og uke (siste 30 d, norsk tid)
    hod = [0] * 24
    hod_act = [0] * 24
    week = [[0] * 24 for _ in range(7)]
    h30 = int((now - timedelta(days=30)).timestamp()) // 3600
    pers = [ip for (ip,) in c.execute("select distinct ip from hourly where hour>=?", (h30,)) if ip != "andre" and dinfo(ip)["kind"] == "personlig"]
    ph = ",".join("?" * len(pers)) or "''"
    for hour, q, mins in c.execute(f"select hour, sum(q), sum(imins) from hourly where hour>=? and ip in ({ph}) group by hour", (h30, *pers)):
        lt = time.localtime(hour * 3600)
        hod[lt.tm_hour] += q
        hod_act[lt.tm_hour] += mins
        week[lt.tm_wday][lt.tm_hour] += mins

    # per dag, hele perioden
    daily = []
    for day, q, blk, trk in c.execute("select day, sum(q), sum(blk), sum(trk) from daily group by day order by day"):
        daily.append({"day": day, "queries": q, "blocked": blk, "tracker_queries": trk})
    act = defaultdict(int)
    for hour, mins in c.execute(f"select hour, sum(imins) from hourly where ip in ({','.join('?' * len(allp)) or chr(39) * 2}) group by hour", allp):
        act[time.strftime("%Y-%m-%d", time.localtime(hour * 3600))] += mins
    for d in daily:
        d["active_min"] = act.get(d["day"], 0)

    # uker per kategori
    weeks = defaultdict(lambda: defaultdict(int))
    for day, site, mins in c.execute(f"select day, site, sum(mins) from daily where ip in ({','.join('?' * len(allp)) or chr(39) * 2}) group by day, site", allp):
        wk = datetime.strptime(day, "%Y-%m-%d").strftime("%G-U%V")
        weeks[wk][svc(site)[1]] += mins
    weekly = [{"week": w, **dict(v)} for w, v in sorted(weeks.items())]

    new_sites = [{"site": s, "first_seen": datetime.fromtimestamp(ts).isoformat(timespec="minutes"), "device": names(ip), "service": svc(s)[0]}
                 for s, ts, ip in c.execute("select f.site, f.ts, f.ip from firstseen f where f.ts>=? and f.ts>=(select min(ts) from firstseen)+7*86400 order by f.ts desc limit 200",
                                            (int((now - timedelta(days=7)).timestamp()),)) if not is_local(s)][:40]

    tot = lambda since, until="9999": c.execute("select coalesce(sum(q),0), coalesce(sum(blk),0), coalesce(sum(trk),0), coalesce(sum(mins),0), count(distinct site), count(distinct day) from daily where day>=? and day<=?", (since, until)).fetchone()
    t30, t7, tp7, tall = tot(d30), tot(d7), tot(p7a, p7b), tot(first_day)
    pct = lambda a, b: round(100 * a / b, 1) if b else 0

    # innsikt i klartekst (for Roger og Claude)
    ins = []
    real = [s for s in svc_list if s["category"] not in ("Sporing/reklame", "Infrastruktur/CDN", "Annet")]
    if real:
        ins.append("Mest brukte tjenester siste 30 dager (aktive minutter): " + ", ".join(f"{s['service']} ({s['active_min'] // 60} t)" for s in real[:5]) + ".")
    ins.append(f"{pct(t30[2], t30[0])} % av DNS-oppslagene siste 30 dager gikk til sporing/reklame/analyse; Pi-hole blokkerte {pct(t30[1], t30[0])} % av alle oppslag.")
    if companies:
        ins.append("Selskapene som oftest kontaktes for sporing: " + ", ".join(f"{x['company']} ({x['queries']:,})".replace(",", " ") for x in companies[:5]) + ".")
    pd = [d for d in devices if d["id"] != "andre" and d["queries"] > 500]
    if pd:
        w = max(pd, key=lambda d: d["tracker_share"])
        ins.append(f"Enheten med størst andel sporing: {w['name']} ({round(100 * w['tracker_share'])} % av oppslagene, {w.get('unique_trackers', 0)} ulike sporere).")
    if sum(hod_act):
        peak = max(range(24), key=lambda h: hod_act[h])
        quiet = min(range(24), key=lambda h: hod_act[h])
        ins.append(f"Mest aktiv kl. {peak:02d}–{(peak + 1) % 24:02d}, roligst kl. {quiet:02d}–{(quiet + 1) % 24:02d} (siste 30 d).")
        wd = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]
        bd = max(range(7), key=lambda i: sum(week[i]))
        ins.append(f"Travleste ukedag: {wd[bd]}.")
    if tp7[3]:
        ins.append(f"Aktive minutter siste 7 dager mot uka før: {'+' if t7[3] >= tp7[3] else ''}{pct(t7[3] - tp7[3], tp7[3])} %.")
    if new_sites:
        ins.append("Nye nettsteder siste 7 dager: " + ", ".join(n["site"] for n in new_sites[:8]) + ".")

    out = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "period": {"from": first_day, "to": today, "days": tall[5]},
        "sources": {n: {"ok": ok} for n, ok in src_ok.items()},
        "for_claude": ("Aggregert DNS-bruk for Rogers hjemmenett fra Pi-hole (CT101 + CT103). 'queries' = DNS-oppslag (A/AAAA/HTTPS), "
                       "'active_min' for tjenester/nettsteder = minutter med minst ett oppslag dit; for enheter, døgn og uke = «interaktive minutter» (minst 3 ulike nettsteder samme minutt, et grovt mål på at noen faktisk bruker enheten; bakgrunnsapper gir likevel noe støy), "
                       "'tracker_queries' = oppslag mot kjente sporings-/reklamedomener eller som Pi-hole blokkerte. Toppliste-felt gjelder siste 30 dager, "
                       "'daily' og 'weekly' hele perioden. Servere er utelatt; 'Andre i husstanden' vises bare som totaler. Enheter identifiseres med MAC fra OPNsense sine DHCP-tildelinger på tidspunktet (fra 18.11.2026; før det antas første kjente MAC for IP-en), ellers IP; 'last_ip' er siste kjente adresse. "
                       "'recommendations' = anbefalinger for personvern og sikkerhet, regnet ut av dataene og Pi-hole-oppsettet én gang i uka av Hermes ('generated' = når). Trafikkmengde (bytes) finnes ikke i denne kilden."),
        "totals": {"d30": dict(zip(["queries", "blocked", "tracker_queries", "active_min", "sites", "days"], t30)),
                   "d7": dict(zip(["queries", "blocked", "tracker_queries", "active_min", "sites", "days"], t7)),
                   "prev7": dict(zip(["queries", "blocked", "tracker_queries", "active_min", "sites", "days"], tp7)),
                   "all": dict(zip(["queries", "blocked", "tracker_queries", "active_min", "sites", "days"], tall))},
        "insights": ins,
        "recommendations": None,
        "devices": devices,
        "services": [{**s} for s in svc_list[:60]],
        "categories": sorted(cats.values(), key=lambda k: -k["active_min"]),
        "top_sites_30d": sites(d30, 60),
        "top_sites_7d": sites(d7, 30),
        "trackers": trackers,
        "tracker_companies": companies,
        "hour_of_day": {"queries": hod, "active_min": hod_act},
        "weekday_hour_active_min": week,
        "daily": daily,
        "weekly_active_min_by_category": weekly,
        "new_sites_7d": new_sites,
    }
    if recs_by:
        pv, sc = recommendations(c, d30, names, dinfo, svc, trackers, devices, src_ok, fetch_config())
        rec = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "generated_by": recs_by,
               "schedule": "ukentlig via Hermes (CT130), mandag 06:00", "privacy": pv, "security": sc}
        with open(REC_FILE + f".{os.getpid()}.tmp", "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
        os.replace(REC_FILE + f".{os.getpid()}.tmp", REC_FILE)
    try:
        with open(REC_FILE, encoding="utf-8") as f:
            out["recommendations"] = json.load(f)
    except (OSError, ValueError):
        pass
    tmp = os.path.join(DATA, f"data.json.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, os.path.join(DATA, "data.json"))


def prune(c):
    cut = (datetime.now() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    c.execute("delete from daily where day<?", (cut,))
    c.execute("delete from trk where day<?", (cut,))
    c.execute("delete from hourly where hour<?", (int(time.time() - KEEP_DAYS * 86400) // 3600,))
    c.commit()


def main():
    os.makedirs(DATA, exist_ok=True)
    cls, devs = Classifier(), Devices()
    c = db()
    leases = Leases(c)
    agg = Agg(cls, devs, leases)
    log("nettbruk starter; kilder:", ", ".join(f"{n}={b} fra id {st}" for n, b, st in SOURCES))
    last_prune = 0
    while True:
        t0 = time.time()
        try:
            cls = agg.cls = Classifier()  # plukk opp endringer i tjenester.json uten omstart
            nd = leases.sync()
            n, ok = ingest(c, agg)
            write_json(c, cls, devs, ok, None if os.path.exists(REC_FILE) else "oppstart")
            if time.time() - last_prune > 86400:
                prune(c)
                last_prune = time.time()
            log(f"runde ferdig: {n} nye oppslag, {nd} DHCP-hendelser, {int(time.time() - t0)} s")
        except Exception as e:
            log("runde feilet:", type(e).__name__, e)
        time.sleep(max(30, INTERVAL - (time.time() - t0)))


def run_recommendations(by):
    """Engangskjøring for den ukentlige Hermes-jobben: docker exec nettbruk python /app/aggregate.py --anbefalinger hermes"""
    ok = {}
    for name, base, _st in SOURCES:
        try:
            with urllib.request.urlopen(base + "/health", timeout=30) as r:
                ok[name] = r.status == 200
        except Exception:
            ok[name] = False
    c = db()
    write_json(c, Classifier(), Devices(), ok, by)
    with open(REC_FILE, encoding="utf-8") as f:
        r = json.load(f)
    L = r["privacy"] + r["security"]
    print(json.dumps({"generated": r["generated"], "privacy": len(r["privacy"]), "security": len(r["security"]),
                      "high": [x["title"] for x in L if x["priority"] == "høy"]}, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--anbefalinger":
        run_recommendations(sys.argv[2] if len(sys.argv) > 2 else "manuelt")
    else:
        main()
