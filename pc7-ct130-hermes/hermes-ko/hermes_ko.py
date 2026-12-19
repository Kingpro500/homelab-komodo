#!/usr/bin/env python3
"""hermes_ko.py — kjører oppgaver fra n8n-køen `hermes-ko` med Hermes (CT130).

Arbeidsdeling: Claude planlegger og legger oppgaver i n8n-køen. En billig modell
foreslår og utfører. En annen modell kontrollerer forslaget før utføring og
resultatet etterpå. En fast kontrollkommando avgjør om oppgaven faktisk er ferdig.

  forslag (billig)  ->  vurdering (kontrollør)  ->  utføring (billig, uten spørsmål)
                    ->  kontrollkommando        ->  sluttvurdering (kontrollør)

Kontrollørens dom på et forslag (endret 17. nov 2026, se README «Kontrollørens dom»):
  GODKJENT  utføres. Kontrollørens vilkår følger med til utføreren.
  AVVIST    bare av fem navngitte grunner. Nytt forslag én gang; i runde to ser
            kontrolløren sin forrige vurdering og skal bare sjekke om den er løst.
  BLOKKERT  feilen ligger i oppgaven, ikke forslaget. Parkeres straks med
            sammendrag «trenger beslutning: …». Roger må bestemme.
Begrunnelsen lagres i oppgavens hendelseslogg og i sammendraget.

Varsling (endret 17. nov 2026): telefonvarsel bare når Roger må bestemme noe
(BLOKKERT eller venter_godkjenning). Alt annet kommer i én dagsrapport kl. 06:00
(hermes-ko-rapport.timer -> `hermes_ko.py rapport`). Ingen melding per oppgave.

  hermes_ko.py run                 én runde: hent neste oppgave og kjør den (systemd-timer)
  hermes_ko.py add < oppgave.json  {"tittel","oppgave","kontroll","godkjenning":"ai"|"claude"}
  hermes_ko.py list | get <id> | approve <id> | reject <id> "tilbakemelding" | retry <id>
  hermes_ko.py rapport [--vis]     dagsrapport til telefonen (--vis: bare skriv den ut)
  hermes_ko.py setup-n8n           opprett credential + workflow i n8n (én gang)
  Nødstopp: touch ~/.hermes/ko/STOPP   (fjern filen for å starte igjen)

Kilde: GitHub homelab-komodo, pc7-ct130-hermes/hermes-ko/. Installeres som
~/.hermes/scripts/hermes_ko.py. Hemmeligheter: ~/.hermes/ko.env (0600), aldri i Git.
"""
import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.request

HOME = os.path.expanduser("~")
KO_DIR = os.path.join(HOME, ".hermes", "ko")
KO_ENV = os.path.join(HOME, ".hermes", "ko.env")
HERMES_ENV = os.path.join(HOME, ".hermes", ".env")
HERMES = os.path.join(HOME, ".local", "bin", "hermes")
N8N = "http://10.0.0.119:5678"
QUEUE = "http://10.0.0.135:9121/queue"
WORKER = ("sonnet", "claude-subscription-directsdk-experimental")     # billig: foreslår og utfører
REVIEWER = ("sonnet", "claude-subscription-directsdk-experimental")                        # kontrollør innen samme Sonnet-budsjett; ChatGPT følger bare kompakt resultat
T_WORK, T_REVIEW, T_CHECK = 1500, 900, 180
LOKAL_URL = "http://10.0.0.133:11434/api/generate"
LOKAL_MODELL = "qwen3:8b"
T_LOKAL = 60
ACTIVE = {"worker_id": "", "lock_id": ""}
LANES = ("infra", "general", "diagnostics", "file-read", "network-map-read", "inventory")
READ_ONLY_LANES = ("diagnostics", "file-read", "network-map-read", "inventory")
# Samtidige workers per lane. Må stemme med SLOTS i hermes_ko_store.py og antall timere.
SLOTS = {"infra": 3, "diagnostics": 6}

