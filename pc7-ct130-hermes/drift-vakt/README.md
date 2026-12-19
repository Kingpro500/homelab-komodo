# Drift-vakt — committet ≠ publisert

**Problemet den løser:** arbeid blir merget i GitHub eller committet i kartkilden,
men aldri deployet eller publisert. Neste agent legger så nye commits oppå, og
etter en stund vet ingen hva som faktisk kjører.

**Prinsipp:** vakten selv stopper ingenting, men **rød advarsel er hard stopp for agenter**:
ingen nye commits, PR-er eller infrastrukturendringer før Roger har sagt hva som skal gjøres
med hvert røde funn. **Gul stopper ikke arbeidet**; rydd når det er trygt. Emby går foran alt.

## Hvor du ser status

| Hvor | Hva |
| --- | --- |
| Øverst i nettverkskartet (http://10.0.0.124:3020/) | Rød boks = kritisk, gul = advarsel, grønn linje = alt i orden |
| `GET http://10.0.0.135:9118/drift` | Full JSON (ingen auth, ingen hemmeligheter) |
| Telefon via n8n `homelab-alerts` | Push ved **nye** kritiske funn, én påminnelse per dag fra kl. 09 og `[LØST]` når alt er ryddet. Aldri mellom 23 og 06 |

## Hva som sjekkes

| Nivå | Sjekk |
| --- | --- |
| **Kritisk** | Komodo-stack: filer i stackens mappe er endret i `main` etter `deployed_hash` (merget, men ikke deployet) |
| **Kritisk** | Kartkilden på CT120 (`/opt/moved-services/nettkart-repo`): ucommittede endringer, commits som ikke er pushet/publisert, gren ≠ `main`, eller live-kartet ≠ siste commit |
| **Kritisk** | GitHub- eller Komodo-API svarer ikke fra Hermes |
| **Kritisk** | Gitea-repoet inneholder filer utenfor `docs/network-map/` (+ README/AGENTS/CLAUDE) — Gitea skal kun ha kartet |
| Advarsel | Ukjente filer i webroten `/srv/nettkart/www` |
| **Kritisk** | `docs/network-map/` finnes i GitHub (kartet skal kun ligge i Gitea), eller nginx på CT120 monterer ikke `/srv/nettkart/www` |
| Advarsel | Åpen PR eldre enn 24 t |
| Advarsel | Gren med commits som ikke er i `main`, uten PR, eldre enn 3 døgn |
| Advarsel | Lokale kloner (Hermes `~/homelab-komodo`) som er skitne, står på feil gren eller er bak/foran `main` |
| Advarsel | Komodo `remote_errors` på en stack |
| Advarsel / **Kritisk** | Node-lagring (`local-lvm` thin-pool, `local` m.fl.; ikke NFS) via Proxmox-API: advarsel ≥ 80 %, kritisk ≥ 99 % (kritisk gir push). Thin-pool er overtegnet, så full pool stopper alle gjester på noden. Tersklene settes i `docs/network-map/drift-regler.json` i Gitea (kartet) og publiseres med `nettkart-publish`; `STORAGE_WARN`/`STORAGE_CRIT` i skriptet er bare reserve |
| Kjent (grå) | Bevisst pausede stacker (`KNOWN` i skriptet) og ferdige/forlatte grener som kan ryddes |

## Rutine når advarselen er rød (gul: samme tiltak, men uten stopp)

1. **Rød: stopp og spør Roger om hvert røde funn.** Gul: les listen og rydd når det er trygt.
2. Ta punktene ovenfra (kritisk først). For hvert punkt står det et tiltak (→).
   - *Merget, men ikke deployet:* Komodo `PullStack` + `DeployStack`, verifiser `deployed_hash == latest_hash`.
   - *Kartkilden ucommittet/ikke publisert:* commit og kjør `/usr/local/sbin/nettkart-publish` på CT120.
   - *Åpen PR / gren uten PR:* fullfør den med `homelab-pr` eller lukk den. Spør Roger hvis det er uklart.
   - *Skitten klone:* få det som skal beholdes inn via PR, og sett klonen tilbake til `main`.
3. **Aldri slett** grener, stacker, CT-er eller data for å få varselet grønt. Spør Roger.
4. Er avviket bevisst (f.eks. pause), legg det i `KNOWN` i `homelab_drift_check.py` med en forklaring, i én PR.
5. Kjør vakten på nytt og sjekk at kartet viser grønt eller bare grått:
   `pct exec 130 -- su - hermes -c 'python3 ~/.hermes/scripts/homelab_drift_check.py --no-notify'` (på pc7).

## Blokkert publisering — `homelab-blokkert`

Når en agent ikke får publisert, merget eller deployet noe, skal den melde det her i stedet for å stoppe stille.

| Kommando (på pc6 eller CT120) | Hva |
| --- | --- |
| `homelab-blokkert meld "<hva>" "<rute prøvd>" "<nøyaktig feil>" --av <agent>` | Ny sak. Vises som **kritisk** («⛔ Blokkert publisering») i drift-vakten og øverst i kartet |
| `homelab-blokkert liste` | Åpne saker med id |
| `homelab-blokkert løst <id> "<hvordan>"` | Lukk saken når publiseringen er fullført |

Sakene ligger i `CT120:/var/lib/homelab-blokkert/blokkert.json` (ingen hemmeligheter). `nettkart-drift` leser filen, og drift-vakten i Hermes tar dem med. Kommandoen oppdaterer drift-JSON med en gang.

## Installasjon (filene i denne mappen er kilden)

Hermes, CT130 på **pc7** (`10.0.0.107`):

| Fil i repoet | Installeres som |
| --- | --- |
| `homelab_drift_check.py` | `/home/hermes/.hermes/scripts/homelab_drift_check.py` (eier `hermes`) |
| `homelab-drift.service`, `homelab-drift.timer` | `/etc/systemd/system/`, deretter `systemctl enable --now homelab-drift.timer` |

`GET /drift` serveres av `homelab_audit_server.py` (port 9118) fra `~/.hermes/state/drift.json`.

CT120 på **pc6**:

| Fil i repoet | Installeres som |
| --- | --- |
| `ct120-nettkart-drift.py` | `/usr/local/sbin/nettkart-drift` (0755) |
| `nettkart-drift.cron` | `/etc/cron.d/nettkart-drift` |

Den skriver `nettkart-drift.json` i webroten `/srv/nettkart/www`. Hermes leser filen via
`http://10.0.0.124:3020/nettkart-drift.json`.

Banneret i kartet (`#drift-banner`) ligger i Gitea-kilden, jf. `PUBLISHING.md`, regel 11.

### homelab-blokkert

```sh
# CT120
install -m 755 homelab-blokkert /usr/local/sbin/homelab-blokkert
# pc6-verten (videresender til CT120)
install -m 755 homelab-blokkert.pc6-wrapper /usr/local/sbin/homelab-blokkert
```

## Ny måling ved publiseringsovergang
Når CT120-rapporten viser map:dirty, map:unpushed eller map:live-differs, måles den på nytt via samme CT120-kontroll og dokumentert lesende Hermes/SSH-rute. Maksimalt fem målinger med to sekunders pause hindrer at et mellomøyeblikk mellom commit, push og atomisk publisering blir et langvarig rødt funn. Vedvarende avvik, ugyldig/gammel rapport og feil i ny måling beholdes som kritiske. Andre funn og terskler endres ikke; ingen kartkilde eller publisering rettes av målingen.

## Kloner som bare ligger bak
Merger Claude/Codex/n8n fra andre kloner (f.eks. pc6), blir CT130-klonen liggende bak til Hermes neste gang får en køoppgave. Drift-vakten gjør da selv `git merge --ff-only origin/main` når klonen er ren, står på `main` og har 0 egne commits. Varsel (`clone-drift`) gis bare når noe faktisk må ses på: annen gren, ucommittede endringer, egne commits, eller spoling som feiler (`clone-ff`).

### n8n-workflow og Compose er ulike leveranser

En endret eksport under pc8-ct310-n8n/workflows/ fritas bare fra Compose-avvik når GitHub-eksporten på eksakt main-commit matcher n8n APIets nodes, connections og settings; workflowen må være aktiv, siste versionId må være activeVersionId, og activeVersion må inneholde identiske publiserte nodes/connections. Utkast, inaktiv workflow, API-feil og innholdsforskjeller forblir røde. Docker/Compose-filer fritas aldri. Ingen workflow oppdateres og ingen stack restartes av denne kontrollen. Tester: python3 pc7-ct130-hermes/drift-vakt/test_drift_n8n.py.
