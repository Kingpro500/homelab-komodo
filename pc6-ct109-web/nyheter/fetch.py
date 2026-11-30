"""Nyhetsoversikt: henter toppsakene per land og oversetter overskrifter til norsk.

Leser feeds.json, skriver /data/data.json (lest av nyheter/index.html via nginx).
Kun Python-standardbiblioteket. Kjører i en løkke hvert INTERVAL sekund.
"""
import email.utils
import html
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.parse
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

APP = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR", "/data")
INTERVAL = int(os.environ.get("INTERVAL", "1800"))
PER_COUNTRY = int(os.environ.get("PER_COUNTRY", "10"))
PER_PAPER = int(os.environ.get("PER_PAPER", "3"))
MAX_NEW_TR = int(os.environ.get("MAX_NEW_TRANSLATIONS", "700"))  # nye oversettelser per runde; resten vises på originalspråket til neste runde
new_tr = 0
MAX_NEW_DESC = int(os.environ.get("MAX_NEW_INGRESS", "300"))  # nye ingress-oversettelser per runde
new_desc = 0
TAG_RE = re.compile(r"<[^>]+>")


def ingress(raw, title):
    """Kort ingress fra RSS/Atom-beskrivelsen: uten HTML, høyst ca. 240 tegn."""
    t = " ".join(TAG_RE.sub(" ", html.unescape(html.unescape(raw or ""))).split())
    if len(t) < 25 or t.lower().startswith(title.lower()[:40]) and len(t) < len(title) + 15:
        return ""
    if len(t) > 240:
        t = t[:240].rsplit(" ", 1)[0].rstrip(",.;:–-") + " …"
    return t
TARGET = "no"
NO_TRANSLATE = {"no", "nb", "nn", "sv", "da", "en"}
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"

CACHE_FILE = os.path.join(DATA, "translations.json")
# Google News-søk for aviser uten RSS hentes sjeldnere enn resten (skåner Google for 429)
SEARCH_TTL = int(os.environ.get("SEARCH_TTL", "5400"))
search_cache = {}
SEARCH_FILE = os.path.join(DATA, "search.json")  # overlever omstart, så en restart ikke gir full runde mot Google
cache = {}


