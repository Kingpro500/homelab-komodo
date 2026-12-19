"""Nyhetsoversikt: henter toppsakene per land og oversetter overskrifter (til norsk i Skandinavia, ellers til engelsk).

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
new_extra = 0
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
TARGET = "no"  # Skandinavia (region «norden»); alle andre seksjoner oversettes til engelsk (fra 4. des 2026)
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
FRESH = set(os.environ.get("FRESH", "no,us").split(","))  # seksjoner som hentes hver runde
SPREAD = int(os.environ.get("SPREAD", 43200))            # alle andre fornyes én gang i løpet av så mange sekunder (12 t)
# Ekstra kilder per land ("extra" i feeds.json): egen fil extra.json, hver kilde hentes én gang i døgnet,
# bare Bing som reserve (aldri Google News), eget tak på nye oversettelser.
EXTRA_SPREAD = int(os.environ.get("EXTRA_SPREAD", 86400))
EXTRA_PER = int(os.environ.get("EXTRA_PER", 5))
MAX_NEW_EXTRA_TR = int(os.environ.get("MAX_NEW_EXTRA_TRANSLATIONS", 150))
MAX_EXTRA_FIRST = int(os.environ.get("MAX_EXTRA_FIRST", 300))  # høyst så mange aldri hentede ekstrakilder per runde
EXTRA_FILE = os.path.join(DATA, "extra.json")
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
                # alle tråder venter: skyv neste tillatte Google-kall 90 s fram (før spurte de andre videre hvert GOOGLE_GAP og fikk nye 429)
                with _google_lock:
                    if _last_google < time.time():
                        log("429 fra Google, alle Google-kall venter 90 s")
                    _last_google = max(_last_google, time.time() + 90)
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


_A = re.compile(r'<a\s[^>]*?href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
_SKIP = re.compile(r"\.(jpe?g|png|gif|webp|svg|pdf|mp4)(\?|$)|^(mailto|javascript):", re.I)


def parse_links(raw, base):
    """Lenkesider uten RSS (Drudge, Popurls o.l.): overskriftene er bare lenker. Tar lenker med «setningstekst»
    (minst 25 tegn og 4 ord) i sidens rekkefølge, uten duplikater og uten sidens egne menylenker."""
    page = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    page = re.sub(r"(?is)<(script|style|nav|footer|head)\b.*?</\1>", " ", page)
    own = urllib.parse.urlparse(base).netloc.lower().removeprefix("www.")
    items, seen = [], set()
    for href, inner in _A.findall(page):
        title = re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", inner))).strip()
        title = re.sub(r"\s+\d{1,2}[:.]\d{2}$", "", title)  # klokkeslett bak tittelen (Startsiden o.l.)
        link = urllib.parse.urljoin(base, html.unescape(href.strip()))
        host = urllib.parse.urlparse(link).netloc.lower().removeprefix("www.")
        if (len(title) < 25 or len(title.split()) < 4 or not link.startswith("http") or _SKIP.search(link)
                or link in seen or title.lower() in seen or host == own):
            continue
        seen.update((link, title.lower()))
        items.append({"original": title, "link": link, "source": host, "published": None})
    return items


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


def tgt_for(c):
    """Målspråk for en seksjon: norsk i Skandinavia, ellers engelsk."""
    return TARGET if c.get("region") == "norden" else "en"


def translate(s, lang, desc=False, extra=False, tgt=TARGET):
    key = f"{lang}|{s}" if tgt == TARGET else f"{lang}>{tgt}|{s}"
    if key in cache:
        cache[key]["seen"] = time.time()
        return cache[key]["t"]
    # Overgang til engelsk: til den engelske er klar, brukes en eldre norsk oversettelse fremfor originalen.
    fallback = cache.get(f"{lang}|{s}", {}).get("t") if tgt != TARGET else None
    global new_tr, new_desc, new_extra
    if extra:
        if new_extra >= MAX_NEW_EXTRA_TR:
            return fallback
        new_extra += 1
    elif desc:
        if new_desc >= MAX_NEW_DESC:
            return fallback
        new_desc += 1
    else:
        if new_tr >= MAX_NEW_TR:
            return fallback
        new_tr += 1
    t = None
    try:
        q = urllib.parse.quote(s)
        r = json.loads(get(f"https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl={tgt}&q={q}", 15))
        first = r[0]
        t = first if isinstance(first, str) else first[0]
    except Exception as e:
        log("oversettelse (google) feilet:", type(e).__name__, e)
        try:
            q = urllib.parse.quote(s)
            r = json.loads(get(f"https://api.mymemory.translated.net/get?q={q}&langpair={lang}|{tgt}", 15))
            if r.get("responseStatus") == 200:
                t = r["responseData"]["translatedText"]
        except Exception as e2:
            log("oversettelse (mymemory) feilet:", type(e2).__name__, e2)
    if t:
        t = html.unescape(t).strip()
        cache[key] = {"t": t, "seen": time.time()}
    time.sleep(0.3)
    return t or fallback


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


def tr_items(items, lang, extra=False, tgt=TARGET):
    for it in items:
        d = it.pop("desc", None)
        if extra:
            # ekstrakilder: bare titler oversettes (eget tak); uoversatte merkes og prøves igjen i senere runder
            if lang in NO_TRANSLATE:
                it["title"] = it.pop("original")
                if d:
                    it["ingress"] = d
            else:
                t = translate(it["original"], lang, extra=True, tgt=tgt)
                it["title"] = t or it["original"]
                if not t:
                    it["pending"] = 1
            continue
        if lang not in NO_TRANSLATE:
            it["title"] = translate(it["original"], lang, tgt=tgt) or it["original"]
            if d:
                it["ingress"] = translate(d, lang, desc=True, tgt=tgt) or d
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


STALE_DAYS = 90


# Høyst én sak per kilde i hver av disse kategoriene (kjennes igjen på avsnittet i adressen, f.eks. dn.no/smak/vin/…).
# Gjelder alle seksjoner. Bilsaker begrenses ikke (Roger vil ha mange). Rene sportsaviser er fjernet fra feeds.json.
CAPS = {
    "sport": {"sport", "sports", "sporten", "idrett", "fotball", "football", "soccer", "calcio", "futbol", "futebol", "deportes", "esportes",
              "biatlon", "biathlon", "langrenn", "alpint", "handball", "håndball", "ishockey", "hockey", "tennis", "golf", "formel1", "f1",
              "sykkel", "cycling", "nfl", "nba", "premier-league", "eliteserien", "vm", "ol", "esport"},
    "wine": {"vin", "vinguide", "vinanmeldelser", "wine", "wines", "vinkjelleren", "drikke"},
}


def cap_items(got, c):
    seen, out = set(), []
    for it in got:
        segs = {x.lower() for x in urllib.parse.urlparse(it.get("link", "")).path.split("/") if x}
        kind = next((k for k, words in CAPS.items() if segs & words), None)
        if kind:
            if kind in seen:
                continue
            seen.add(kind)
        out.append(it)
    return out


def fetch_paper(pp, c, n=None, engines=("bing", "gnews")):
    """Hent én avis/kilde. Returnerer (oppføring, uoversatte saker)."""
    plang = pp.get("lang", c.get("lang", "en"))
    n = n or c.get("per_paper", PER_PAPER)
    entry = {"name": pp["name"], "home": pp.get("home", pp["url"]), "lang": plang, "lean": pp.get("lean"), "items": [], "error": None, "via": "rss"}
    stale = []  # død feed (nyeste sak eldre enn STALE_DAYS): prøv søk, men behold feeden om søket ikke gir noe
    try:
        if pp.get("scrape"):  # lenkeside uten RSS: les overskriftene rett fra siden
            got = parse_links(get(pp["url"]), pp["url"])
            if not got:
                raise ValueError("fant ingen lenker på siden")
            entry["via"] = "side"
            return entry, cap_items(got, c)[:n]
        got = parse_feed(get(find_feed(pp["url"])), "rss")
        if not got:
            raise ValueError("tom feed")
        newest = max((x["published"] for x in got if x["published"]), default=None)
        if newest and time.time() - datetime.fromisoformat(newest).timestamp() > STALE_DAYS * 86400:
            stale = got
            raise ValueError(f"feeden er død, nyeste sak {newest[:10]}")
    except Exception as e:
        # reserve: nyhetssøk på kildens eget domene — Bing først, Google News til slutt
        log(c["name"], pp["name"], "ingen RSS, bruker søk:", f"{type(e).__name__}: {e}"[:100])
        got, errs = [], []
        for engine, su in [(e, bing_search_url(pp["url"]) if e == "bing" else site_search_url(pp["url"], c, plang)) for e in engines]:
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
        if not got and stale:
            got, entry["via"] = stale, "rss"
        elif not got:
            entry["error"] = "; ".join(errs) or "no stories found"
            log(c["name"], pp["name"], "feilet:", entry["error"])
    return entry, cap_items(got, c)[:n]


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


def run_extra(conf, cycle):
    """Ekstrakildene: de som aldri er hentet + de eldste, så mange at alle fornyes i løpet av EXTRA_SPREAD."""
    t0 = time.time()
    try:
        with open(EXTRA_FILE) as f:
            old = json.load(f).get("countries", {})
    except Exception:
        old = {}
    want = [(c, pp) for c in conf.get("countries", []) for pp in c.get("extra", [])]
    have = {(code, e["name"]): e for code, es in old.items() for e in es}
    missing = [(c, pp) for c, pp in want if (c["code"], pp["name"]) not in have][:MAX_EXTRA_FIRST]
    known = sorted(((c, pp) for c, pp in want if (c["code"], pp["name"]) in have), key=lambda x: have[(x[0]["code"], x[1]["name"])].get("fetched", 0))
    budget = -(-len(want) * cycle // EXTRA_SPREAD) if want else 0
    todo = missing + [x for x in known if t0 - have[(x[0]["code"], x[1]["name"])].get("fetched", 0) >= EXTRA_SPREAD or known.index(x) < budget]
    with ThreadPoolExecutor(max_workers=8) as pool:
        res = list(pool.map(lambda x: (x[0], fetch_paper(x[1], x[0], EXTRA_PER, ("bing",))), todo))
    for c, (entry, got) in res:
        entry["items"] = tr_items(got, entry["lang"], extra=True, tgt=tgt_for(c))
        entry["fetched"] = t0
        have[(c["code"], entry["name"])] = entry
    # prøv igjen å oversette titler som ikke rakk det før (innenfor taket)
    tgts = {c["code"]: tgt_for(c) for c, _ in want}
    for (code, _), e in have.items():
        for it in e.get("items", []):
            if it.get("pending"):
                t = translate(it["title"], e["lang"], extra=True, tgt=tgts.get(code, "en"))
                if t:
                    it["original"], it["title"] = it["title"], t
                    del it["pending"]
    out = {}
    for c, pp in want:
        e = have.get((c["code"], pp["name"]))
        if e:
            out.setdefault(c["code"], []).append(e)
    save_json(EXTRA_FILE, {"updated": datetime.now(timezone.utc).isoformat(), "countries": out})
    pend = sum(1 for es in out.values() for e in es for it in e.get("items", []) if it.get("pending"))
    log("ekstrakilder:", len(todo), "hentet,", len(want) - len(todo), "gjenbrukt,", new_extra, "nye oversettelser,", pend, "venter på oversettelse,",
        sum(1 for es in out.values() for e in es if not e.get("items")), "uten saker")


# Toppstripa øverst på siden: viktigste i Norge (Google News sine toppsaker for Norge, rekkefølgen er Googles vekting),
# viktigste i Bergen (Google News lokalside for Bergen) og viktigste i verden (Google News World, britisk utgave). 10 av hver.
TOPBAR = {"bergen": ("https://news.google.com/rss/headlines/section/geo/Bergen?hl=no&gl=NO&ceid=NO:no", "no"),
          "world": ("https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-GB&gl=GB&ceid=GB:en", "en")}


def fetch_topbar(out, prev_tb):
    tb = {"no": next((c["items"][:10] for c in out if c["code"] == "no"), [])}
    for k, (url, lang) in TOPBAR.items():
        try:
            items = parse_feed(get(url), "gnews")
            if k == "bergen":  # ikke samme sak som Norge-toppsaken
                taken = {i.get("title", "").lower() for i in tb["no"][:1]}
                items = [i for i in items if i["original"].lower() not in taken]
            tb[k] = tr_items(items[:10], lang, tgt=lang)
            if not tb[k]:
                raise ValueError("ingen saker")
        except Exception as e:
            log("toppstripe", k, "feilet:", type(e).__name__, e)
            tb[k] = prev_tb.get(k, [])
    return tb


def run_once():
    with open(os.path.join(APP, "feeds.json")) as f:
        conf = json.load(f)
    sections = [dict(c, kind="land") for c in conf.get("countries", [])] + [dict(t, kind="tema") for t in conf.get("topics", [])]
    order = conf.get("order", [])
    sections.sort(key=lambda s: order.index(s["code"]) if s["code"] in order else len(order))
    t0 = time.time()
    global new_tr, new_desc, new_extra
    new_tr = new_desc = new_extra = 0
    google_calls[0] = 0
    # seksjoner med "refresh" (de mindre landene) hentes sjeldnere: gjenbruk forrige resultat til det er gammelt nok
    prev, prev_meta = {}, {}
    try:
        with open(os.path.join(DATA, "data.json")) as f:
            prev_meta = json.load(f)
            prev = {x["code"]: x for x in prev_meta.get("countries", []) if x.get("fetched")}
    except Exception:
        pass
    # Bare FRESH-seksjonene (Norge og USA) hentes hver runde. Alle andre land, delstater og temaer spres jevnt
    # over SPREAD sekunder (12 t): hver runde hentes de eldste, så mange at alle rekker én runde i løpet av SPREAD.
    others = [si for si, c in enumerate(sections) if c["code"] not in FRESH]
    cycle = INTERVAL + prev_meta.get("duration", 600)
    budget = max(1, -(-len(others) * cycle // SPREAD))
    known = sorted((si for si in others if sections[si]["code"] in prev), key=lambda si: prev[sections[si]["code"]]["fetched"])
    fetch_now = {si for si in others if sections[si]["code"] not in prev} | set(known[:budget]) \
        | {si for si in known if t0 - prev[sections[si]["code"]]["fetched"] >= SPREAD}
    # en seksjon som har fått nye kilder i feeds.json hentes med en gang, ikke først når turen kommer
    names = lambda x: {pp["name"] for pp in x.get("papers", [])}
    fetch_now |= {si for si in known if names(sections[si]) - names(prev[sections[si]["code"]])}
    reuse = {si for si in known if si not in fetch_now}
    top_reuse = set()
    with ThreadPoolExecutor(max_workers=8) as pool:
        tops = list(pool.map(lambda sc: ([], []) if sc[0] in reuse or sc[0] in top_reuse else fetch_top(sc[1]), enumerate(sections)))
        jobs = [(si, pool.submit(fetch_paper, pp, c)) for si, c in enumerate(sections) if si not in reuse for pp in c.get("papers", [])]
        results = [(si, f.result()) for si, f in jobs]
    out = []
    for si, c in enumerate(sections):
        if si in reuse:
            out.append(prev[c["code"]] | {k: c.get(k) for k in ("name", "flag", "kind", "region", "also")} | {"tier": c.get("tier", 1), "extra_n": len(c.get("extra", []))})
            continue
        lang = c.get("lang", "en")
        items, errors = tops[si]
        papers = []
        for sj, (entry, got) in results:
            if sj == si:
                entry["items"] = tr_items(got, entry["lang"], tgt=tgt_for(c))
                papers.append(entry)
        if si in top_reuse:
            p_ = prev[c["code"]]
            top_items, top_err, top_t = p_.get("items", []), p_.get("error"), p_.get("top_fetched", p_["fetched"])
        else:
            top_items, top_err, top_t = tr_items(items, c.get("top_lang", lang), tgt=tgt_for(c)), "; ".join(errors) or None, t0
        out.append({k: c.get(k) for k in ("code", "name", "flag", "kind", "region", "also")} | {"lang": lang, "items": top_items, "papers": papers,
                    "error": top_err, "tier": c.get("tier", 1), "fetched": t0, "top_fetched": top_t, "extra_n": len(c.get("extra", []))})
    try:
        run_extra(conf, cycle)
    except Exception as e:
        log("ekstrakilder feilet:", type(e).__name__, e)
    # rydd cache: glem oversettelser som ikke er brukt på 7 dager
    cutoff = time.time() - 7 * 86400
    for k in [k for k, v in cache.items() if v.get("seen", 0) < cutoff]:
        del cache[k]
    save_json(CACHE_FILE, cache)
    save_json(DISC_FILE, discovered)
    for k in [k for k, v in search_cache.items() if time.time() - v["t"] > SEARCH_TTL]:
        del search_cache[k]
    save_json(SEARCH_FILE, search_cache)
    topbar = fetch_topbar(out, prev_meta.get("topbar", {}))
    save_json(os.path.join(DATA, "data.json"), {"updated": datetime.now(timezone.utc).isoformat(), "interval": INTERVAL, "duration": int(time.time() - t0), "topbar": topbar, "countries": out})
    log("ferdig på", int(time.time() - t0), "s:", len(sections) - len(reuse), "seksjoner hentet,", len(reuse), "gjenbrukt,", google_calls[0], "Google News-kall,", new_tr, "nye oversettelser,", new_desc, "nye ingresser oversatt,", sum(len(c["items"]) for c in out), "toppsaker,",
        sum(len(p["items"]) for c in out for p in c["papers"]), "kildesaker fra", len(out), "seksjoner")


# 📊 Bruk av nyhetssiden: nginx logger /nyheter/ping i LOGS/ping.log; her lages /data/usage.json (vist i bruk.html) hvert minutt.
# Dagstallene lagres også i /data/usage-days.json, så historikken overlever at ping.log kortes ned.
LOGS = os.environ.get("LOGS_DIR", "/logs")
_PING = re.compile(r'^(\S+) (\S+) "(.*)"$')
_GAPS = ((60, "under 1 min"), (600, "1–10 min"), (3600, "10–60 min"), (6 * 3600, "1–6 h"), (86400, "6–24 h"), (None, "over 24 h"))
_POS = ((1, "1"), (2, "2"), (3, "3"), (5, "4–5"), (10, "6–10"), (None, "11+"))
_SEC_NAMES, _HOSTS = {}, {}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _sec_names():
    if not _SEC_NAMES:
        try:
            with open(os.path.join(APP, "feeds.json")) as f:
                fj = json.load(f)
            for c in fj.get("countries", []) + fj.get("topics", []):
                _SEC_NAMES[c["code"]] = (c.get("flag", "") + " " + c.get("name", c["code"])).strip()
        except Exception:
            pass
    return _SEC_NAMES


def _host(ip):
    """Navn på enheten fra DNS (Pi-hole/OPNsense), slått opp én gang per IP."""
    if ip not in _HOSTS:
        try:
            import socket
            n = socket.gethostbyaddr(ip)[0]
            _HOSTS[ip] = "" if n == ip or n.replace(".", "").isdigit() or n.endswith(".arpa") else n.split(".")[0]  # uten navn i DNS: vis bare IP
        except Exception:
            _HOSTS[ip] = ""
    return _HOSTS[ip]


def _bucket(v, table):
    for lim, name in table:
        if lim is None or v < lim:
            return name


def _pct(v, p):
    if not v:
        return None
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p * len(v)))], 1)


def _read_ping():
    path = os.path.join(LOGS, "ping.log")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    if len(lines) > 40000:  # hold loggen liten: behold de nyeste 20 000 linjene (dagstallene ligger i usage-days.json)
        with open(path, "r+", encoding="utf-8") as f:
            f.truncate(0)
            f.write("\n".join(lines[-20000:]) + "\n")
        lines = lines[-20000:]
    ev = []
    for ln in lines:
        m = _PING.match(ln)
        if not m:
            continue
        try:
            t = datetime.fromisoformat(m.group(1)).astimezone()  # nginx logger i UTC; dagene telles i norsk tid (TZ i containeren)
        except ValueError:
            continue
        q = {k: v[0] for k, v in urllib.parse.parse_qs(m.group(3)).items()}
        if q.get("e"):
            ev.append((t, m.group(2), q))
    return ev


def write_usage():
    ev = _read_ping()
    if not ev:
        return
    num = lambda q, k: float(q.get(k) or 0)
    # mobil/PC per fane: pekeren (m=1 er berøring) eller skjermbredden; skjulte faner sender ofte w=0, så første kjente verdi gjelder
    skind = {}
    for _, _, q in ev:
        if q.get("s") not in skind and (q.get("m") in ("0", "1") or num(q, "w") > 0):
            skind[q.get("s")] = "mobile" if q.get("m") == "1" or (q.get("m") is None and num(q, "w") < 760) else "desktop"
    kind = lambda q: skind.get(q.get("s"), "desktop")
    now = datetime.now().astimezone()
    names = _sec_names()

    # --- per dag (hele loggen) ---
    days = {}
    for t, ip, q in ev:
        e = q["e"]
        d = days.setdefault(t.strftime("%Y-%m-%d"), {"visits": 0, "opens": 0, "reopen_after_sleep": 0, "returns": 0, "clicks": 0, "clicks_tr": 0, "visible_min": 0,
                                                    "loads_full": 0, "loads_same": 0, "load_ms_full": [], "version_reloads": 0,
                                                    "devices": set(), "sessions": set()})
        d["devices"].add(ip + " " + kind(q))
        d["sessions"].add(q.get("s", ""))
        if e == "open":
            d["opens"] += 1
            if q.get("disc") == "1" or q.get("nav") == "reload":
                d["reopen_after_sleep"] += 1
        elif e == "show":
            d["returns"] += 1
            d["visits"] += num(q, "away") >= 1800
        elif e == "hide":
            d["visible_min"] += num(q, "vis") / 60
        elif e == "click":
            d["clicks"] += 1
            d["clicks_tr"] += q.get("tr") == "1"
        elif e == "load":
            if q.get("r") == "same":
                d["loads_same"] += 1
            else:
                d["loads_full"] += 1
                d["load_ms_full"].append(num(q, "ms"))
        elif e == "vreload":
            d["version_reloads"] += 1
    for d in days.values():
        d["visits"] = max(0, d["visits"] + d["opens"] - d["version_reloads"])
    rows = {}
    for k, d in days.items():
        ms = d.pop("load_ms_full")
        rows[k] = {"day": k, **d, "devices": len(d["devices"]), "sessions": len(d["sessions"]), "visible_min": round(d["visible_min"]),
                   "load_ms_avg": round(sum(ms) / len(ms)) if ms else None, "load_ms_max": round(max(ms)) if ms else None}
    # slå sammen med lagret historikk; første dag i loggen kan være kuttet, så den lagrede raden vinner hvis den er større
    hpath = os.path.join(DATA, "usage-days.json")
    try:
        with open(hpath) as f:
            hist = json.load(f)
    except Exception:
        hist = {}
    first = ev[0][0].strftime("%Y-%m-%d")
    size = lambda r: r.get("opens", 0) + r.get("returns", 0) + r.get("clicks", 0)
    for k, r in rows.items():
        if not (k == first and k in hist and size(hist[k]) > size(r)):
            hist[k] = r
    hist = {k: hist[k] for k in sorted(hist)[-400:]}
    save_json(hpath, hist)
    out_days = [hist[k] for k in sorted(hist, reverse=True)]

    # --- siste 30 dager: tider, økter, klikk, oppdateringer ---
    w30 = [x for x in ev if (now - x[0]).total_seconds() < 30 * 86400]
    hours, wdays = [0] * 24, [0] * 7
    gaps = {name: 0 for _, name in _GAPS}
    sess, devs = {}, {}
    secs, paps, pos, kinds = {}, {}, {name: 0 for _, name in _POS}, {"top": 0, "paper": 0, "home": 0, "other": 0}
    loads = {}
    ms_full, ms_same = [], []
    VISIT_GAP = 1800  # tilbake etter over 30 min borte = nytt besøk (samme fane)
    vno = {}
    for t, ip, q in w30:
        e, tab = q["e"], q.get("s", "?")
        if e == "show" and num(q, "away") >= VISIT_GAP:
            vno[tab] = vno.get(tab, 0) + 1
        sid = tab + "#" + str(vno.get(tab, 0))
        s = sess.setdefault(sid, {"start": t, "end": t, "dev": ip, "kind": kind(q), "vis": 0, "clicks": 0, "returns": 0, "tr": 0,
                                  "first_click": None, "screens": 0.0})
        s["end"] = t
        dv = devs.setdefault(ip + " " + kind(q), {"ip": ip, "kind": kind(q), "sessions": set(), "clicks": 0, "visible_min": 0, "last": t})
        dv["sessions"].add(sid)
        dv["last"] = t
        if e in ("open", "show"):
            hours[t.hour] += 1
            wdays[t.weekday()] += 1
        if e == "show":
            s["returns"] += 1
            a = num(q, "away")
            if a >= 0:
                gaps[_bucket(a, _GAPS)] += 1
        elif e == "hide":
            s["vis"] += num(q, "vis")
            dv["visible_min"] += num(q, "vis") / 60
            s["screens"] = max(s["screens"], num(q, "scr"))
        elif e == "click":
            s["clicks"] += 1
            dv["clicks"] += 1
            s["tr"] += q.get("tr") == "1"
            if s["first_click"] is None:
                s["first_click"] = (t - s["start"]).total_seconds()
            if q.get("sec"):
                secs[q["sec"]] = secs.get(q["sec"], 0) + 1
            if q.get("pap"):
                pk = q["pap"] + " · " + names.get(q.get("sec"), q.get("sec", "")).split(" ", 1)[-1]
                paps[pk] = paps.get(pk, 0) + 1
            if q.get("pos"):
                pos[_bucket(num(q, "pos"), _POS)] += 1
            if q.get("k") in kinds:
                kinds[q["k"]] += 1
        elif e == "load":
            key = q.get("why", "?") + "|" + q.get("r", "?")
            loads[key] = loads.get(key, 0) + 1
            (ms_same if q.get("r") == "same" else ms_full).append(num(q, "ms"))

    sl = [s for s in sess.values() if s["vis"] >= 2 or s["clicks"]]  # bare besøk der siden faktisk ble sett (ikke bakgrunnsfaner)
    clicks_all = sum(s["clicks"] for s in sl)
    top = lambda dct, n: [{"name": k, "n": v} for k, v in sorted(dct.items(), key=lambda kv: -kv[1])[:n]]

    def period(days_back):
        cut = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() - (days_back - 1) * 86400
        p = [x for x in ev if x[0].timestamp() >= cut]
        # besøk = sider åpnet (minus automatisk ny versjon) + tilbake til fanen etter over 30 min
        return {"visits": max(0, sum(q["e"] == "open" for _, _, q in p) - sum(q["e"] == "vreload" for _, _, q in p))
                + sum(q["e"] == "show" and num(q, "away") >= 1800 for _, _, q in p),
                "opens": sum(q["e"] == "open" for _, _, q in p),
                "returns": sum(q["e"] == "show" for _, _, q in p),
                "clicks": sum(q["e"] == "click" for _, _, q in p),
                "visible_min": round(sum(num(q, "vis") for _, _, q in p if q["e"] == "hide") / 60),
                "devices": len({ip + " " + kind(q) for _, ip, q in p})}

    stats = {
        "totals": {"today": period(1), "7d": period(7), "30d": period(30)},
        "hours": hours,
        "weekdays": dict(zip(WEEKDAYS, wdays)),
        "gaps": gaps,
        "sessions": {
            "n": len(sl),
            "visible_median_s": _pct([s["vis"] for s in sl], .5),
            "visible_p90_s": _pct([s["vis"] for s in sl], .9),
            "clicks_median": _pct([s["clicks"] for s in sl], .5),
            "with_click_pct": round(100 * sum(s["clicks"] > 0 for s in sl) / len(sl)) if sl else None,
            "first_click_median_s": _pct([s["first_click"] for s in sl if s["first_click"] is not None], .5),
            "returns_median": _pct([s["returns"] for s in sl], .5),
            "screens_median": _pct([s["screens"] for s in sl if s["screens"]], .5),
            "mobile_pct": round(100 * sum(s["kind"] == "mobile" for s in sl) / len(sl)) if sl else None,
        },
        "recent_sessions": [{"start": s["start"].isoformat(timespec="seconds"), "end": s["end"].isoformat(timespec="seconds"),
                             "dev": s["dev"], "host": _host(s["dev"]), "kind": s["kind"], "vis": round(s["vis"]), "clicks": s["clicks"],
                             "tr": s["tr"], "returns": s["returns"], "screens": s["screens"] or None}
                            for s in sorted(sl, key=lambda s: s["end"], reverse=True)[:25]],
        "devices": [{"ip": d["ip"], "host": _host(d["ip"]), "kind": d["kind"], "sessions": sum(1 for k, x in sess.items() if k in d["sessions"] and (x["vis"] >= 2 or x["clicks"])), "clicks": d["clicks"],
                     "visible_min": round(d["visible_min"]), "last": d["last"].isoformat(timespec="seconds")}
                    for d in sorted(devs.values(), key=lambda d: d["last"], reverse=True)],
        "clicks": {
            "total": clicks_all,
            "translated_pct": round(100 * sum(s["tr"] for s in sl) / clicks_all) if clicks_all else None,
            "sections": [{"name": names.get(x["name"], x["name"]), "n": x["n"]} for x in top(secs, 15)],
            "papers": top(paps, 15),
            "positions": pos,
            "kinds": kinds,
        },
        "loads": {"counts": loads, "full_ms": {"p50": _pct(ms_full, .5), "p90": _pct(ms_full, .9), "max": round(max(ms_full)) if ms_full else None, "n": len(ms_full)},
                  "same_ms": {"p50": _pct(ms_same, .5), "n": len(ms_same)}},
    }
    recent = [{"t": t.isoformat(timespec="seconds"), "dev": ip, **{k: v for k, v in q.items()}} for t, ip, q in ev[-100:]][::-1]
    save_json(os.path.join(DATA, "usage.json"), {"updated": datetime.now(timezone.utc).isoformat(), "events": len(ev),
                                                "since": ev[0][0].isoformat(timespec="seconds"), "history_since": out_days[-1]["day"] if out_days else None,
                                                "days": out_days, "stats": stats, "gaps": gaps, "recent": recent})


def usage_loop():
    while True:
        try:
            write_usage()
        except Exception as e:
            log("bruk feilet:", type(e).__name__, e)
        time.sleep(60)


# 🌐 Åpne en sak oversatt: /nyheter/go?u=<lenke>&tl=en|no (nginx -> denne containeren, port 8080).
# Google News-lenker skjuler avisens adresse; den slås opp her bare for saken du klikker på (2 kall til Google, huskes i minnet),
# og så sendes du videre til Google Translate med hele artikkelen. Feiler oppslaget, får du den vanlige lenken.
import http.server
_gn_cache = {}


def gnews_real_url(link):
    gid = urllib.parse.urlparse(link).path.rstrip("/").split("/")[-1]
    if gid in _gn_cache:
        return _gn_cache[gid]
    # ikke i Google-køen (der er det 10 s mellom kall): dette er to kall per klikk, som når nettleseren selv åpner lenken
    with urllib.request.urlopen(urllib.request.Request("https://news.google.com/rss/articles/" + gid, headers={"User-Agent": UA}), timeout=15) as r:
        page = r.read().decode("utf-8", "replace")
    sg = re.search(r'data-n-a-sg="([^"]+)"', page).group(1)
    ts = re.search(r'data-n-a-ts="([^"]+)"', page).group(1)
    inner = f'["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,null,0],"{gid}",{ts},"{sg}"]'
    body = urllib.parse.urlencode({"f.req": json.dumps([[["Fbv4je", inner, None, "generic"]]])}).encode()
    req = urllib.request.Request("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=body,
                                 headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read().decode("utf-8", "replace")
    url = json.loads(json.loads(raw.split("\n\n")[1])[0][2])[1]
    if not url.startswith("http"):
        raise ValueError("ingen adresse")
    if len(_gn_cache) > 5000:
        _gn_cache.clear()
    _gn_cache[gid] = url
    return url


# 📖 Leservisning: /nyheter/read?u=<lenke>&tl=en|no. Serveren henter artikkelen, plukker ut avsnittene og oversetter dem
# (samme Google-tjeneste som overskriftene, fra hjemme-IP-en). Brukes på mobil, der Google Translate-siden ofte stopper
# med «uvanlig trafikk» (iCloud Private Relay deler adresser). Gir det ikke nok tekst, sendes du til Google Translate.
from html.parser import HTMLParser
_read_cache = {}


_CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")


class _Article(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "figure", "button", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth_skip = 0; self.in_p = 0; self.buf = []; self.paras = []; self.art = 0; self.art_paras = []
        self.title = ""; self.og = {}; self.in_title = False; self.h1 = ""; self.in_h1 = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("property", a.get("name", "")) in ("og:title", "og:site_name", "og:description", "og:image"):
            self.og[a.get("property", a.get("name"))] = a.get("content") or ""
        if tag in self.SKIP:
            self.depth_skip += 1
        elif tag == "article":
            self.art += 1
        elif (tag in ("p", "h2", "h3") or (tag == "li" and self.art)) and not self.depth_skip:  # punktlister bare inne i <article>
            self.in_p += 1; self.buf = [] if self.in_p == 1 else self.buf
        elif tag == "title":
            self.in_title = True
        elif tag == "h1":
            self.in_h1 = True

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.depth_skip = max(0, self.depth_skip - 1)
        elif tag == "article":
            self.art = max(0, self.art - 1)
        elif tag in ("p", "h2", "h3", "li") and self.in_p:
            self.in_p -= 1
            if not self.in_p:
                t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
                cjk = _CJK.search(t)  # kinesisk/japansk/koreansk: mye innhold per tegn
                if len(t) >= (12 if cjk else 25) if tag in ("h2", "h3") else len(t) >= (20 if cjk else 60):
                    item = ("h" if tag in ("h2", "h3") else "p", t)
                    self.paras.append(item)
                    if self.art:
                        self.art_paras.append(item)
        elif tag == "title":
            self.in_title = False
        elif tag == "h1":
            self.in_h1 = False

    def handle_data(self, d):
        if self.in_p and not self.depth_skip:
            self.buf.append(d)
        if self.in_title:
            self.title += d
        if self.in_h1 and not self.h1:
            self.h1 = d.strip()


def translate_many(texts, tl):
    out, batch, size = [], [], 0
    def flush():
        if not batch:
            return
        body = urllib.parse.urlencode([("q", t) for t in batch]).encode()
        req = urllib.request.Request(f"https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl={tl}", data=body, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            res = json.loads(r.read())
        for x in res:
            out.append(x if isinstance(x, str) else x[0])
    for t in texts:
        if size + len(t) > 4000 and batch:
            flush(); batch, size = [], 0
        batch.append(t); size += len(t)
    flush()
    return out


def read_page(link, tl):
    key = (link, tl)
    hit = _read_cache.get(key)
    if hit and time.time() - hit[0] < 86400:
        return hit[1]
    if urllib.parse.urlparse(link).netloc == "news.google.com":
        link = gnews_real_url(link)
    req = urllib.request.Request(link, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36", "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read(3_000_000)
        cs = r.headers.get_content_charset() or (re.search(rb'charset=["\']?([\w-]+)', raw[:3000]) or [None, b"utf-8"])[1].decode()
        final = r.geturl()
    page = raw.decode(cs, "replace")
    p = _Article(); p.feed(page)
    paras = p.art_paras if sum(len(t) for _, t in p.art_paras) > 600 else p.paras
    seen, body = set(), []
    for kind, t in paras:
        if t not in seen and not re.search(r"(?i)cookie|javascript|abonn|subscribe|newsletter|©|copyright", t[:120]):
            seen.add(t); body.append((kind, t))
    body = body[:80]
    title = p.og.get("og:title") or p.h1 or p.title.strip()
    if sum(len(t) * (3 if _CJK.search(t) else 1) for _, t in body) < 400:
        raise ValueError(f"for lite tekst ({len(body)} avsnitt)")
    tr = translate_many([title] + [t for _, t in body], tl)
    res = {"link": final, "site": p.og.get("og:site_name") or urllib.parse.urlparse(final).netloc, "title": tr[0],
           "orig_title": title, "image": p.og.get("og:image", ""), "body": [(k, tr[i + 1] if i + 1 < len(tr) else t) for i, (k, t) in enumerate(body)]}
    if len(_read_cache) > 300:
        _read_cache.clear()
    _read_cache[key] = (time.time(), res)
    return res


def reader_html(a, tl):
    e = html.escape
    gt = f"https://translate.google.com/translate?sl=auto&tl={tl}&hl={tl}&u=" + urllib.parse.quote(a["link"], safe="")
    paras = "\n".join(f"<h2>{e(t)}</h2>" if k == "h" else f"<p>{e(t)}</p>" for k, t in a["body"])
    img = f'<img src="{e(a["image"])}" alt="" loading="lazy" referrerpolicy="no-referrer">' if a["image"].startswith("https://") else ""
    lab = ("Maskinoversatt fra originalen" if tl == "no" else "Machine-translated from the original")
    return f"""<!doctype html><html lang="{tl}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(a["title"])}</title><style>
