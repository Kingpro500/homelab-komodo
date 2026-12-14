# Hermes tilgangsmatrise (verifisert live 2026-11-10)

Test kjørt av Hermes (bruker `hermes` på hermes-verten, uid 1000). Kun variabelNAVN fra `.env` er lest, aldri verdier. Oppdater datoen når du re-verifiserer.

## Lokalt (hermes-verten)
- Bruker `hermes`, **ingen sudo** (`sudo: command not found`). Verktøy: git, python3, node, curl, jq. Ikke docker, gh.
- Lokal dockctl/audit-tjeneste lytter på :9118 (python3). `/health` med `AUDIT_TOKEN` -> `{"ok":true,"service":"homelab-audit"}`.

## SSH (nøkkel `~/.ssh/id_ed25519_hermes`, MÅ angis med `-i ... -o IdentitiesOnly=yes`)
| Node | IP | root | hermes | sudo |
|---|---|---|---|---|
| pc8 | 10.0.0.102 | OK | OK | ingen sudo installert |
| pc9 | 10.0.0.103 | OK | OK | hermes: NOPASSWD kun /usr/sbin/pct; root ALL |
| pc1 | 10.0.0.112 | OK | - | root |
| pc6 | 10.0.0.120 | OK | - | root |
| pc7 | 10.0.0.107 | OK | - | root |
- Alle 5 noder i samme cluster (pve 9.2). `ct-new`, `ct-komodo`, `ct-periphery-*` ligger i /usr/local/sbin på pc8 og pc9.
- Vanlig `ssh hermes@ip` uten `-i` feiler (ingen standardnøkkel, ingen ~/.ssh/config). Det er ikke et reelt tilgangsproblem.
- Sporadisk "Connection reset" på port 22 ved mange raske forbindelser (rate-limit). Vent og prøv igjen.
- Andre nøkler i ~/.ssh: `ct130_komodo`, `komodo_core_temp`, `media_recovery`, `netalertx_leases`. Testet mot Unraid(.101), pc8, pc9, OPNsense(.1), Komodo(.117), n8n(.119), HA(.7) som root og hermes: **ingen treff**. Mål ukjent (sannsynligvis enkelt-CT-er).

## API-er (variabelnavn i ~/.hermes/.env -> HTTP-status, live)
| Tjeneste | Variabler | Resultat |
|---|---|---|
| Proxmox | PROXMOX_URL/TOKEN_ID/TOKEN_SECRET (10.0.0.102:8006) | 200, ser alle 5 noder. Token er PVEAdmin, ikke root@pam (kan ikke sette keyctl=1; bruk SSH root) |
| Emby (CT200 pc6, 10.0.0.150:8096) | EMBY_API_KEY | 200. Standby: CT203 på pc9 |
| Home Assistant 10.0.0.7:8123 | HASS_URL/HASS_TOKEN | 200 |
| n8n 10.0.0.119:5678 | N8N_URL/N8N_API_KEY | 200 |
| OPNsense 10.0.0.1 | OPNSENSE_URL/API_KEY/API_SECRET | 200 (basic auth; leseendepunkter krever POST+JSON) |
| Unraid 10.0.0.101 | UNRAID_URL/UNRAID_API_KEY | 200 (GraphQL, x-api-key) |
| Komodo 10.0.0.117:9120 | KOMODO_ADDRESS/API_KEY/API_SECRET | 200 (POST /read, X-Api-Key + X-Api-Secret) |
| GitHub | GITHUB_TOKEN | 200. Scopes: repo, workflow, delete_repo, admin:org, admin:repo_hook, admin:public_key, admin:gpg_key, admin:enterprise, delete:packages, write:packages, codespace, gist, project, audit_log. Bred, bruk med omhu. `Kingpro500/homelab-komodo` lesbar |
| OpenRouter | OPENROUTER_API_KEY | 200 |
| OpenAI | OPENAI_API_KEY | 200 |
| dockctl/audit :9118 | CONTROL_TOKEN_DOCKCTL, AUDIT_TOKEN | audit-health 200. Kontroll-token ikke brukt |
| LM-server 10.0.0.133:11434 | LM_BASE_URL/LM_API_KEY | **Nede/ikke nåbar (timeout)** |
| Browserbase | BROWSERBASE_* (kun innstillinger) | Ingen API-nøkkel i .env. Ikke brukbar |
| OPENCODE_GO_API_KEY | | Ikke testet |