def log(*a):
    print(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


_last_google = 0.0
google_calls = [0]
# Google sperrer hele hjemme-IP-en ("Sorry … automated queries") ved for mange kall – også for nettleseren
# som klikker på sakene. Derfor: lengre pause mellom kall, toppsaker sjeldnere, og de mindre landene spredt utover rundene.
GOOGLE_GAP = float(os.environ.get("GOOGLE_GAP", 10))
TOP_REFRESH = int(os.environ.get("TOP_REFRESH", 3600))   # toppsaker (Google News) hentes høyst én gang i timen
MAX_REFRESH = int(os.environ.get("MAX_REFRESH", 40))     # høyst så mange "refresh"-seksjoner hentes på nytt per runde
MAX_TOP_SMALL = int(os.environ.get("MAX_TOP_SMALL", 20)) # høyst så mange toppsaklister for de mindre landene per runde (eldste først)
_google_lock = threading.Lock()
# Andre nettsteder som sperrer ved mange kall: minste antall sekunder mellom kall
THROTTLE = {"www.bing.com": 2.0, "www.reddit.com": 7.0, "www.youtube.com": 1.0}
_host_locks = {h: threading.Lock() for h in THROTTLE}
_host_last = {}


def get(url, timeout=20):
    """HTTP GET. Kall til Google News går i kø (min. 3 s mellomrom) og prøves igjen én gang ved 429."""
    global _last_google
    host = urllib.parse.urlparse(url).netloc
    google = host == "news.google.com"
    if host in THROTTLE:
        with _host_locks[host]:
            wait = _host_last.get(host, 0) + THROTTLE[host] - time.time()
            if wait > 0:
                time.sleep(wait)
            _host_last[host] = time.time()
    for attempt in (1, 2):
        if google:
            with _google_lock:
                wait = _last_google + GOOGLE_GAP - time.time()
                if wait > 0:
                    time.sleep(wait)
                _last_google = time.time()
                google_calls[0] += 1
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 429 and google and attempt == 1:
                log("429 fra Google, venter 60 s")
                with _google_lock:
                    time.sleep(60)
                continue
            raise


def text(el, tag):
    c = el.find(tag)
    return (c.text or "").strip() if c is not None and c.text else ""


def _rdf(x, ns):
    """Gjør et RSS 1.0-element om til vanlig RSS-form (title/link/description/pubDate uten navnerom)."""
    e = ET.Element("item")
    for tag in ("title", "link", "description"):
        c = x.find(ns + tag)
        if c is not None:
            ET.SubElement(e, tag).text = c.text
    dt = x.find("{http://purl.org/dc/elements/1.1/}date")
    if dt is not None and dt.text:
        try:
            ET.SubElement(e, "pubDate").text = email.utils.format_datetime(datetime.fromisoformat(dt.text.replace("Z", "+00:00")))
        except Exception:
            pass
    return e


def parse_feed(raw, kind):
    root = ET.fromstring(raw)
    items = []
    R1 = "{http://purl.org/rss/1.0/}"
    for it in list(root.iter("item")) + [_rdf(x, R1) for x in root.iter(R1 + "item")]:
        title = html.unescape(text(it, "title"))
        link = text(it, "link")
        pub = text(it, "pubDate")
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
        if kind == "gnews" and source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)]
        ts = None
        if pub:
            try:
                ts = email.utils.parsedate_to_datetime(pub).astimezone(timezone.utc).isoformat()
            except Exception:
                pass
        if "bing.com/news/apiclick" in link:
            link = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [link])[0]
        if len(title.strip(" -–")) >= 8 and title.strip() != source and link:
            it_ = {"original": title, "link": link, "source": source, "published": ts}
            if kind != "gnews":  # Google News-beskrivelsen er bare en lenkeliste
                d = ingress(text(it, "description"), title)
                if d:
                    it_["desc"] = d
            items.append(it_)
    # Atom
    ns = "{http://www.w3.org/2005/Atom}"
    for it in root.iter(ns + "entry"):
        title = html.unescape(text(it, ns + "title"))
        l = it.find(ns + "link")
        link = l.get("href") if l is not None else ""
        ts = text(it, ns + "updated") or text(it, ns + "published")
        if title and link:
            it_ = {"original": title, "link": link, "source": "", "published": ts or None}
            raw = text(it, ns + "summary") or text(it, ns + "content")
            if not raw:
                md = it.find(".//{http://search.yahoo.com/mrss/}description")
                raw = md.text if md is not None and md.text else ""
            d = ingress(raw, title)
            if d:
                it_["desc"] = d
            items.append(it_)
    return items


DISC_FILE = os.path.join(DATA, "discovered.json")
discovered = {}
FEED_RE = re.compile(r'<link\b[^>]*>', re.I)


def find_feed(url):
    """Gi en avisforside -> RSS/Atom-adresse (fra <link rel=alternate>). Huskes i discovered.json."""
    known = discovered.get(url)
    if known and known.get("feed") and time.time() - known["t"] < 7 * 86400:
        return known["feed"]
    if known and not known.get("feed") and time.time() - known["t"] < 86400:
        raise ValueError("ingen RSS (husket, prøves igjen om et døgn)")
    try:
        return _discover(url)
    except Exception:
        discovered[url] = {"feed": None, "t": time.time()}
        raise