:root{{color-scheme:dark}}html,body{{margin:0;background:#0f1115;color:#e6e8ef;font:17px/1.55 -apple-system,system-ui,"Segoe UI",sans-serif}}
main{{max-width:720px;margin:0 auto;padding:16px 18px 60px}}h1{{font-size:24px;line-height:1.25;margin:6px 0 10px}}h2{{font-size:19px;margin:22px 0 6px}}
.src{{color:#878fa3;font-size:14px}}a{{color:#7dcfff}}img{{max-width:100%;border-radius:8px;margin:8px 0}}p{{margin:0 0 14px}}
.links{{border-top:1px solid #252a35;margin-top:24px;padding-top:12px;font-size:15px;display:flex;gap:16px;flex-wrap:wrap}}.orig{{color:#878fa3;font-size:14px;font-style:italic}}
</style></head><body><main>
<div class="src">📖 {e(a["site"])} · {lab}</div>
<h1>{e(a["title"])}</h1><div class="orig">{e(a["orig_title"])}</div>{img}
{paras}
<div class="links"><a href="{e(a["link"])}">Original article</a><a href="{e(gt)}">Google Translate version</a></div>
</main></body></html>"""


class GoHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if urllib.parse.urlparse(self.path).path.endswith("/read"):
            return self.read(q)
        link, tl = (q.get("u") or [""])[0], (q.get("tl") or ["en"])[0]
        if not link.startswith("http") or tl not in ("en", "no"):
            self.send_response(400); self.end_headers(); return
        dest = link
        try:
            if urllib.parse.urlparse(link).netloc == "news.google.com":
                link = gnews_real_url(link)
            dest = f"https://translate.google.com/translate?sl=auto&tl={tl}&hl={tl}&u=" + urllib.parse.quote(link, safe="")
        except Exception as e:
            log("go: fant ikke adressen bak Google News-lenken:", type(e).__name__, str(e)[:80])
        self.send_response(302)
        self.send_header("Location", dest)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def read(self, q):
        link, tl = (q.get("u") or [""])[0], (q.get("tl") or ["en"])[0]
        if not link.startswith("http") or tl not in ("en", "no"):
            self.send_response(400); self.end_headers(); return
        try:
            out = reader_html(read_page(link, tl), tl).encode()
        except Exception as e:
            log("read: leservisning feilet, sender til Google Translate:", type(e).__name__, str(e)[:100], link[:80])
            try:
                if urllib.parse.urlparse(link).netloc == "news.google.com":
                    link = gnews_real_url(link)
            except Exception:
                pass
            # ikke rett til Google Translate: på iPhone (iCloud Private Relay) stopper den ofte med «uvanlig trafikk»
            e_ = html.escape
            gt = f"https://translate.google.com/translate?sl=auto&tl={tl}&hl={tl}&u=" + urllib.parse.quote(link, safe="")
            out = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Could not translate</title>
<style>:root{{color-scheme:dark}}body{{margin:0;background:#0f1115;color:#e6e8ef;font:17px/1.5 -apple-system,system-ui,sans-serif}}main{{max-width:620px;margin:0 auto;padding:24px 18px}}
a{{display:block;margin:14px 0;padding:12px 14px;border:1px solid #252a35;border-radius:10px;color:#7dcfff;text-decoration:none}}p{{color:#878fa3}}</style></head><body><main>
<h1 style="font-size:20px">📖 The article text could not be fetched</h1>
<p>The site blocks it, needs JavaScript or is behind a paywall ({e_(urllib.parse.urlparse(link).netloc)}).</p>
<a href="{e_(link)}">Open the original<br><small style="color:#878fa3">In Safari: aA → Translate to get it translated</small></a>
<a href="{e_(gt)}">Try Google Translate</a></main></body></html>""".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "private, max-age=3600")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


def go_server():
    http.server.ThreadingHTTPServer(("0.0.0.0", 8080), GoHandler).serve_forever()


def main():
    os.makedirs(DATA, exist_ok=True)
    load_cache()
    threading.Thread(target=go_server, daemon=True).start()
    threading.Thread(target=usage_loop, daemon=True).start()
    while True:
        try:
            run_once()
        except Exception as e:
            log("runde feilet:", type(e).__name__, e)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