## Tessera-skjermer (lagt til 2026-11-20)
Hermes styrer flisene og innstillingene på Tessera-skjermene med `HASS_URL`/`HASS_TOKEN` (HA-hendelsene `esp_screens_*` og vanlige HA-entiteter). Bygging og OTA går gjennom VM100-ruten via pc9 (`qm guest exec 100`). Alt står i [`tessera-screens-runbook.md`](tessera-screens-runbook.md). Ikke verifisert fra Hermes selv ennå; HA-tokenet svarer 200.

## Mangler / begrensninger
- Ingen sudo lokalt. Root er kun via SSH til Proxmox-nodene.
- API-token kan ikke opptre som root@pam.
- Ingen SSH-tilgang bevist til Unraid, OPNsense, Komodo-host, n8n, HA (kun API). CT-er nås via `pct exec` fra node-root.
- LM-server (10.0.0.133) svarer ikke.
- Browserbase mangler nøkkel; ingen GUI/nettleserstyring utenom desktop-preview.
- Hemmeligheter som ikke ligger i .env. Subagenter kan ikke spørre brukeren.

## Gitea / nettverkskart (verifisert live 2026-11-11)
- Gitea 10.0.0.176:3000 (CT118 pc6, running): web 200, repo krever innlogging (anonym 404, `git ls-remote` uten creds feiler). Hermes har INGEN Gitea-variabler i `.env`; tilgang går via pc6-ct120-monitoring (`/etc/nettkart/git-credentials`, `gitea-sync.token`), kun root på pc6.
- pc6-ct120-monitoring (CT120 på pc6, 10.0.0.120; kartets arbeidskopi + nettkart-publish): `/opt/moved-services/nettkart-repo` ren, i synk med origin/main (v2.214), `git fetch` OK. `/usr/local/sbin/nettkart-publish` finnes og er kjørbar. Ikke kjørt (ville publisert); ingen dry-run-flagg.
- Live 10.0.0.124:3020 viser v2.214 (lik repo), PUBLISHING.md 200.
- Regler: se skill `nettverkskart-vedlikehold`, live PUBLISHING.md, GitHub AGENTS.md/docs/ACCESS-RUNBOOK.md. Kun kart + daily-report i Gitea, alt annet i GitHub.

## Sånn re-verifiserer du
SSH: `ssh -i ~/.ssh/id_ed25519_hermes -o IdentitiesOnly=yes -o BatchMode=yes root@<ip> id -un`. API: `set -a; . ~/.hermes/.env; set +a` og curl mot URL-ene over; skriv aldri ut verdier.

## Hermes-kø (lagt til 2026-11-14)
- `~/.hermes/ko.env` (variabel `KO_TOKEN`, 0600): token for n8n-webhooken `hermes-ko`. Samme verdi ligger i n8n-credentialen `hermes-ko token`.
- `hermes-ko.timer` kjører `~/.hermes/scripts/hermes_ko.py run` hvert 2. minutt som `hermes`, med `--yolo`. Se `pc7-ct130-hermes/hermes-ko/README.md`.

## Hermes-kø (lagt til 2026-11-14)
- `~/.hermes/ko.env` (variabel `KO_TOKEN`, 0600): token for n8n-webhooken `hermes-ko`. Samme verdi ligger i n8n-credentialen `hermes-ko token`.
- `hermes-ko.timer` kjører `~/.hermes/scripts/hermes_ko.py run` hvert 2. minutt som `hermes`, med `--yolo`. Se `pc7-ct130-hermes/hermes-ko/README.md`.


### Dozzle oppdateringspilot
Eksisterende n8n/Hermes-rute er avgrenset utvidet til fast Dozzle-operasjon på CT340. Bare apply/rehearse og numerisk execution-ID tillates; ingen vilkårlige kommandoer, ny port eller credential. Daglig06:15 Europe/Oslo etter verifisert backup/helse/rollback. Faktiske bevis329409,329413,329431 og trygg stopp beskrives i docs/ACCESS-RUNBOOK.md og automations/dozzle-update-pilot/README.md.


