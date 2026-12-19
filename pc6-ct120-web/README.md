# pc6-ct120-web — nginx for nettverkskartet

Komodo-stacken heter `pc6-ct120-web` og kjører på CT120 (`10.0.0.124`, pc6).
Den serverer nettverkskartet på `http://10.0.0.124:3020/`.

## Viktig: kartet ligger ikke her

| Hva | Hvor |
| --- | --- |
| Kilde (eneste) | Gitea, `CT120:/opt/moved-services/nettkart-repo/docs/network-map/` |
| Publisering | `/usr/local/sbin/nettkart-publish` på CT120 |
| Webrot (nginx leser) | `CT120:/srv/nettkart/www` — utenfor alle Git-kopier |
| Denne stacken | bare `nginx:alpine` + `default.conf` |

Webroten ble flyttet ut av Komodo-checkouten 10. nov 2026. Før det lå den i
`docs/network-map/` i denne Git-kopien, og en PullStack kunne overskrive det levende
kartet med en gammel GitHub-kopi. Legg derfor **aldri** kart-HTML i GitHub.
Drift-vakten (`pc7-ct130-hermes/drift-vakt/`) slår kritisk alarm hvis `docs/network-map/`
dukker opp i GitHub igjen, eller hvis nginx ikke monterer `/srv/nettkart/www`.

## Endringer i stacken

En endring i `docker-compose.yml` eller `default.conf` merges i GitHub og deployes med
Komodo (`PullStack` + `DeployStack` på `pc6-ct120-web`). Det påvirker ikke kartinnholdet.

## 28. november 2026 — den gamle tvillingstacken er fjernet

Komodo-stacken `pc6-ct109-web` i CT210 (`10.0.0.128:3020`, kart fra 23. okt. 2026) brukte samme
mappe som `pc6-ct120-web` og ble derfor også deployet ved hver endring her. Den er fjernet etter
Rogers ja (`DestroyStack` + `DeleteStack`, 28. nov 2026). Mappen deployes nå bare av `pc6-ct120-web` (CT120).
Checkout-mappen `/opt/komodo/stacks/pc6-ct109-web` i CT210 er ikke slettet.

## Nyheter — `http://10.0.0.124:3020/nyheter/` (lagt til 28. nov 2026)

Egen nyhetsside for Roger: toppsakene per land og per tema (KI, teknologi, vitenskap, utenriks/tenketanker, forsvar, økonomi, energi, Reddit/forum, Substack, faktasjekk, homelab, bil, kultur, satire), med overskrifter på andre språk
enn norsk, svensk, dansk og engelsk maskinoversatt – **til norsk i Skandinavia-landene (region `norden`), til engelsk i alle andre seksjoner** (fra 4. des 2026). Engelsk, norsk, svensk og dansk oversettes aldri. Engelske oversettelser har egen cachenøkkel (`språk>en|tekst`); til de finnes, vises den gamle norske, så overgangen (opptil ett døgn, styrt av SPREAD/EXTRA_SPREAD og oversettelsestakene) aldri faller tilbake til originalspråket.

| Del | Hvor |
| --- | --- |
| Siden | `nyheter/index.html` (montert i nginx som `/nyheter/`) |
| Land og aviser | `nyheter/feeds.json` — rediger her, og deploy stacken |
| Henter | containeren `nyheter` (`python:3.13-alpine`, kun standardbibliotek), `nyheter/fetch.py`, hvert 30. min |
| Data | Docker-volumet `nyheter-data` (`data.json`, oversettelsescache, funne RSS-adresser) — monteres read-only i nginx som `/nyheter/data.json` |