def _discover(url):
    raw = get(url)
    head = raw[:4000].lstrip().lower()
    if head.startswith(b"<?xml") or b"<rss" in head or b"<feed" in head or b"<rdf:rdf" in head:
        feed = url
    else:
        feed = None
        for tag in FEED_RE.findall(raw.decode("utf-8", "replace")):
            if re.search(r'type=["\']application/(rss|atom)\+xml', tag, re.I):
                m = re.search(r'href=["\']([^"\']+)', tag, re.I)
                if m:
                    feed = urllib.parse.urljoin(url, html.unescape(m.group(1)))
                    break
        if not feed:
            for guess in ("rss", "feed", "rss.xml", "feed/", "?service=rss"):
                g = urllib.parse.urljoin(url if url.endswith("/") else url + "/", guess)
                try:
                    b = get(g, 10)[:2000].lower()
                    if b"<rss" in b or b"<feed" in b:
                        feed = g
                        break
                except Exception:
                    pass
    if not feed:
        raise ValueError("fant ingen RSS-feed på siden")
    discovered[url] = {"feed": feed, "t": time.time()}
    return feed


EDITIONS = {"en": "hl=en-US&gl=US&ceid=US:en", "no": "hl=no&gl=NO&ceid=NO:no", "sv": "hl=sv&gl=SE&ceid=SE:sv",
            "da": "hl=da&gl=DK&ceid=DK:da", "fr": "hl=fr&gl=FR&ceid=FR:fr", "de": "hl=de&gl=DE&ceid=DE:de"}


def bing_search_url(url):
    host = urllib.parse.urlparse(url).netloc.removeprefix("www.")
    path = urllib.parse.urlparse(url).path.strip("/")
    q = f"site:{host}/{path}" if path and path.count("/") <= 1 and len(path) > 2 else f"site:{host}"
    return "https://www.bing.com/news/search?format=rss&qft=" + urllib.parse.quote('sortbydate="1"') + "&q=" + urllib.parse.quote(q)


def site_search_url(url, country, lang=None):
    host = urllib.parse.urlparse(url).netloc.removeprefix("www.")
    path = urllib.parse.urlparse(url).path.strip("/")
    # Undermapper som /en eller /chicago tas med så søket treffer riktig utgave
    q = f"site:{host}/{path}" if path and path.count("/") <= 1 and len(path) > 2 else f"site:{host}"
    edition = EDITIONS.get(lang, EDITIONS["en"])
    if lang in (None, country.get("lang")):
        for s in country.get("sources", []):
            if s.get("type") == "gnews":
                edition = "&".join(kv for kv in urllib.parse.urlparse(s["url"]).query.split("&") if not kv.startswith("q="))
    return "https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:2d") + "&" + edition


def translate(s, lang, desc=False):
    key = f"{lang}|{s}"
    if key in cache:
        cache[key]["seen"] = time.time()
        return cache[key]["t"]
    global new_tr, new_desc
    if desc:
        if new_desc >= MAX_NEW_DESC:
            return None
        new_desc += 1
    else:
        if new_tr >= MAX_NEW_TR:
            return None
        new_tr += 1
    t = None
    try:
        q = urllib.parse.quote(s)
        r = json.loads(get(f"https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl={TARGET}&q={q}", 15))
        first = r[0]
        t = first if isinstance(first, str) else first[0]
    except Exception as e:
        log("oversettelse (google) feilet:", type(e).__name__, e)
        try:
            q = urllib.parse.quote(s)
            r = json.loads(get(f"https://api.mymemory.translated.net/get?q={q}&langpair={lang}|{TARGET}", 15))
            if r.get("responseStatus") == 200:
                t = r["responseData"]["translatedText"]
        except Exception as e2:
            log("oversettelse (mymemory) feilet:", type(e2).__name__, e2)
    if t:
        t = html.unescape(t).strip()
        cache[key] = {"t": t, "seen": time.time()}
    time.sleep(0.3)
    return t


def load_cache():
    global cache, discovered, search_cache
    try:
        with open(SEARCH_FILE) as f:
            search_cache = json.load(f)
    except Exception:
        search_cache = {}
    try:
        with open(CACHE_FILE) as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    try:
        with open(DISC_FILE) as f:
            discovered = json.load(f)
    except Exception:
        discovered = {}