### Speedtest Tracker oppdateringspilot
Samme eksisterende autentiserte n8n/Hermes-rute, snevert utvidet til kun speedtest-update-pilot apply/rehearse med numerisk execution-ID på CT120. Daglig06:35 Europe/Oslo etter verifisert image+data-backup, helse og faktisk gjenoppretting. Ingen ny credential, port eller generell shell. Faktiske bevis329572/329584/329594 og trygg stopp beskrives i docs/ACCESS-RUNBOOK.md.


## Low-critical app update route — verified 13 December 2026

- n8n workflow `6W6tj02t4cm4cFfv`, daily 07:00 Europe/Oslo; authenticated POST `/webhook/low-app-auto-update` on the existing CT310 n8n endpoint. Reuses the protected Homelab Audit Header credential; never print/export its value into documentation.
- Fixed body fields: allowlisted `app` plus `mode` (`rehearse`, `apply`, `enable`); `all/daily` runs enrolled profiles serially. `watchtower/monitor` can only set the existing controller to monitor-only.
- PC6 forced SSH wrapper calls `/usr/local/sbin/low-app-update.py`; only versioned profiles select node, running CT, Compose service and mounts. Guest engine `/usr/local/sbin/low-app-update-engine.py`; private archives `/var/backups/low-app-update/<profile>`, directories 0700/files 0600.
- Enrollment and safe execution history: PC6 `/var/lib/low-app-update`. CT130 proof `/home/hermes/.hermes/state/low-app-auto-update-proof.json` (0600). Actual schedule test `330283` verified 14/14 publication and health.
- Public status is only the officially published `appversjoner.html#low-app-auto-update`; all writes use CT120's `nettkart-publish`. Existing administrative transport/access rules still apply. This route grants no wildcard updates or authorization to modify excluded infrastructure.

## UISP current route — verified 14 December 2026

Controller: PC7 CT124, `https://10.0.0.195`, `/nms/api/v2.1`. Existing references: PC8 `/root/.config/claude/uisp.env` or local Codex `~/.codex/secure/homelab-uisp.env` (`UISP_TOKEN`, header `x-auth-token`; never print values). Root administrative path remains SSH to PC7 then `pct exec 124`. Stack/run directory `pc7-ct124-uisp`; persistent data `/opt/uisp/data`. Controller `/devices` returned 200 with two inventory records. Direct physical device reachability was not probed by this cleanup.


## CT134 Compose package canary — fixed n8n route

Authenticated POST /webhook/ct-package-auto-update on existing CT310 n8n. Reuses the existing Homelab Audit Header and PC6 forced SSH credential; no new key or general shell. Fixed profile ct134-compose; modes rehearse/apply/enable. PC6 /usr/local/sbin/ct-ops-n8n permits only ct-package-update ct134-compose (rehearse|apply|enable|daily) with a numeric execution ID, invoking scripts/ct-package-update.py. It requires fresh green ct-ops, then installs the reviewed guest engine on PC9/CT134. Only docker-compose-plugin from the official Docker stable APT repository, version family 5, is permitted. Held packages, maintainer scripts, conffiles, triggers, non-regular payloads, unexpected paths and dependency changes are blocked. Original signed .deb and installed file hashes/owners/modes are verified before mutation and on rollback. Container IDs/images/start times remain unchanged. No CT, Docker or application restart is part of this CLI-only canary.

Private state PC6 /var/lib/ct-package-update and CT134 /var/backups/ct-package-update, root-only. Source workflow automations/ct-package-update/workflow.json. Daily 07:35 Europe/Oslo remains gated by successful matching rehearsal/apply and enable; first qualification evidence is published in appversjoner.html#ct-package-auto-update. The route does not authorize other packages, guests, full-upgrade or autoremove.


### Compose package batch scope extension

The existing /webhook/ct-package-auto-update route now accepts only fixed ct132-compose (pc7), ct133-compose (pc8), ct134-compose (pc9), or smokeping-batch/qualify for CT132+CT133. qualify automatically verifies rollback, then applies the exact rehearsed signed candidate and enrolls daily only after successful publication. all/daily is scheduler-only and runs enrolled targets serially. Same credentials and forced SSH route; no new keys or ports. The prior CT134-only restriction describes the initial pilot, not current scope. Other guests/packages remain excluded. Code and proof: automations/ct-package-update/README.md and the published ct-package-auto-update section.