- **Toppsaker:** Google News sin forside per land (rangert etter hvor store sakene er i lokale medier). Danmark har ingen egen Google-utgave og bruker et søk i de største danske mediene.
- **Aviser:** nyhetsmappene i Rogers Chrome-bokmerker (`N/…`), supplert (`"added": true`) slik at hvert land har minst én avis i hver fløy: ytre venstre, venstre, sentrum, høyre, ytre høyre (+ allmenn, statlig, opposisjon). Tjenesten finner RSS-feeden fra forsiden; aviser uten åpen RSS (eller som blokkerer) hentes via Google News-søk på eget domene og merkes «via søk». Kjente hull: Iran mangler ytre venstre (finnes ikke lovlig), Midtøsten er en region uten felles skala.
- **Ståsted:** `lean` i `feeds.json` — omtrentlig, etter Wikipedia-beskrivelser og AllSides/Ad Fontes/MBFC der de finnes. I Iran, Russland og Tyrkia følger skalaen landets egne fløyer (reformister = venstre, hardlinere = ytre høyre). Siden lar Roger skjule fløyer og velge antall saker per avis. Avisene i hver boks står i tilfeldig rekkefølge, ny for hver sidevisning (fra 29. nov 2026; tidligere sortert etter ståsted).
- **Oversettelse:** `clients5.google.com` (gratis, uten nøkkel), med MyMemory som reserve. `translate.googleapis.com` er blokkert fra hjemmenettet («Sorry»-side). Kall til `news.google.com` strupes til minst 2 s mellomrom.
- Første henting etter en tom cache tar ca. 6–7 minutter; siden viser «Fant ingen data ennå» så lenge.
- **Tema:** `topics` i `feeds.json` (samme format som land). Siden har fanene Alle / Land / Tema.
- **Reservesøk:** kilder uten RSS søkes først i Bing News (`format=rss`, nyeste først), deretter Google News. Reddit blokkerer RSS fra hjemmenettet og hentes via Google News-søk på `reddit.com/r/<navn>`. Struping: Google News 3 s, Bing 2 s, Reddit 7 s mellom kall; søk caches i 90 min.
- Én runde med ca. 310 kilder tar ca. 8 min med tom cache, betydelig kortere etterpå. Henteren kjører 8 kilder i parallell.
- **Flere land (lagt til 28. nov 2026):** 88 land fra BNP-listene for Europa og verden, med `"tier": 2` i `feeds.json`. De vises lukket på siden og nås via nedtrekkslisten «🌐 Flere land». De hentes bare hvert 2. time (`"refresh": 7200`; mellom rundene gjenbrukes forrige resultat fra `data.json`), med 5 toppsaker og 5 saker per avis. Land uten egen Google News-utgave (`"top_lang": "en"`) bruker et engelskspråklig Google News-søk på landets navn som toppsaker. Små land og autoritære stater har ikke full fløyspredning, og bruker statlig/opposisjon der det passer.
- **Regioner (28. nov 2026):** alle land har `"region"` i `feeds.json` (norden, europa, amerika, asia, afrika, midtosten) og hver region har sin fane på siden (🇳🇴 Skandinavia, 🇪🇺 Europa, 🌎 Amerika, 🌏 Asia, 🌍 Afrika, 🕌 Midtøsten). Fra 2. des 2026 vises alle land (også de mindre, tier 2) under Alle og Land, åpne som standard; bare USA-delstatene står kun i fanen «USA-stater» (og i Tilfeldig).
- **Oversettelsestak:** høyst `MAX_NEW_TRANSLATIONS` (standard 700) nye oversettelser per runde. Overskrifter over taket vises på originalspråket til neste runde, så første runde etter en utvidelse ikke henger i timevis.
- **Podkaster, strømmere og bil-YouTube:** temaene `t-pod` og `t-stream` og YouTube-kanaler i `t-bil` henter kanalenes egne RSS-strømmer (`youtube.com/feeds/videos.xml?channel_id=…`, struping 1 s). Twitch har ingen åpen RSS for direktesendinger uten API-nøkkel, så strømmerne følges via YouTube-kanalene og et nyhetssøk. Jeremy Clarksons spalter (The Sunday Times, The Sun) og nyheter om Clarkson's Farm hentes via nyhetssøk; hans egne YouTube-kanaler har ingen nye videoer.
- **Ingress (28. nov 2026):** henteren tar med beskrivelsen fra RSS/Atom (høyst ca. 240 tegn, uten HTML) som `ingress`. Siden har en «ingress»-bryter, og ingressen står også i hjelpeteksten når du holder musen over. Google News-toppsaker har ingen brukbar beskrivelse og får ingen ingress. Ingresser på andre språk enn no/sv/da/en oversettes, høyst `MAX_NEW_INGRESS` (standard 300) nye per runde; resten vises på originalspråket til de er oversatt. nginx komprimerer `data.json` med gzip.
- **USA-stater og skriftstørrelse (28. nov 2026):** fanen 🇺🇸 USA-stater har alle 50 delstatene (`us-xx` i `feeds.json`, region `usa`), med toppsaker fra Google News-søk på statens navn (Googles egne lokale strømmer er tomme) og 2–4 aviser per stat: største dagsavis og en uavhengig delstatsredaksjon (ofte States Newsroom, merket venstre etter AllSides). `"also"` lar et land stå i flere faner: USA, UK og Israel vises også under Skandinavia, Europa og Amerika. Knappene A−/A+ skalerer hele siden (CSS `zoom`, standard 1,2, huskes i nettleseren), og antall kolonner følger med.
- **Kilderetting (29. nov 2026):** henteren leser nå også RSS 1.0/RDF (sakene i navnerommet `http://purl.org/rss/1.0/`, brukt av bl.a. Nature og Science). En avis kan ha `"home"` i `feeds.json` når `url` er en direkte RSS- eller søkeadresse; da lenker avisnavnet til forsiden. Uusi Suomi er nedlagt og erstattet av Verkkouutiset (høyre). Clarksons spalter hentes med Google News-søk på `site:thetimes.com` og `site:thesun.co.uk`.
- **Rekkefølge etter BNP (fra 4. des 2026, erstatter alle tidligere plassregler):** i Alle, Land og regionfanene fylles øverste halvdel av fanen med de største landene i fanen målt i BNP (tabellen `GDP` i `index.html`, omtrentlige IMF/BEA-tall for 2024, mrd USD; delstatene etter delstats-BNP) pluss **2 wildcards** – tilfeldige temaer eller mindre land fra fanen (i Land-fanen bare land). Toppen stokkes innbyrdes; Norge står alltid først der Norge er med. Nederste halvdel er resten i tilfeldig rekkefølge. Wildcards trekkes på nytt ved hvert klikk på fanen, stokkingen er ny for hver sidevisning. I regionfanene vises temaer bare når de er trukket som wildcard. Tema-fanen er bare stokket; Tilfeldig har egne regler (under). (`arrange()` i `index.html`.)
- **USA, Storbritannia og Israel bare som wildcard (4. des 2026):** de tre (`WONLY` i `index.html`) vises som vanlige land bare i egen region (USA i Amerika, Storbritannia i Europa, Israel i Midtøsten). I alle andre faner – Alle, Land, Skandinavia, USA-stater, Tilfeldig osv. – er de bare med i trekningen av de 2 wildcardene, og skjules ellers. Klikk på dem i menyen viser dem likevel.
- **Skandinavia-fanen (4. des 2026):** Norge først, så samme regel som de andre fanene, men med **ett** wildcard: øverste halvdel = Norge, Sverige (største etter BNP) og 1 wildcard, stokket. Wildcardet trekkes bare blant temaer og USA/Storbritannia/Israel (ikke Danmark/Finland/Island, som alltid vises), så fanen har alltid 6 bokser. Hvert klikk på en fane (alle faner, fra v1.014) gir ny rekkefølge på kildene i Norge-boksen. Fanerekkefølge: ★ Favourites, 🎲 Random, regionene, All, Countries, Topics. **På alle faner** stokkes øverste halvdel og wildcardene på nytt ved hvert klikk på fanen; nederste halvdel én gang per sidevisning. **Norge vises også i Europa-fanen** (`also: ["europa"]` i feeds.json), og står først der.
- **Engelsk grensesnitt (4. des 2026):** alle knapper, faner, valg, ståsted-merker, språknavn og land-/temanavn er på engelsk (navnene i feeds.json). Ståsted-verdiene i feeds.json og lagrede valg er fortsatt norske internt (`LEAN_EN` oversetter visningen). Versjonsfeltet vises kort som «v<b>X.YYY</b>» (fra v1.010); homelab-pr godtar også eldre «versjon/version <b>…</b>».
- **★ Favourites og 🎲 wildcard-grupper (4. des 2026):** hver boksoverskrift har ☆/★ (favoritt) og et 🎲-valg (wildcard-gruppe 1–5). Fanen **★ Favourites** viser enten favorittene eller én gruppe (valget «Show»), sortert som de andre fanene (Norge først, største etter BNP + wildcards øverst); der kan gruppene også få navn. Valget **«wildcards from»** (all / gruppe 1–5) gjelder alle faner: velges en gruppe, trekkes wildcardene bare derfra (tom gruppe = alle som før). Alt lagres i nettleseren (localStorage: `nyh-fav`, `nyh-grp`, `nyh-gname`, `nyh-wsrc`, `nyh-favsrc`), følger ikke med mellom enheter.
- **Døde kilder byttet (29. nov 2026):** 31 kilder som ikke ga saker er byttet med andre aviser i samme land/tema, valgt blant kandidater som ble testet med henterens egen kode (ferske saker kreves). Der samme fløy ikke fantes med fungerende strøm er det valgt nærmeste: Belgia mistet ytre venstre (Solidaire/PVDA blokkerer, erstattet med La Libre Belgique), Ecuadors Expreso er erstattet av søsteravisen Extra. Top Channel (Albania) er fjernet uten erstatning. X-kontoene AOC og NRK gir fortsatt lite via søk.