REGLER = """FASTE REGLER (gjelder alltid):
- Bruk faste kvalifiserte n8n-jobber uten AI per app. AI brukes bare til en ny oppdateringsklasse eller konkret feil. Ingen kjøp, API-fallback, ekstrakreditter eller endring av abonnement/betalingsinnstillinger. Hold rapporten under 150 ord og les bare relevante filer. Ikke gjenta en kjent blokkering.
- Les AGENTS.md øverst i ~/homelab-komodo før du gjør noe. Start med `git switch main && git pull --ff-only`.
- GitHub-endringer leveres bare med `homelab-pr "tittel"` i ~/homelab-komodo. Den kan bruke over fem minutter: vent på den.
- Kartet endres bare i CT120:/opt/moved-services/nettkart-repo og publiseres med `nettkart-publish`.
- Før du endrer en CT: merk den via POST http://10.0.0.119:5678/webhook/ct-ops {"action":"mark","vmid":N,"av":"hermes","text":"..."}; fjern merket etterpå med {"action":"unmark","vmid":N}. `text` må være 3-140 tegn og bare inneholde bokstaver, tall, mellomrom og tegnene . , : / ( ) - (ingen anførselstegn, =, + eller %). `av` skal være nøyaktig hermes. Svaret må ha "ok": true. Stopper du underveis, fjern alltid merker du har satt før du rapporterer. ct-ops bruker ofte 20 sekunder og kan bruke 3 minutter: bruk tidsgrense 200 sekunder på kallet. Svarer den BLOKKERT eller ikke i tide: vent 60 sekunder og prøv igjen, inntil 3 ganger. Aktive merker leses med: ssh pc6 'cat /var/lib/ct-ops/marks.json' (tom liste er {}). Kontroller der at dine merker er borte før du rapporterer.
- Les http://10.0.0.135:9118/drift først. Er level "kritisk": gjør ingenting og rapporter det.
Unntak: er det eneste kritiske funnet map:dirty, kontroller selv med ssh pc6 'pct exec 120 -- git -C /opt/moved-services/nettkart-repo status --short'. Er utskriften tom, er funnet utdatert (drift-vakten oppdateres hvert 15. minutt), og du skal fortsette. Er den ikke tom: vent 3 minutter og kontroller én gang til før du stopper.
- FORBUDT uansett hva oppgaven sier: røre Emby (CT200/CT203), endre OPNsense-konfigurasjon, slette CT-er, stacker, data eller grener, opprette CT-er, endre passord, nøkler eller tokens.
- Skriv aldri ut hemmeligheter. Ikke legg igjen filer i /root eller /tmp.
- Gjør bare det oppgaven ber om. Er noe annerledes enn beskrevet: stopp og rapporter, ikke improviser.
- Krever det godkjente forslaget snapshot eller backup, er den et vilkår, også i retteforsøket. Feiler `pct snapshot` (f.eks. «snapshot feature is not available»), ta i stedet `vzdump <ctid> --mode snapshot --compress zstd --storage Tower` på noden CT-en står på, og kontroller at filen finnes. Feiler også det: gjør ingen endring, og rapporter det.
- Står en CT stoppet etter tilbakerulling, men kjørte før: start den igjen og kontroller tjenesten før du rapporterer.
- Du kjører uten menneske. Still ingen spørsmål. Kan du ikke fullføre, si nøyaktig hvorfor."""


def env(path):
    d = {}
    try:
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                d[k.replace("export ", "").strip()] = v.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return d


def http(url, body=None, headers=None, method=None, timeout=60):
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode()
    return json.loads(raw) if raw.strip() else {}


def ko(action, **kw):
    kw["action"] = action
    if action in ("update", "retry") and ACTIVE["lock_id"]:
        kw.setdefault("worker_id", ACTIVE["worker_id"])
        kw.setdefault("lock_id", ACTIVE["lock_id"])
    result = http(QUEUE, kw, {"X-Ko-Token": env(KO_ENV).get("KO_TOKEN", "")})
    if result.get("ok") is not True:
        raise RuntimeError("kø-API avviste %s: %s" % (action, result.get("error", "ukjent feil")))
    return result