### Current Compose package fleet scope — fixed list

The initial three-CT scope above is superseded by fixed profiles ct104-compose, ct113-compose, ct114-compose, ct116-compose, ct123-compose, ct132-compose, ct133-compose, ct134-compose, ct135-compose, ct210-compose, ct340-compose, ct400-compose. Same n8n workflow S3FNbagwc06VVPWJ, /webhook/ct-package-auto-update and protected credential references. Additional fixed batches compose-batch-a, compose-batch-b, compose-batch-c run three targets each, serially through verified rehearsal, apply and enrollment. Existing smokeping-batch remains CT132/133. all/daily runs only enrolled fixed profiles at 07:35 Europe/Oslo. Fresh actual placement and green ct-ops remain mandatory. No other package, host, CT110/CT200/CT203, VM or stopped guest is authorized by this route. Full profile list, per-target health and audit controls are versioned in automations/ct-package-update/README.md.


## Current 38-profile fleet and explicit empty-workload qualification

This scope supersedes earlier three/twelve-target limits. Fixed targets: ct104-compose, ct113-compose, ct114-compose, ct116-compose, ct123-compose, ct132-compose, ct133-compose, ct134-compose, ct135-compose, ct210-compose, ct340-compose, ct400-compose, ct101-compose, ct109-compose, ct117-compose, ct121-compose, ct122-compose, ct128-compose, ct143-compose, ct154-compose, ct155-compose, ct172-compose, ct215-compose, ct391-compose, ct112-compose, ct115-compose, ct124-compose, ct138-compose, ct139-compose, ct141-compose, ct126-compose, ct127-compose, ct129-compose, ct131-compose, ct136-compose, ct137-compose, ct103-compose, ct111-compose. No Core, Emby, stopped guest, legacy Compose2, CT180 or CT310 package is accepted. Each profile still requires fresh strict green CT readiness and actual placement, current official Docker stable trixie APT without holds/pin masking, original signed package/file validation, actual package restoration and matching candidate installation before daily enrollment. The twelve explicitly diagnosed empty-workload profiles reject any newly running container and check Periphery, clean dpkg and Compose CLI without starting workloads; normal profiles still reject absent workloads. Every container witness, including stopped legacy Periphery, must remain exactly unchanged. This does not start empty apps or qualify their images. Twenty tests verify payload restrictions, exact original metadata and restore, target/node publication, ordered matching enrollment, failure stops, and explicit empty-workload behavior. Daily fleet transport ceiling is 7200 seconds, instead of the initial 1200-second three-target ceiling. Per-target bounded engine/SSH/API checks remain intact. Historical runs are not reclassified by adding profiles. New targets are not declared updated by this source change.

Qualification batches: {"compose-batch-a": ["ct104-compose", "ct113-compose", "ct114-compose"], "compose-batch-b": ["ct116-compose", "ct123-compose", "ct135-compose"], "compose-batch-c": ["ct210-compose", "ct340-compose", "ct400-compose"], "compose-batch-d": ["ct101-compose", "ct109-compose", "ct117-compose"], "compose-batch-e": ["ct121-compose", "ct122-compose", "ct128-compose"], "compose-batch-f": ["ct143-compose", "ct154-compose", "ct155-compose"], "compose-batch-g": ["ct172-compose", "ct215-compose", "ct391-compose"], "compose-batch-h": ["ct112-compose", "ct115-compose", "ct124-compose"], "compose-batch-i": ["ct138-compose", "ct139-compose", "ct141-compose"], "compose-batch-j": ["ct126-compose", "ct127-compose", "ct129-compose"], "compose-batch-k": ["ct131-compose", "ct136-compose", "ct137-compose"], "compose-batch-l": ["ct103-compose", "ct111-compose"], "smokeping-batch": ["ct132-compose", "ct133-compose"]}. Run serially; never replace installed helper source while a coordinator is active. Blocked readiness is not bypassed; independent targets may continue only under drift rules.