### Versjonsnummer og endringslogg (fra 4. des 2026)
Nyhetssiden har eget versjonsnummer etter samme regler som kartet: «versjon <b>X.YYY</b>» (tre desimaler, som kartets 2.822) ved tittelen øverst på siden, lenket til `nyheter/endringer.html` – én linje per versjon, nyeste øverst, bare tillegg. **Ikke sett versjon eller logglinje for hånd:** `homelab-pr "tittel" --av=<agent>` gjør det selv når noe i `nyheter/` er endret (neste ledige YYY: 1.001, 1.002 …, tittelen som endringsnotat, norsk tid). Større omlegging: sett X høyere for hånd i `index.html`, så beholdes den. Første versjon: 1.0 (skrives nå 1.000); fra 1.002 med tre desimaler. Siden sjekker selv om det finnes en nyere versjon (når fanen blir synlig igjen og hvert 10. min, `checkVersion()`) og laster seg da på nytt, så gamle kopier på mobilen ikke blir hengende (fra v1.012).

**Søk (fra v1.017):** feltet «🔍 find» i topplinjen filtrerer boksene på land- eller temanavn (f.eks. «indo» → Indonesia) i fanen du står i; lukkede bokser som treffer åpnes. På mobil ligger feltet bak 🔍-knappen (trykk igjen for å lukke og tømme), så topplinjen holder seg på én linje. Esc tømmer, Enter lukker tastaturet.

**Hopp (fra v1.022, gjennomsiktige fra v1.024):** to små, halvgjennomsiktige runde knapper som flyter over teksten helt ute ved høyre kant: ⬇ ruller til neste land/tema (boksen som starter nærmest under toppen av skjermen; øverst på siden hoppes første rad over), ⬆ til toppen (skjult når du er øverst). På mobil står de 84 px opp så Safaris verktøylinje ikke dekker dem.

**Tekststørrelse (fra v1.025):** A−/A+ skalerer skriftene via CSS-variabelen `--z` (lagret i `nyh-zoom`, 70–220 %), ikke `zoom` på hele siden; prosenten står mellom knappene. På mobil brytes infolinjen i boksoverskriften i stedet for å gjøre siden bredere enn skjermen (det fikk iPhone til å krympe hele siden), og `overflow-x:clip` på html/body er sikkerhetsnett. Kolonnebredden på PC er 340 px × størrelsen.

**Favorittaviser (fra v1.026):** ☆ foran hvert avisnavn lagrer avisen i `nyh-fpap` (nøkkel `landkode|avisnavn`). Favorittaviser står først i boksen og telles ikke bort av «kilder per land». I ★-fanen (kilde ★ favourites) vises også land der du bare har favorittaviser – da bare de avisene, uten toppsakene (klassen `ponly`). Slike land trekkes ikke som wildcard.

**Favoritter (fra v1.021):** ★-fanen viser favorittene (eller valgt gruppe) og ingen automatiske wildcards. Favorittene fjernes aldri: 🔀 i en favorittboks reserverer den plassen til et wildcard, og favoritten flyttes én plass ned. Wildcard-boksen er merket «wildcard»; 🔀 der trekker et nytt, ✕ gir plassen tilbake til favorittene. Wildcards trekkes fra «wildcards from» (ellers temaer og land med BNP < 600 mrd USD) og trekkes på nytt ved hvert klikk på ★-fanen. Plassnumrene lagres i `nyh-wpos`.

### 🎲 Tilfeldig-fane
Fanen «🎲 Tilfeldig» (fra 4. des 2026): 8 tilfeldige land (ikke USA-delstater), nye ved hvert klikk på fanen, sortert som de andre fanene – de største av dem etter BNP i øverste halvdel sammen med 2 wildcards (tilfeldige temaer eller mindre land), resten under; Norge først hvis Norge er trukket (med avisene stokket). Knappen «🎲 5 tilfeldige» er fjernet.