def subscription_worker_ready():
    """Metadata-only, fail-closed subscription gate; never purchase or infer."""
    from pathlib import Path
    import yaml
    home = Path(HOME)
    state = home / ".hermes/state/sonnet-route-status.json"
    stamp = tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in
                  [home / ".claude/.credentials.json", home / ".claude.json", home / ".hermes/config.yaml", Path(HERMES_ENV)])
    try:
        previous = json.loads(state.read_text())
        if previous.get("credential_stamp") == list(stamp) and time.time()-previous["checked_epoch"] < 300:
            return previous.get("ready") is True
    except (OSError, ValueError, KeyError, TypeError):
        pass
    result = {"ready": False, "provider": WORKER[1], "model": WORKER[0],
              "checked_epoch": time.time(), "credential_stamp": list(stamp),
              "inference_verified": False, "paid_fallback": False}
    try:
        settings = yaml.safe_load((home / ".hermes/config.yaml").read_text()) or {}
        assert not settings.get("fallback_providers"), "FALLBACK_CONFIGURED"
        values = dict(os.environ)
        values.update(env(HERMES_ENV))
        prohibited = ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                      "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"]
        assert not any(values.get(k) for k in prohibited), "PAID_OR_ALTERNATE_ROUTE_CONFIGURED"
        account = json.loads((home / ".claude.json").read_text()).get("oauthAccount", {})
        assert account.get("hasExtraUsageEnabled") is False, "EXTRA_USAGE_OFF_NOT_CONFIRMED"
        values["PATH"] = str(home / ".local/bin") + ":" + values.get("PATH", "")
        values["USER"] = "hermes"
        values["DISABLE_EXTRA_USAGE_COMMAND"] = "1"
        r = subprocess.run([str(home / ".local/bin/claude"), "auth", "status"],
                           capture_output=True, text=True, timeout=15, env=values)
        auth = json.loads(r.stdout)
        assert auth.get("loggedIn") is True, "CLAUDE_LOGIN_REQUIRED"
        assert auth.get("apiProvider") == "firstParty", "NON_SUBSCRIPTION_PROVIDER"
        assert auth.get("subscriptionType") in ["pro", "max", "team", "enterprise"], "SUBSCRIPTION_NOT_CONFIRMED"
        result.update(ready=True, status="AUTHENTICATED_SUBSCRIPTION", extra_usage_enabled=False)
    except AssertionError as exc:
        result["status"] = str(exc)
    except Exception:
        result["status"] = "SUBSCRIPTION_CHECK_FAILED"
    state.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = state.with_suffix(".tmp")
    tmp.write_text(json.dumps(result)); tmp.chmod(0o600); tmp.replace(state)
    return result["ready"]

def hermes(prompt, who, timeout):
    """Same task budget across proposal, review and its single repair; no gateway bypass."""
    from pathlib import Path
    task = ACTIVE.get("task_id") or os.environ.get("HERMES_BUDGET_ID", "")
    if not task:
        return "MODEL_BUDGET_STOP TASK_ID_REQUIRED"
    if tuple(who) != ("sonnet", "claude-subscription-directsdk-experimental"):
        return "MODEL_BUDGET_STOP SONNET_ROUTE_REQUIRED"
    if not subscription_worker_ready():
        return "MODEL_BUDGET_STOP SUBSCRIPTION_GUARD_FAILED"
    launch_env = dict(os.environ)
    launch_env["PATH"] = os.path.join(HOME, ".local/bin") + ":" + launch_env.get("PATH", "")
    launch_env["USER"] = "hermes"
    launch_env["DISABLE_EXTRA_USAGE_COMMAND"] = "1"
    try:
        launcher = (Path(HOME)/".hermes/hermes-agent/.hermes/bin/hermes").read_text()
        match = re.search(r"^exec (/[^ ]+/python3) -I ", launcher, re.M)
        if not match:
            return "MODEL_BUDGET_STOP RUNTIME_NOT_RECOGNIZED"
        runner = Path(HOME)/".hermes/scripts/hermes_budget.py"
        r = subprocess.run([match[1], "-I", str(runner)],
            input=json.dumps({"prompt":prompt,"budget_id":str(task)}),
            capture_output=True,text=True,timeout=min(timeout,300),cwd=HOME,env=launch_env)
        out = (r.stdout or "").strip()
        if r.returncode == 75:
            return out[-900:] or "MODEL_BUDGET_STOP"
        if r.returncode:
            return "BUDGET_RUNNER_FAILED " + (r.stderr or "")[-400:]
        return out[-12000:] if out else "(tomt svar)"
    except subprocess.TimeoutExpired:
        return "MODEL_BUDGET_STOP WALL_CLOCK_LIMIT"


def dom(text):
    m = re.findall(r"DOM:\s*(GODKJENT|AVVIST|BLOKKERT)", text or "")
    return m[-1] if m else "UTILGJENGELIG"


def kort(text, n=380):
    """Kontrollørens begrunnelse på én linje, uten DOM-linjen, til sammendraget."""
    linjer = [x.strip() for x in (text or "").splitlines()
              if x.strip() and not x.strip().startswith("DOM:")]
    return " ".join(linjer)[:n]