def tr_items(items, lang):
    for it in items:
        d = it.pop("desc", None)
        if lang not in NO_TRANSLATE:
            it["title"] = translate(it["original"], lang) or it["original"]
            if d:
                it["ingress"] = translate(d, lang, desc=True) or d
        else:
            it["title"] = it.pop("original")
            if d:
                it["ingress"] = d
    return items


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def fetch_paper(pp, c):
    """Hent én avis/kilde. Returnerer (oppføring, uoversatte saker)."""
    plang = pp.get("lang", c.get("lang", "en"))
    n = c.get("per_paper", PER_PAPER)
    entry = {"name": pp["name"], "home": pp.get("home", pp["url"]), "lang": plang, "lean": pp.get("lean"), "items": [], "error": None, "via": "rss"}
    try:
        got = parse_feed(get(find_feed(pp["url"])), "rss")
        if not got:
            raise ValueError("tom feed")
    except Exception as e:
        # reserve: nyhetssøk på kildens eget domene — Bing først, Google News til slutt
        log(c["name"], pp["name"], "ingen RSS, bruker søk:", f"{type(e).__name__}: {e}"[:100])
        got, errs = [], []
        for engine, su in (("bing", bing_search_url(pp["url"])), ("gnews", site_search_url(pp["url"], c, plang))):
            try:
                hit = search_cache.get(su)
                if hit and time.time() - hit["t"] < SEARCH_TTL:
                    got = [dict(x) for x in hit["items"]]
                else:
                    got = parse_feed(get(su), engine if engine == "gnews" else "rss")
                    got.sort(key=lambda x: x["published"] or "", reverse=True)
                    got = got[:n]
                    search_cache[su] = {"t": time.time(), "items": [dict(x) for x in got]}
                if got:
                    entry["via"] = engine
                    break
            except Exception as e2:
                errs.append(f"{engine}: {type(e2).__name__}: {e2}"[:120])
        if not got:
            entry["error"] = "; ".join(errs) or "ingen saker funnet"
            log(c["name"], pp["name"], "feilet:", entry["error"])
    return entry, got[:n]


def fetch_top(c):
    lists, errors = [], []
    for src in c.get("sources", []):
        try:
            lists.append(parse_feed(get(src["url"]), src.get("type", "rss")))
        except Exception as e:
            errors.append(f"{src['url']}: {type(e).__name__}: {e}")
            log(c["name"], "feilet:", errors[-1])
    # flett kildene: 1. fra hver, 2. fra hver, ...
    items, seen = [], set()
    for i in range(max((len(l) for l in lists), default=0)):
        for l in lists:
            if i < len(l) and l[i]["link"] not in seen and l[i]["original"].lower() not in seen:
                seen.add(l[i]["link"])
                seen.add(l[i]["original"].lower())
                items.append(l[i])
    return items[:c.get("per_top", PER_COUNTRY)], errors