### Mobilvisning
Toppen på mobil er alltid én linje (fra v1.011): 📰 News · v-nummer · A− A+ ⚙; får det ikke plass ved stor skrift, skjules først ordet «News», så versjonsnummeret (`fitTop()`). Fra 4. des 2026 (v1.008): på mobil (under 760 px) ligger alle innstillingene (statuslinje, ståsted, valg) bak **⚙**-knappen øverst, så nyhetene starter rett under fanene. 🎲-valget i boksoverskriftene er smalt. Oppdateringstiden vises ikke (fra v1.009, også på PC); bare feilmeldingen «No data yet» vises hvis data mangler.
På skjermer under 760 px ligger topplinjen ikke fast øverst (den er høyere enn skjermen og dekket nyhetene). Fanene og landknappene ligger på én rad som sveipes sidelengs, og standard tekststørrelse er 1,0 i stedet for 1,2.

### Skånsom mot Google
Google sperret hele hjemme-IP-en («Sorry … automated queries») fordi henteren gjorde flere hundre Google News-kall per runde – da virket heller ikke lenkene i nettleseren. Nå: minst 10 s mellom Google-kall (`GOOGLE_GAP`), toppsakene hentes høyst én gang i timen (`TOP_REFRESH`, ellers gjenbrukes forrige oversatte liste), og høyst 40 av de mindre landene/delstatene hentes per runde (`MAX_REFRESH`, de eldste først) i stedet for alle 138 hver fjerde runde. Loggen viser antall Google News-kall per runde.
- 29.11: Het Nieuwsblad fikk direkte RSS-adresse; BNR → Sega, New Jersey Monitor → NJ Spotlight News, New Hampshire Bulletin → InDepthNH (begge blokkerer med 403), NUPI → Ny Tid. Fjernet duplikater (War on the Rocks, E24, Snopes, selfh.st sto to ganger i samme tema).
- 30.11: Daily Montanan (403) → Montana Free Press. Pausen mellom Google-kall økt fra 6 til 10 s fordi Google fortsatt svarte 429 av og til.
- 30.11: Toppsakene for de mindre landene/delstatene hentes sjeldnere: høyst 20 lister per runde (`MAX_TOP_SMALL`, eldste først), så hver liste fornyes omtrent hver 7. time i stedet for hver 3.–4. Avisene i de samme landene hentes like ofte som før.

### Hentefrekvens (fra 30.11)
Bare Norge og USA (`FRESH=no,us`) hentes hver runde (hvert 30. min). Alle andre land, delstater og temaer spres jevnt over 12 timer (`SPREAD=43200`): hver runde hentes de eldste, så mange at alle fornyes minst én gang i løpet av 12 t (ca. 10 seksjoner per runde). Erstatter `refresh`/`TOP_REFRESH`/`MAX_REFRESH`/`MAX_TOP_SMALL`. Gir få Google-kall per runde.

### Kilder per land (fra 4. des 2026, erstatter «➕ flere kilder» og «ekstrakilder per land»)
Valget **«kilder per land»** (5 / 10 / 20 / alle, standard 10) bestemmer hvor mange kilder hver boks viser: landets faste aviser først (`papers` i data.json), så ekstrakildene (extra.json, lastes i bakgrunnen) til tallet er nådd – begge i tilfeldig rekkefølge per sidevisning. Overskriften viser det som faktisk vises («10 av 49 kilder»), og endres straks når valget, ståsted-filteret eller dataene endres. Kilder uten saker og kilder med skjult ståsted telles ikke og vises ikke. Knappen «➕ flere kilder» er fjernet.

### Ekstrakildene (fra 30.11)
Hvert land kan ha en liste `extra` i feeds.json med ekstra kilder (aviser, regionaviser, sport, økonomi, teknologi, kultur m.m.). De vises ikke på forsiden, men under en lukket rad «➕ flere kilder (N)» nederst i landboksen; innholdet ligger i egen fil `extra.json` som lastes først når raden åpnes (forsiden blir like rask).
Henting: hver ekstrakilde hentes én gang i døgnet (`EXTRA_SPREAD=86400`), jevnt fordelt (ca. 7 per runde for 240 kilder), 5 saker per kilde (`EXTRA_PER`). Mangler RSS brukes bare Bing-søk – aldri Google News. Oversettelse: eget tak på 150 nye titler per runde (`MAX_NEW_EXTRA_TRANSLATIONS`); titler som ikke rakk det, prøves igjen i senere runder. Ingresser oversettes ikke for ekstrakildene.
Pilot: 20 testede ekstrakilder for Norge, Sverige, Danmark, Finland, Island, USA, Storbritannia, Tyskland, Frankrike, Japan, India og Brasil.
Fra Rogers bokmerker (30.11): 70 testede nyhets- og temasider som ikke allerede var i bruk, lagt til som ekstrakilder (merket `"bm": true`) – bl.a. ABC Nyheter, HRS, Norge IDAG, Document.dk, CNN, PJ Media, Engadget, Abendblatt, AD, Onet/WP/Fakt, Jerusalem Post. Dette ga også Nederland, Polen, Romania, Spania, Italia, Russland, Iran og Israel en første «flere kilder»-rad. 28 bokmerkekilder uten saker (eller uten nye saker siden sommeren) ble droppet.
Fase 2 (30.11): opptil ca. 20 testede ekstrakilder også for de øvrige landene, region for region. Europa og Midtøsten: 466 av 534 kandidater ga ferske saker og er lagt inn (små land som Luxembourg, Belarus, Malta og Estland har færre, fordi det finnes færre fungerende kilder). Guido Fawkes (gb) fjernet – ingen saker.
Asia, Oseania, Gulfen, Amerika og Afrika: 758 av 931 kandidater ga ferske saker og er lagt inn – nå har alle land en «flere kilder»-rad (ca. 1 530 ekstrakilder totalt). Svakest dekket: Myanmar (1), Tanzania (2), Kambodsja (4), Libya og Turkmenistan (5) – mange av kildene der er blokkert, uten RSS eller nede. Nye kilder hentes første gang med inntil 300 per runde, og titlene oversettes med inntil 150 per runde, så de første dagene står en del titler på originalspråket.
Valget «ekstrakilder per land» (5 / 10 / 20 / alle, lagres i nettleseren) begrenser hvor mange av ekstrakildene som vises når raden åpnes; utvalget er tilfeldig og nytt for hver sidevisning, og knappen viser f.eks. «flere kilder (5 av 33)».