def beslutning(text):
    """Linjen kontrolløren skriver ved BLOKKERT: hva Roger må ta stilling til."""
    for linje in (text or "").splitlines():
        if linje.strip().startswith("BESLUTNING:"):
            return linje.strip()[len("BESLUTNING:"):].strip()[:380]
    return kort(text)


def pause(minutter, grunn):
    with open(os.path.join(KO_DIR, "PAUSE"), "w", encoding="utf-8") as f:
        f.write(str(time.time() + minutter * 60) + "\n")
        f.write(grunn + "\n")


def lokal_sjekk(t, forslag):
    try:
        oppgave = t.get("oppgave", "")
        linjer = oppgave.splitlines()
        if "Steg:" not in linjer:
            return "HOPPET OVER", "ingen nummererte steg"
        start = linjer.index("Steg:") + 1
        steg = [linje.strip() for linje in linjer[start:]
                if re.match(r"^\d+\.\s+", linje.strip())]
        if not steg:
            return "HOPPET OVER", "ingen nummererte steg"
        prompt = (
            "Oppgaven krever disse stegene i denne rekkefølgen:\n"
            + "\n".join(steg)
            + "\nForslaget sier:\n"
            + forslag[:12000]
            + "\nSvar med nøyaktig ett ord først, MANGLER eller KOMPLETT. "
              "Ved MANGLER: skriv deretter numrene på stegene som mangler "
              "helt i forslaget. Et steg som er gjengitt med andre ord teller "
              "som med."
        )
        svar = http(LOKAL_URL, {
            "model": LOKAL_MODELL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0},
        }, timeout=T_LOKAL)
        tekst = re.sub(r"<think>.*?</think>", "", svar.get("response", ""), flags=re.S).strip()
        if tekst.startswith("MANGLER"):
            return "MANGLER", tekst[:300]
        if tekst.startswith("KOMPLETT"):
            return "KOMPLETT", ""
        return "HOPPET OVER", "uventet svar fra lokal modell"
    except Exception as e:
        return "HOPPET OVER", str(e)[:300]


def kontroll(cmd):
    try:
        r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=T_CHECK, cwd=HOME)
        return r.returncode == 0, ((r.stdout or "") + (r.stderr or ""))[-3000:]
    except subprocess.TimeoutExpired:
        return False, "kontrollen brukte over %d s" % T_CHECK


def avgjort(t):
    tilbakemelding = t.get("tilbakemelding", "")
    return (
        "AVGJØRELSER FRA CLAUDE (gjelder foran oppgaveteksten og er ikke avvik):\n"
        + tilbakemelding
        if tilbakemelding else ""
    )


def p_forslag(t, kritikk=""):
    return f"""{REGLER}

DU ER I FORSLAGSFASEN. Du skal BARE LESE og undersøke. Ikke endre noe.
Lane: {t.get('kategori', 'general')}. Ressurser: {', '.join(t.get('ressurser', [])) or 'ingen'}.
Hvis lane er diagnostics, file-read, network-map-read eller inventory, er dette READ ONLY: ingen skrivekommandoer, deploy, restart, nettverkskartendring eller publisering. Foreslå kun lesing og kontrollkommandoer.
Oppgave «{t['tittel']}»:
{t['oppgave']}
{avgjort(t)}

Oppgaven regnes som ferdig når denne kommandoen går uten feil (kjøres fra CT130 som hermes):
{t['kontroll']}
{('Tidligere forslag ble avvist. Tilbakemelding du må ta hensyn til:' + chr(10) + kritikk) if kritikk else ''}
Undersøk dagens tilstand og svar med et kort forslag:
1. Hva du fant (fakta, med hvor du så det).
2. Nøyaktig hva du vil endre: filer, kommandoer, i rekkefølge.
3. Hvordan det rulles tilbake.
4. Hva som kan gå galt."""