def run_once():
    with open(os.path.join(APP, "feeds.json")) as f:
        conf = json.load(f)
    sections = [dict(c, kind="land") for c in conf.get("countries", [])] + [dict(t, kind="tema") for t in conf.get("topics", [])]
    order = conf.get("order", [])
    sections.sort(key=lambda s: order.index(s["code"]) if s["code"] in order else len(order))
    t0 = time.time()
    global new_tr, new_desc
    new_tr = new_desc = 0
    google_calls[0] = 0
    # seksjoner med "refresh" (de mindre landene) hentes sjeldnere: gjenbruk forrige resultat til det er gammelt nok
    prev = {}
    try:
        with open(os.path.join(DATA, "data.json")) as f:
            prev = {x["code"]: x for x in json.load(f).get("countries", []) if x.get("fetched")}
    except Exception:
        pass
    reuse = {si for si, c in enumerate(sections)
             if c.get("refresh") and c["code"] in prev and t0 - prev[c["code"]]["fetched"] < c["refresh"] - 300}
    # spre de mindre landene: høyst MAX_REFRESH av de forfalte hentes nå (de eldste først), resten venter til neste runde
    due = sorted((si for si, c in enumerate(sections) if c.get("refresh") and si not in reuse and c["code"] in prev),
                 key=lambda si: prev[sections[si]["code"]]["fetched"])
    reuse |= set(due[MAX_REFRESH:])
    # toppsakene: gjenbruk forrige liste (allerede oversatt) til den er TOP_REFRESH gammel
    top_reuse = {si for si, c in enumerate(sections) if si not in reuse and c["code"] in prev
                 and t0 - prev[c["code"]].get("top_fetched", prev[c["code"]]["fetched"]) < TOP_REFRESH - 300}
    small = sorted((si for si, c in enumerate(sections) if c.get("refresh") and si not in reuse and si not in top_reuse and c["code"] in prev),
                   key=lambda si: prev[sections[si]["code"]].get("top_fetched", prev[sections[si]["code"]]["fetched"]))
    top_reuse |= set(small[MAX_TOP_SMALL:])
    with ThreadPoolExecutor(max_workers=8) as pool:
        tops = list(pool.map(lambda sc: ([], []) if sc[0] in reuse or sc[0] in top_reuse else fetch_top(sc[1]), enumerate(sections)))
        jobs = [(si, pool.submit(fetch_paper, pp, c)) for si, c in enumerate(sections) if si not in reuse for pp in c.get("papers", [])]
        results = [(si, f.result()) for si, f in jobs]
    out = []
    for si, c in enumerate(sections):
        if si in reuse:
            out.append(prev[c["code"]] | {k: c.get(k) for k in ("name", "flag", "kind", "region", "also")} | {"tier": c.get("tier", 1)})
            continue
        lang = c.get("lang", "en")
        items, errors = tops[si]
        papers = []
        for sj, (entry, got) in results:
            if sj == si:
                entry["items"] = tr_items(got, entry["lang"])
                papers.append(entry)
        if si in top_reuse:
            p_ = prev[c["code"]]
            top_items, top_err, top_t = p_.get("items", []), p_.get("error"), p_.get("top_fetched", p_["fetched"])
        else:
            top_items, top_err, top_t = tr_items(items, c.get("top_lang", lang)), "; ".join(errors) or None, t0
        out.append({k: c.get(k) for k in ("code", "name", "flag", "kind", "region", "also")} | {"lang": lang, "items": top_items, "papers": papers,
                    "error": top_err, "tier": c.get("tier", 1), "fetched": t0, "top_fetched": top_t})
    # rydd cache: glem oversettelser som ikke er brukt på 7 dager
    cutoff = time.time() - 7 * 86400
    for k in [k for k, v in cache.items() if v.get("seen", 0) < cutoff]:
        del cache[k]
    save_json(CACHE_FILE, cache)
    save_json(DISC_FILE, discovered)
    for k in [k for k, v in search_cache.items() if time.time() - v["t"] > SEARCH_TTL]:
        del search_cache[k]
    save_json(SEARCH_FILE, search_cache)
    save_json(os.path.join(DATA, "data.json"), {"updated": datetime.now(timezone.utc).isoformat(), "interval": INTERVAL, "countries": out})
    log("ferdig på", int(time.time() - t0), "s:", len(reuse), "seksjoner gjenbrukt,", len(top_reuse), "toppsaklister gjenbrukt,", google_calls[0], "Google News-kall,", new_tr, "nye oversettelser,", new_desc, "nye ingresser oversatt,", sum(len(c["items"]) for c in out), "toppsaker,",
        sum(len(p["items"]) for c in out for p in c["papers"]), "kildesaker fra", len(out), "seksjoner")


def main():
    os.makedirs(DATA, exist_ok=True)
    load_cache()
    while True:
        try:
            run_once()
        except Exception as e:
            log("runde feilet:", type(e).__name__, e)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