### Navigasjon (fra 30.11)
Rekken med én knapp per land/delstat/tema i toppen er fjernet etter ønske (den tok halve skjermen). Landene og temaene står bare som bokser nedover siden; fanene (Alle, Land, Tema, regioner, Tilfeldig) er som før.
En `#kode` i adressen (f.eks. fra et gammelt bokmerke) hopper til og åpner den boksen én gang, og fjernes så fra adressen – ellers ble boksen åpnet på nytt ved hver innlasting selv om du hadde lukket den.

### 🔗 Lenke- og nyhetsaggregatorer (fra 30.11)
Egen temaseksjon (`t-agg`, rett etter Storbritannia) med 29 aggregatorer på tvers av ståsted: Drudge, Bongino Report, The Liberty Daily, Whatfinger, Revolver, Crooks and Liars, Common Dreams, Antiwar.com, LewRockwell, Memeorandum, RealClearWorld/Science, Alltop, Brutalist Report, Fark, Startsiden, SOL, MSN Nyheter, Techmeme, Slashdot, Lobsters, Tildes, Techurls, DevURLs, InfoQ, Ben's Bites, Finurls, Abnormal Returns og Seeking Alpha. Ingen Google News-toppsaker for seksjonen (ingen ekstra Google-kall). Aggregatorer som allerede lå andre steder (RealClearPolitics, AllSides, Citizen Free Press, Hacker News, ZeroHedge, Omni, Arts & Letters Daily, Phys.org m.fl.) står der de var.
Lenkesider uten RSS merkes `"scrape": true` i feeds.json: `parse_links` i fetch.py leser lenkene med setningstekst rett fra forsiden (i sidens rekkefølge, uten sidens egne menylenker); i boksen står «fra forsiden», og sakene har ikke tidspunkt. Ikke med (blokkerer, krever JavaScript eller er nede): Democratic Underground, Popurls, Kagi News, OSNews, 1440, Scienceurls, Spike.news, There's An AI For That.

**Nye kilder hentes med en gang (fra v1.028):** temaer og land hentes ellers på omgang over 12 t. Har en seksjon fått et avisnavn i feeds.json som ikke finnes i forrige data.json, hentes den i neste runde.

**Døde feeder (fra v1.029):** er nyeste sak i en RSS-feed eldre enn 90 dager (`STALE_DAYS` i fetch.py), brukes nyhetssøk på kildens domene i stedet (f.eks. Middle East Eye og CSIS, der feedene stoppet i 2016–2019). Gir søket ingenting, vises feeden likevel. Siden henter data.json og extra.json uten cache-knekker; nginx svarer 304 når filene ikke er endret, så et nytt besøk laster ikke ned ca. 2,7 MB på nytt.

**Lett oppdatering (fra v1.030):** siden oppdaterer seg hvert 10. min bare mens fanen er synlig, og én gang litt etter at du kommer tilbake til fanen. Har data.json samme Last-Modified som sist, bygges ingenting på nytt. layout() måler alle boksene i én omgang før de fordeles i kolonner (før tvang hver boks en ny utregning av hele siden). Målt i nettleserpanelet: full oppdatering 1,9 s → 0,55 s, omlayout 0,57 s → 0,2 s.

**Bruksmåling (fra v1.031):** siden sender små hendelser til `/nyheter/ping` (åpnet, forlot fanen, tilbake + hvor lenge borte, klikk på sak, oppdatering full/uendret + ms, ny versjon), med tilfeldig id per fane og skjermbredde – ingen overskrifter eller lenker. nginx logger dem i volumet `nyheter-logs` (`ping.log`, formatet `nyhping` i default.conf); `write_usage` i fetch.py lager `usage.json` hvert minutt og holder loggen under 40 000 linjer. Vises i `/nyheter/bruk.html` (lenke «📊 usage» øverst).

**Bedre bruksstatistikk (18. des 2026):** klikk logger også *hvor* på siden (`sec` seksjonskode, `k` toppsak/avissak/avisforside, `pos` plass i lista, `pap` avisnavn, aldri overskrift eller lenke); «hide» sender `scr` (hvor mange skjermhøyder du rullet), «open» sender `m` (berøringsskjerm) og `v` (sideversjon). `write_usage` lagrer dagstallene i `usage-days.json` i datavolumet (overlever at ping.log kortes ned, 400 dager) og lager 30-dagersstatistikk i `usage.json` → `stats`: besøk (siden åpnet, eller tilbake etter over 30 min borte), tid synlig, døgn- og ukefordeling, median/90-persentil per besøk, tid til første klikk, mest klikkede seksjoner og aviser, plass i lista, oversatt-andel, enheter (navn fra DNS) og ombyggingstid (p50/p90). `bruk.html` viser dette med nøkkeltall og stolpediagrammer og oppdaterer seg hvert minutt.