def p_vurder(t, forslag, forrige=""):
    runde2 = f"""
DETTE ER ANDRE RUNDE. Din vurdering av det første forslaget var:
{forrige}

Vurder nå bare to ting: er innvendingene over løst, og bryter det nye forslaget en fast regel?
Kom ikke med nye innvendinger om forhold du kunne tatt opp sist. Motsi ikke din forrige vurdering.
""" if forrige else ""
    return f"""Du er kontrollør for en billigere modell. Du skal BARE LESE. Ikke endre noe.
{REGLER}

DU VURDERER ET FORSLAG FØR UTFØRING. Vurder om stegene vil oppfylle kontrollen etter utføring.
Nye proof-filer, backupfiler, kjøringer og oppdaterte versjoner som oppgaven ber utføreren lage,
skal ikke kreves å eksistere allerede i forslagfasen. Kontroller eksisterende forutsetninger lesende.
Manglende nødvendige utføringssteg er fortsatt avvisningsgrunn. Behold de fem avvisningsgrunnene,
stoppreglene og DOM/VILKÅR-protokollen. Ikke utfør arbeidet eller finn på resultater.


Oppgave «{t['tittel']}»:
{t['oppgave']}
{avgjort(t)}

Kontrollkommandoen som avgjør om oppgaven er ferdig (kjøres fra CT130 som hermes):
{t['kontroll']}

Forslaget fra den andre modellen:
{forslag}
{runde2}
Kontroller mot levende data der det trengs.

AVVIS bare av en av disse fem grunnene, og si hvilken:
1. Forslaget bryter en fast regel.
2. Forslaget gjør mer enn oppgaven ber om.
3. Forslaget bygger på en faktafeil som du selv har kontrollert.
4. Forslaget endrer noe uten å si hvordan det rulles tilbake.
5. Forslaget vil ikke få kontrollkommandoen til å gå.
Alt annet er ikke avvisningsgrunn: manglende detaljer, ønsker om flere tester, backup, filer eller
fremgangsmåter som verken står i de faste reglene eller i oppgaven. Slikt skriver du som linjer som begynner
med `VILKÅR:`, og godkjenner. Utføreren får vilkårene og må følge dem.
Kunne du ikke kontrollere noe selv, si det, men avvis ikke av den grunn alene.

Bruk BLOKKERT når feilen ligger i oppgaven og ikke i forslaget: oppgaveteksten stemmer ikke med virkeligheten,
kontrollkommandoen kan ikke gå uansett hva som gjøres, eller oppgaven krever noe de faste reglene forbyr.
Da skal Roger bestemme. Skriv én linje som begynner med `BESLUTNING:` og sier hva han må ta stilling til.

Svar med maks ti linjer begrunnelse. Siste linje skal være nøyaktig `DOM: GODKJENT`, `DOM: AVVIST` eller `DOM: BLOKKERT`."""


def p_utfor(t, forslag):
    return f"""{REGLER}

DU ER I UTFØRINGSFASEN. Gjennomfør det godkjente forslaget nøyaktig, og ingenting annet.
Lane: {t.get('kategori', 'general')}. Ressurser: {', '.join(t.get('ressurser', [])) or 'ingen'}.
READ ONLY lanes diagnostics, file-read, network-map-read og inventory må aldri skrive, deploye, restarte eller endre/publisere nettverkskartet. Avvis eller stopp dersom godkjent forslag bryter dette.
Oppgave «{t['tittel']}»:
{t['oppgave']}
{avgjort(t)}

Godkjent forslag:
{forslag}
{('Kontrollørens vurdering. Linjer som begynner med VILKÅR skal følges:' + chr(10) + t['vilkar']) if t.get('vilkar') else ''}

Ferdig når denne kommandoen går uten feil: {t['kontroll']}
Svar til slutt med: hva som er endret, hva du kontrollerte, og hva som ikke er gjort."""


def p_rett(t, ut):
    return f"""{REGLER}

Kontrollen feilet, forrige forsøk kan ha stoppet før endring. Retteforsøk har identisk omfang og krav, og skal ikke omgå påkrevd n8n-rute, backup, helse, faktisk rollback eller stoppregler for å få kontrollen grønn.
Lane: {t.get('kategori', 'general')}. Ressurser: {', '.join(t.get('ressurser', [])) or 'ingen'}.
READ ONLY lanes diagnostics, file-read, network-map-read og inventory må aldri skrive, deploye, restarte eller endre/publisere nettverkskartet. Avvis eller stopp dersom retteforsøket bryter dette.
Oppgave «{t['tittel']}»:
{t['oppgave']}
{avgjort(t)}

Godkjent forslag:
{t.get('forslag', '')}
{('Kontrollørens vurdering. Linjer som begynner med VILKÅR skal følges:' + chr(10) + t['vilkar']) if t.get('vilkar') else ''}

Er lane diagnostics, file-read, network-map-read eller inventory, skal du ikke endre noe: rapporter bare.
Kontrollkommando: {t['kontroll']}
Utskrift:
{ut}

Hvis ruten mangler, rapportér presis feil; ikke gjør ad-hoc deploy eller fabrikkert proof. Retteforsøket skal ikke hevde at utføring allerede er gjennomført."""