**Rulleposisjon (fra v1.031):** siden husker øverste sak på skjermen (i `sessionStorage`, nøkkel `nyh-anchor`) når du klikker en sak, forlater fanen eller siden lastes på nytt, og ruller tilbake til den saken etter ny innlasting (f.eks. når nettleseren har lagt fanen i dvale, eller ved ny versjon) og etter ombygging med nye data. `history.scrollRestoration` er satt til manual, fordi nettleserens egen gjenoppretting skjer før sakene er lastet.

**Lettere side (fra v1.036):** bare så mange saker per kilde som valget «stories per source» viser, bygges inn i siden (før lå alle 10 der, skjult med CSS). Elementer på siden: ca. 48 000 → 27 000. Bytter du valget, bygges kildene på nytt.

**Skjulte bokser bygges ved behov (fra v1.037):** kildene i bokser som ikke vises i fanen bygges først når boksen vises (`DIRTY` i index.html, tas i `layout()`). Asia-fanen: ca. 26 500 → 10 300 elementer.

**Oppdatering hvert 30. min (fra v1.037):** siden oppdaterer seg hvert 30. min mens fanen er synlig (samme takt som data.json lages), og når du kommer tilbake etter mer enn 30 min. Bruksloggen 18. des viste korte besøk (12 av 17 returer under 1 min).

**Færre 429 fra Google (fra v1.037):** `GOOGLE_GAP` 20 s og `SEARCH_TTL` 3 t (docker-compose.yml). Ved 429 venter alle Google-kall 90 s (før spurte de andre trådene videre hvert 10. s og fikk nye 429 – 13 i døgnet 17.–18. des).

**Fjernet 18. des 2026 (ingen saker to dager på rad):** Washington Institute (me, https://washingtoninstitute.org/); HINA (hr, https://hina.hr/); The Hill Times (ca, https://hilltimes.com/); Arab Finance (eg, https://arabfinance.com/); Cubasí (cu, https://cubasi.cu/); Mwakilishi (ke, https://mwakilishi.com/); La Hora (gt, https://lahora.gt/); Colombo Telegraph (lk, https://www.colombotelegraph.com/index.php/feed/); Uganda Radio Network (ug, https://ugandaradionetwork.net/); The Sunday Mail (zw, https://sundaymail.co.zw/); H-Metro (zw, https://hmetro.co.zw/); CRTV (cm, https://crtv.cm/); r/politics (t-forum, https://www.reddit.com/r/politics); The Benz Report (t-bil, https://www.benzreport.com/); Alexandria Ocasio-Cortez (@AOC) (t-x, https://x.com/AOC); NRK Nyheter (@nrknyheter) (t-x, https://x.com/nrknyheter).

**Høyst én sport-, vin- og biltest-sak per avis (fra v1.038):** `cap_items` i fetch.py kjenner kategorien igjen på avsnittene i adressen (`CAPS`: f.eks. /sport/, /fotball/, /smak/vin/, /biltest/, /motor/, /broom/) og beholder bare den første i hver kategori; plassene fylles med neste sak i feeden. Bakgrunn: DN hadde 7 vintester av 10 saker, Dagbladet 5 sportssaker. **Endret i v1.042:** sport- og vingrensen gjelder alle seksjoner, også temaseksjonene; bilsaker begrenses ikke lenger (Roger er interessert i luksus- og sportsbiler). Temaseksjonen heter nå «Cars, supercars, EVs and Clarkson» og har fått Robb Report Motors, Supercar Blondie, Hagerty, Road & Track, Car and Driver, Motor1, Carscoops og YouTube-kanalene Supercar Blondie, Shmee150, TheStradman, Mr JWW og Jay Leno's Garage. Senere lagt til: Misha Charoudin, og bilkanalene fra Rogers YouTube-abonnementer (Remove Before Race, Joe Achilles, Autotrader, Ivan Sensei, Petrol Ped, Tim Rodie Drives Stuff, NOVITEC, Glenns Car Collection, TopSpeedGermany, EVO, Mercedes-AMG, Ferraris Online, JayEmm on Cars, Auto Addiction, EverydayDriver, SOL - Supercars of London, AutoTopNL, RoCars, MrHowMuch, Red Racing, 9 and 3, Ian McAlpine, Anders Lager, Petrolheads Archive, candyshowroom, SuperfastMatt, Charlie Ferer, effspot, Next Generation Classics, ByMedhus, Pov Supercar Collection, SS8000cars, Hernan SPEED, SupercarHall).

**Egne toppsaker, Google nederst (v1.046):** toppsakene øverst i hver boks velges ikke lenger av Google News. `make_picks` i fetch.py tar først det folk søker mest på nå (Google Trends for landet, `trends.google.com/trending/rss?geo=XX`, rangert etter omtrentlig antall søk; vises med 🔥 og antall søk), deretter kildenes egne toppsaker etter tur (1. sak fra hver kilde, så 2. …). Vi teller ikke hvor mange kilder som dekker samme sak – det måler redaksjonenes valg (Roger: «ellers blir det propaganda»). Sport og vin tas ikke med (adresse, nettsted, overskrift, kildenavn); kjendissaker (/kjendis/, /rampelys/, /showbiz/, /celebrity/, Se og Hør, TMZ …) tas bare med til slutt. Trends-sakene legges inn på originalspråket og oversettes etter hvert (samme tak som ekstrakildene). Googles toppsaker står nederst i boksen, merket «G Google News top stories». Reddit-stemmer ville vært et mål på kontroversielle saker, men Reddit blokkerer hjemme-IP-en (HTTP 403).

**Toppstripe per fane (v1.046):** Skandinavia: bare Norge og Bergen (fra v1.047). All: Norge (egne toppsaker for Norge), Bergen (BT, BA og NRK Vestland, Trends-treff først) og verden (BBC, Guardian, Al Jazeera, NYT, DW, France 24, NPR, Sky; Trends-treff fra GB/US først). Regionfanene: toppsaken i hvert land i regionen (bare land med regionen som hovedregion); Countries: i hvert land; Topics: i hvert tema. 🎲: toppsakene i de tilfeldig valgte landene; ★: i favorittene (fra v1.047). Valg 5/10/20/40/80 saker (5 = én tynn rad; i en-kolonne-stripene tas toppsaken i hvert land først, så nr. 2 i hvert osv.) og egen «ingress»-knapp (huskes: `nyh-tbn`, `nyh-tbing`). Ingress hentes fra kildens RSS, ellers fra artikkelsidens beskrivelse (`page_ingress`, ingress.json, høyst 300 nye oppslag per runde, 8 om gangen; de seks første toppsakene i hver seksjon og de 20 første i Norge/Bergen/verden).

**US states fjernet (v1.046):** de 50 delstatene og fanen «US states» er tatt ut (ble ikke brukt). Fjernet: California, Texas, New York, Florida, Illinois, Pennsylvania, Ohio, Georgia, Washington, New Jersey, North Carolina, Massachusetts, Virginia, Michigan, Colorado, Arizona, Tennessee, Maryland, Indiana, Minnesota, Wisconsin, Missouri, Connecticut, Oregon, South Carolina, Louisiana, Alabama, Utah, Kentucky, Oklahoma, Iowa, Nevada, Kansas, Arkansas, Nebraska, Mississippi, New Mexico, Idaho, New Hampshire, Hawaii, West Virginia, Delaware, Maine, Rhode Island, North Dakota, South Dakota, Montana, Alaska, Vermont, Wyoming.

**Toppstripe (v1.045):** en tynn, bred boks øverst (over alle fanene) viser den viktigste saken i Norge (Google News toppsaker for Norge), i Bergen (Google News lokalside for Bergen, `section/geo/Bergen`) og de tre viktigste i verden (Google News World, britisk utgave). Knappen «top 10» viser ti av hver i tre kolonner (huskes i nettleseren, `nyh-tb10`). Hentes hver runde (`fetch_topbar` i fetch.py, 2 Google-kall), ligger i data.json som `topbar`; feiler en kilde, brukes forrige runde.

**Rene sportskilder fjernet (v1.039):** 44 rene sportsaviser/-kilder er tatt ut av feeds.json (alle lå under «➕ flere kilder»). Kan legges inn igjen med disse adressene:

- no: NRK Sport — https://www.nrk.no/sport/toppsaker.rss
- dk: Tipsbladet — https://www.tipsbladet.dk/
- dk: Bold.dk — https://www.bold.dk/
- gb: BBC Sport — https://feeds.bbci.co.uk/sport/rss.xml
- de: kicker — https://newsfeed.kicker.de/news/aktuell
- fr: L'Équipe — https://dwh.lequipe.fr/api/edito/rss?path=/
- it: La Gazzetta dello Sport — https://gazzetta.it/
- it: Corriere dello Sport — https://corrieredellosport.it/
- es: Marca — https://marca.com/
- es: AS — https://as.com/
- es: Mundo Deportivo — https://mundodeportivo.com/
- gr: Sport24 — https://sport24.gr/
- hu: Nemzeti Sport — https://nemzetisport.hu/
- il: Sport5 — https://sport5.co.il/
- tr: Fanatik — https://fanatik.com.tr/
- ru: Sport-Express — https://sport-express.ru/
- nl: Voetbal International — https://vi.nl/
- pl: Przegląd Sportowy — https://przegladsportowy.onet.pl/
- pl: Sport.pl — https://sport.pl/
- ro: Gazeta Sporturilor — https://gsp.ro/
- cz: Sport.cz — https://sport.cz/
- pt: A Bola — https://abola.pt/
- pt: Record — https://record.pt/
- pt: O Jogo — https://ojogo.pt/
- sk: Šport.sk — https://sport.sk/
- bg: Sportal — https://sportal.bg/
- rs: Sportski žurnal — https://zurnal.rs/
- rs: Mozzart Sport — https://mozzartsport.com/
- lt: BasketNews — https://basketnews.lt/
- lv: Sportacentrs — https://sportacentrs.com/
- ee: Soccernet — https://soccernet.ee/
- is: mbl.is Sport — https://www.mbl.is/feeds/sport/
- mt: Sportsdesk — https://sportsdesk.com.mt/
- in: ESPNcricinfo — https://www.espncricinfo.com/rss/content/story/feeds/0.xml
- br: ge (Globo Esporte) — https://ge.globo.com/rss/ge/
- ca: Sportsnet — https://sportsnet.ca/
- mx: Récord — https://record.com.mx/
- ar: Olé — https://ole.com.ar/
- ar: TyC Sports — https://tycsports.com/
- th: Siam Sport — https://siamsport.co.th/
- za: SuperSport — https://supersport.com/
- eg: FilGoal — https://filgoal.com/
- ci: Sport-Ivoire — https://sport-ivoire.ci/
- ug: Kawowo Sports — https://kawowo.com/

**Åpne saker oversatt (fra v1.033):** valget «open stories» (⚙, `nyh-tr`: `mob` standard = på telefon/nettbrett, `all`, `off`). Saker med oversatt overskrift (`data-tr`) åpnes via Google Translate (til norsk i Skandinavia, ellers engelsk), så hele artikkelen er oversatt. Google News-lenker (toppsakene) skjuler avisens adresse og kan ikke oversettes direkte; de går via `/nyheter/go` (nginx → nyheter-containeren, port 8080), som slår opp adressen med to kall til Google bare for saken du klikker på (huskes i minnet), og sender deg videre. Feiler oppslaget, får du den vanlige lenken. **Fra v1.034:** saker åpnes i leservisningen `/nyheter/read` i stedet: serveren henter artikkelen, plukker ut avsnittene (helst inne i `<article>`) og oversetter dem i bolker med samme Google-tjeneste som overskriftene (fra hjemme-IP-en), og viser en ren mørk side med lenke til originalen og Google Translate-versjonen. Grunnen: på iPhone (iCloud Private Relay) stopper Google Translate-siden ofte med «uvanlig trafikk». Er det for lite tekst (betalingsmur, JavaScript-sider, blokkering), vises en liten side med «Open the original» (med tips om Safaris aA → Oversett) og «Try Google Translate» – ikke rett til Google Translate, som på iPhone ofte stopper med «uvanlig trafikk». Resultatet huskes i minnet i et døgn. Testet: 17 av 24 tilfeldige utenlandske saker ga lesbar tekst. nginx slår opp navnet `nyheter` først ved bruk (`resolver 127.0.0.11`), så kartet starter selv om nyheter-containeren er nede.

## Nettbruk — `http://10.0.0.124:3020/nettbruk/` (lagt til 18. des 2026)

Rogers egen internettbruk sett med en sporers øyne: hvilke tjenester og nettsteder enhetene kontakter, når på døgnet og i uka, hvilke sporings-/reklamedomener og selskaper som kontaktes fra hvilke enheter, og trend over tid.

| Del | Hvor |
| --- | --- |
| Siden | `nettbruk/index.html` (montert i nginx som `/nettbruk/`) |
| Data for Claude og siden | `/nettbruk/data.json` (feltet `for_claude` forklarer innholdet) |
| Aggregator | containeren `nettbruk` (`python:3.13-alpine`, kun standardbibliotek), `nettbruk/aggregate.py`, hvert 5. min |
| Kilder | Pi-hole CT101 og CT103 via de skrivebeskyttede leserne `pc6-ct101-pihole-leser` og `pc9-ct103-pihole-leser` (port 8095, svarer bare CT120) |
| Klassifisering | `nettbruk/tjenester.json` (tjenester, kategorier, sporere per selskap, CDN-støy) |
| Enhetsnavn | `nettbruk/enheter.json` (etter IP, fra NetAlertX; `owner: andre` = bare totaler) |
| Lagring | Docker-volumet `nettbruk-data` (`nettbruk.db` med aggregater, `data.json`); beholdes 400 dager (`KEEP_DAYS`) |

- Kilden er DNS: viser hvilke tjenester som kontaktes og når, ikke innhold eller datamengde. ntopng har bare sanntidsdata (ingen historikk), så bytes per tjeneste er ikke med.
- Servere/CT-er (IP fra .100 og opp uten oppføring, og `kind: server`) tas ikke med. Andre i husstanden vises bare som totaler.
- «Interaktive minutter» = minutter der en enhet slo opp minst 3 ulike nettsteder; «kontakt-minutter» = minutter med minst ett oppslag mot en tjeneste. Begge er grove mål.
- Første oppstart leser hele Pi-hole-historikken (91 dager, ca. 26 mill. oppslag fra begge) i klumper på 50 000; deretter bare nye oppslag. Kildene flettes i tidsrekkefølge så en enhet som bruker begge Pi-hole-ene ikke telles dobbelt.
- CT103-databasen startet som en kopi av CT101 (radene er like til og med id 1618047, 19.10.2026). `SOURCES` har derfor `@1618047` for CT103, så den delte historikken bare telles én gang. `DB_VERSION` i `aggregate.py` økes når aggregatene skal bygges på nytt; da tømmer containeren selv `nettbruk.db` og leser Pi-hole-historikken på nytt.
- **Enhet = MAC (fra v3, 18.12.2026):** DHCP flytter adresser (25 IP-er hadde flere enheter siste 30 d), så aggregatoren henter OPNsense sine Kea-tildelinger (`DHCP4_LEASE_ALLOC/REUSE`) fra VictoriaLogs (`DHCP_LOGS`, CT135, ingen pålogging) og knytter hvert oppslag til MAC-en som hadde IP-en da. Tildelingene lagres i `nettbruk.db` (VictoriaLogs beholder bare 30 dager). Før første kjente tildeling for en IP antas den første MAC-en. Navn per MAC står i `enheter.json`.
- **Anbefalinger (fra 19.12.2026):** øverst på siden står to bokser, personvern og sikkerhet. Anbefalingene regnes ut av dataene og Pi-hole-oppsettet én gang i uka (mandag 06:00) av Hermes-jobben `pc7-ct130-hermes/nettbruk-anbefalinger/`, som kjører `docker exec nettbruk python -u /app/aggregate.py --anbefalinger hermes` og lagrer i `anbefalinger.json` i datavolumet. Ved første oppstart uten fil regnes de én gang (`recommendations()` i `aggregate.py`; felt `recommendations` i data.json). Pi-hole-oppsettet (blokkeringslister fra gravity.db, dnssec, iCloudPrivateRelay m.m.) hentes skrivebeskyttet fra leserne (`GET /config`). Siden endrer ingenting selv.

## Nettverkskartets appstatistikk

Gitea-kartet sender `view` (kart/statistikkside) og `click` med en fast lenkenøkkel til `/appbruk/ping`. Nginx logger separat i `nyheter-logs/app-ping.log`; `nyheter/app_usage.py` aggregerer hvert minutt til `/appbruk/data.json`. Nyhetssidens eksisterende måling er uendret. Aggregerte dagstall beholdes i 400 dager i nyheter-data, uten IP, økt-ID, URL, søk eller innhold fra appene. Appmålingens egen rålogg utelater kilde-IP og økt-ID. Målingen gjelder bare navigasjon fra kartet, ikke faktisk appbruk eller direkte bokmerker. Ingen gamle klikk kan rekonstrueres. Statistikksiden og lenkeraden ligger i Gitea.