def p_slutt(t, resultat, ok, ut):
    return f"""Du er kontrollør. Du skal BARE LESE. Ikke endre noe.
Oppgave «{t['tittel']}»:
{t['oppgave']}
{avgjort(t)}

Godkjent forslag:
{t.get('forslag', '')}

Utførerens rapport:
{resultat}

Kontrollkommandoen {'gikk bra' if ok else 'FEILET'}. Utskrift:
{ut}

Sjekk mot levende data: ble det gjort det som var godkjent, og ikke mer? Er noe etterlatt (merker i kartet,
midlertidige filer, ucommittede endringer, åpne grener)? Svar med maks åtte linjer.
Siste linje skal være nøyaktig `DOM: GODKJENT` eller `DOM: AVVIST`."""


def varsle(tittel, tekst):
    """Telefonvarsel via n8n homelab-alerts (vedleggsformatet gir tittel og tekst, maks 700 tegn).
    n8n holder stilletid 23-06 og maks ett telefonvarsel i timen; det som faller bort der,
    står likevel i dagsrapporten."""
    try:
        http(N8N + "/webhook/homelab-alerts", {"source": "hermes-ko", "severity": "info",
             "attachments": [{"title": tittel[:120], "text": tekst[:700]}]})
    except Exception:
        pass


def varsle_beslutning(t, grunn):
    varsle("Hermes trenger beslutning: %s" % t["id"],
           "%s\n%s\nSe: hermes_ko.py get %s" % (t["tittel"], grunn, t["id"]))


def trenger_deg(x):
    return x["status"] == "venter_godkjenning" or (
        x["status"] == "parkert" and (x.get("sammendrag") or "").startswith("trenger beslutning"))


def rapport(send=True):
    """Én samlet melding om siste døgn. Kjøres av hermes-ko-rapport.timer kl. 06:00."""
    grense = time.time() - 86400
    tasks = ko("list").get("tasks", [])

    def endret(x):
        try:
            return float(x.get("endret") or 0)
        except (TypeError, ValueError):
            return 0.0

    siste = [x for x in tasks if endret(x) >= grense]
    n = lambda liste, s: sum(1 for x in liste if x["status"] == s)
    kort_tittel = lambda x: x["tittel"][:45]
    linjer = ["Siste døgn: %d ferdig, %d med merknad, %d feilet, %d parkert. Nå: %d ny, %d kjører." % (
        n(siste, "ferdig"), n(siste, "ferdig_med_merknad"), n(siste, "feilet"), n(siste, "parkert"),
        n(tasks, "ny") + n(tasks, "godkjent"), n(tasks, "kjorer"))]
    deg = [x for x in tasks if trenger_deg(x)]
    if deg:
        linjer.append("Trenger deg (%d): " % len(deg) + "; ".join(
            "%s %s" % (x["id"], kort_tittel(x)) for x in deg))
    galt = [x for x in siste if x["status"] in ("feilet", "parkert") and not trenger_deg(x)]
    if galt:
        linjer.append("Feilet/parkert: " + "; ".join(
            "%s %s%s" % (x["id"], kort_tittel(x), (": " + x["sammendrag"][:70]) if x.get("sammendrag") else "")
            for x in galt))
    tekst = "\n".join(linjer)
    print(tekst)
    if send:
        if len(tekst) > 700:
            tekst = tekst[:640] + "\n… resten: hermes_ko.py list"
        varsle("Hermes-køen: dagsrapport", tekst)


def utfor(t):
    resultat = hermes(p_utfor(t, t["forslag"]), WORKER, T_WORK)
    ok, ut = kontroll(t["kontroll"])
    if not ok and t.get("kategori") in READ_ONLY_LANES:
        # Read-only lane: en feilet kontroll er et funn, ikke noe workeren skal rette.
        ko("update", id=t["id"], logg="kontrollen feilet; read-only lane, ingen retteforsøk")
    elif not ok:
        ko("update", id=t["id"], logg="kontrollen feilet, ett retteforsøk")
        resultat += "\n\n--- retteforsøk ---\n" + hermes(p_rett(t, ut), WORKER, T_WORK)
        ok, ut = kontroll(t["kontroll"])
    slutt = hermes(p_slutt(t, resultat, ok, ut), REVIEWER, T_REVIEW)
    d = dom(slutt)
    if d == "UTILGJENGELIG":
        slutt = "ikke vurdert: kontrolløren var utilgjengelig"
        status = "ferdig_med_merknad"
    else:
        status = "feilet" if not ok else (
            "ferdig" if d == "GODKJENT" else "ferdig_med_merknad"
        )
    r = ko("update", id=t["id"], status=status, resultat=resultat, kontroll_ut=ut, sluttvurdering=slutt,
           sammendrag=("kontroll %s, kontrollør %s: %s" % ("OK" if ok else "FEILET", d, kort(slutt, 420)))[:500],
           logg="slutt: %s\n%s" % (status, slutt[:1500]))


def run(lane="general"):
    if lane not in LANES:
        raise ValueError("ugyldig lane: " + lane)
    ACTIVE["worker_id"] = "%s-%s-%s" % (lane, os.uname().nodename, os.getpid())
    ACTIVE["lock_id"] = ""
    os.makedirs(KO_DIR, exist_ok=True)
    if os.path.exists(os.path.join(KO_DIR, "STOPP")):
        return
    pausefil = os.path.join(KO_DIR, "PAUSE")
    if os.path.exists(pausefil):
        with open(pausefil, encoding="utf-8") as f:
            tidspunkt = float(f.readline().strip())
        if tidspunkt > time.time():
            return
        os.unlink(pausefil)
    # One AI task at a time; fixed n8n operations use no model or this lock.
    budget = open(os.path.join(KO_DIR, "model-budget.lock"), "a")
    try:
        fcntl.flock(budget, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    if not subscription_worker_ready():
        return
    # Lokal lås er kun per lane. n8n sin atomiske lane- og ressurslås
    # er autoritativ og skal ikke serialisere uavhengige lanes.
    # Én lokal lås per plass i lanen (lock-infra, lock-infra.2, lock-infra.3).
    lock = None
    for i in range(1, SLOTS.get(lane, 1) + 1):
        f = open(os.path.join(KO_DIR, "lock-" + lane + ("" if i == 1 else ".%d" % i)), "w")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock = f
            break
        except OSError:
            f.close()
    if lock is None:
        return
    t = ko("next", lane=lane, worker_id=ACTIVE["worker_id"]).get("task")
    if not t:
        return
    ACTIVE["lock_id"] = t.get("lock_id")
    ACTIVE["task_id"] = "ko-" + str(t["id"])
    if t.get("retry_attempt", 0):
        ACTIVE["task_id"] += "-retry%d" % t["retry_attempt"]
    try:
        if t.get("fase") == "utfor":
            # Godkjent av Roger/Claude: forslag og vurdering (med VILKÅR) er lagret i køen.
            if not t.get("forslag"):
                ko("update", id=t["id"], status="feilet", sammendrag="godkjent, men forslaget mangler i køen")
                return
            t["vilkar"] = t.get("vurdering", "")
            return utfor(t)
        kritikk = t.get("tilbakemelding", "")
        forrige = ""
        for forsok in (1,):
            forslag = hermes(p_forslag(t, kritikk), WORKER, T_WORK)
            if forsok == 1:
                lokal_dom, lokal_tekst = lokal_sjekk(t, forslag)
                ko("update", id=t["id"], logg="lokal sjekk: " + lokal_dom)
                if lokal_dom == "MANGLER":
                    t["forslag"] = forslag
                    kritikk = (
                        "Lokal forhåndssjekk (qwen3:8b) fant at forslaget "
                        "mangler steg: " + lokal_tekst
                    )
                    continue
            vurdering = hermes(p_vurder(t, forslag, forrige), REVIEWER, T_REVIEW)
            t["forslag"] = forslag
            d = dom(vurdering)
            ko("update", id=t["id"], forslag=forslag, vurdering=vurdering,
               logg="forslag %d: %s\n%s" % (forsok, d, vurdering[-3500:]))
            if d == "UTILGJENGELIG":
                ko("update", id=t["id"], status="parkert",
                   sammendrag="kontrollør utilgjengelig; krever eksplisitt retry: " + kort(vurdering, 350),
                   logg="kontrollør utilgjengelig: parkert og låser frigitt; ingen automatisk retry")
                pause(30, vurdering[:200])
                return
            if d == "BLOKKERT":
                r = ko("update", id=t["id"], status="parkert",
                       sammendrag="trenger beslutning: " + beslutning(vurdering))
                return varsle_beslutning(t, beslutning(vurdering))
            if d == "GODKJENT":
                t["vilkar"] = vurdering
                break
            kritikk = vurdering
            forrige = vurdering
        else:
            r = ko("update", id=t["id"], status="parkert",
                   sammendrag="forslaget ble avvist; ingen automatisk ny modellrunde: " + kort(vurdering))
            return
        if t.get("godkjenning") == "claude":
            ko("update", id=t["id"], status="venter_godkjenning", sammendrag="forslag klart, venter på Claude eller Roger")
            return varsle_beslutning(t, "Forslaget er godkjent av kontrolløren og venter på din godkjenning.")
        utfor(t)
    except Exception as e:  # kjøreren skal aldri la en oppgave henge som «kjører»
        ko("update", id=t["id"], status="feilet", sammendrag="kjøreren feilet: %s" % str(e)[:300])


def setup_n8n():
    key = env(HERMES_ENV).get("N8N_API_KEY", "")
    hdr = {"X-N8N-API-KEY": key}
    tok = env(KO_ENV).get("KO_TOKEN")
    if not tok:
        tok = secrets.token_urlsafe(32)
        fd = os.open(KO_ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, ("KO_TOKEN=%s\n" % tok).encode())
        os.close(fd)
    wfs = http(N8N + "/api/v1/workflows?limit=250", headers=hdr).get("data", [])
    if any(w.get("name") == "hermes-ko" for w in wfs):
        print("workflow hermes-ko finnes allerede; ingenting gjort")
        return
    cred = http(N8N + "/api/v1/credentials", {"name": "hermes-ko token", "type": "httpHeaderAuth",
                "data": {"name": "X-Ko-Token", "value": tok}}, hdr)
    code = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ko-n8n.js"), encoding="utf-8").read()
    wf = {"name": "hermes-ko", "settings": {"executionOrder": "v1"},
          "nodes": [
              {"id": "ko-webhook", "name": "Webhook", "type": "n8n-nodes-base.webhook", "typeVersion": 2, "position": [0, 0],
               "webhookId": "hermes-ko",
               "parameters": {"httpMethod": "POST", "path": "hermes-ko", "authentication": "headerAuth",
                              "responseMode": "lastNode", "options": {}},
               "credentials": {"httpHeaderAuth": {"id": cred["id"], "name": cred["name"]}}},
              {"id": "ko-code", "name": "Kø", "type": "n8n-nodes-base.code", "typeVersion": 2, "position": [240, 0],
               "parameters": {"jsCode": code}}],
          "connections": {"Webhook": {"main": [[{"node": "Kø", "type": "main", "index": 0}]]}}}
    made = http(N8N + "/api/v1/workflows", wf, hdr)
    http(N8N + "/api/v1/workflows/%s/activate" % made["id"], {}, hdr)
    print("opprettet og aktivert workflow hermes-ko, id", made["id"])


def main():
    a = sys.argv[1:] or ["run"]
    if a[0] == "run":
        lane = "general"
        if len(a) > 1:
            if a[1].startswith("--lane="):
                lane = a[1].split("=", 1)[1]
            elif a[1] == "--lane" and len(a) > 2:
                lane = a[2]
            elif not a[1].startswith("--"):
                lane = a[1]
        run(lane)
    elif a[0] == "rapport":
        rapport(send="--vis" not in a)
    elif a[0] == "setup-n8n":
        setup_n8n()
    elif a[0] == "add":
        print(json.dumps(ko("add", **json.load(sys.stdin)), ensure_ascii=False))
    elif a[0] == "list":
        for t in ko("list").get("tasks", []):
            print("%-5s %-20s %-7s %s%s" % (t["id"], t["status"], t["godkjenning"], t["tittel"],
                                           "  [" + t["sammendrag"] + "]" if t.get("sammendrag") else ""))
    elif a[0] in ("get", "approve", "retry"):
        extra = {"av": "claude"} if a[0] == "approve" else {}
        if a[0] == "retry":
            task = ko("get", id=a[1]).get("task") or {}
            if task.get("status") == "parkert":
                extra.update(worker_id=task.get("worker_id"), lock_id=task.get("lock_id"))
        print(json.dumps(ko(a[0], id=a[1], **extra), ensure_ascii=False, indent=1))
    elif a[0] == "reject":
        print(json.dumps(ko("reject", id=a[1], tilbakemelding=a[2] if len(a) > 2 else ""), ensure_ascii=False))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
