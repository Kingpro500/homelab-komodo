# Low-critical app updates

## Seerr network preflight correction

The Seerr managed profile must use the already existing external Docker network `seerr_default`. The previous `pc6-ct109-seerr_default` value came from rendering the original Compose source without the original `-p seerr` project context; the running container's inspected `NetworkSettings.Networks` contains only `seerr_default`. The update engine now compares every source-intended network name with the exact runtime set before pull, stop, deploy, or any other app mutation. A mismatch, missing network, or extra network fails closed. Rollback never recreates Seerr from candidate Compose: after verified data restore it may start the preserved original container only when its ID, image, mounts, and runtime identity all match.

The n8n workflow calls the fixed PC6 coordinator; static profiles determine the node, running CT, container, compose source and exact mounts. No arbitrary command or path is accepted. Existing Dozzle and Speedtest Tracker pilots retain separate schedules.

Manual authenticated POST `/webhook/low-app-auto-update` accepts `{app,mode}` with allowlisted apps and `rehearse`, `apply` or `enable`. `all/daily` runs only enrolled apps sequentially. Daily schedule: 07:00 Europe/Oslo. Enrollment requires a published rehearsal with a verified image archive, offline app-data archive, healthy candidate, controlled rejection, exact data restoration, original image health, unchanged neighbours, and a later successful apply. A current image is not restarted by apply. Same-image rehearsal intentionally recreates the target and tests restore; it is not described as a version upgrade.

Private backups stay root-only in each CT under `/var/backups/low-app-update`; configuration or credential contents never enter the map or Git. Full data is snapshotted while only the target is stopped. Candidate data is quarantined during restore, never deleted. Image identity and OCI archive blobs, data file hashes/owners/modes, SQLite integrity, app HTTP/process health, runtime mounts/ports/access and neighbour IDs/start times are checked. No OS package updates or global Docker prune occurs. Preflight rejects shared writable data, network-namespace dependencies, active configured alerts, stale source, stopped guests, insufficient backup space or red drift.

PC6 private operational proofs/enrollment live in `/var/lib/low-app-update`; map publishing uses only CT120's official publisher with a global publication lock and exact execution-ID readback. n8n throws whenever `ok` or `published` is false, including a deliberately rejected rehearsal whose rollback passed. Failures never silently enable an app.

Source is installed as `/usr/local/sbin/low-app-update.py`, `low-app-update-engine.py`, `low-app-map-publish.py`, and `low-app-profiles.json` on PC6; engine and profiles in approved target CTs. The forced SSH wrapper allows only the fixed profile/mode/execution-ID forms.

## Verified 2026-12-13

Workflow `6W6tj02t4cm4cFfv` completed actual Schedule Trigger execution `330283` successfully for all 14 enrolled instances. The one-time evening test was removed and permanent `0 7 * * *`, Europe/Oslo, is active. Every instance separately passed a real authenticated request, verified image/data backup, healthy candidate, controlled rollback with exact restored data, and apply before enrollment. Seven instances changed image; seven were already current. Dozzle (06:15, `HeZ8w4RxaT3sfI9d`) and Speedtest Tracker (06:35, `dWq4SNCldjI95WaM`) retain their earlier verified workflows, for 16 instances in total.

| Profile | Before qualification | Current | Rehearsal / apply executions | Apply result |
|---|---|---|---|---|
| it-tools | image 8b8128748339 | 2024.10.22-7ca5933 | 329924 / 329933 | CURRENT_NOOP |
| grovemap | 0.2.1 | 0.2.1 | 329944 / 329952 | CURRENT_NOOP |
| searxng | 2026.11.14-a7128d5d1 | 2026.12.12-24d2ed53d | 329960 / 329968 | UPDATED |
| beszel | 0.21.2 | 0.21.2 | 329975 / 329986 | CURRENT_NOOP |
| flaresolverr | 3.5.2 | 3.5.2 | 330002 / 330013 | CURRENT_NOOP |
| multi-scrobbler | 0.21.3 | 0.21.7 | 330020 / 330030 | UPDATED |
| koito | v0.3.2 | v0.3.2 | 330045 / 330084 | CURRENT_NOOP |
| grafana | 13.3.1 | 13.4.0 | 330091 / 330142 | UPDATED |
| smokeping-132 | 2.9.0-r0-ls189 | 2.9.0-r0-ls194 | 330152 / 330163 | UPDATED |
| smokeping-133 | 2.9.0-r0-ls189 | 2.9.0-r0-ls194 | 330170 / 330179 | UPDATED |
| smokeping-134 | 2.9.0-r0-ls189 | 2.9.0-r0-ls194 | 330189 / 330199 | UPDATED |
| smokeping-113 | 2.9.0-r0-ls194 | 2.9.0-r0-ls194 | 330207 / 330216 | CURRENT_NOOP |
| myspeed | 1.0.9 | 1.0.9 | 330232 / 330243 | CURRENT_NOOP |
| diun | v4.33.1 | v4.34.0 | 330251 / 330259 | UPDATED |

The independent post-update check found all 14 healthy, with fresh, finite slave measurements at the Smokeping master after each slave restart. Slave-local historical RRD files are not a freshness signal: measurement storage is on the master ([upstream architecture](https://oss.oetiker.ch/smokeping/doc/smokeping_master_slave.en.html)). Both previous pilots were also rechecked healthy. All 360 map risk detail blocks remain; an updated image is not automatically cleared of security risk.

Watchtower is verified monitor-only (n8n `330075`), same image, protected backup, all neighbours unchanged. A real health-command rejection in `330064` exercised its rollback. Canonical monitor-only configuration was reconciled with Komodo using **only** `services:["watchtower"]`, with pulls disabled and `--no-deps --pull never`; original stack settings were restored. Do not leave a source-only stack change pending: it blocks map publication through drift. Never deploy the full shared stack to reconcile one service.

MySpeed and FlareSolverr use allowlisted standalone Compose definitions in `low-app-profiles.json` because the old runtime source pointers were missing or incomplete. Their existing project, container identity, ports, environment and data mounts were preserved. No critical service or OS package was included. The map contains per-service eligibility/reasons for 114 inventory entries.

Protected proof: CT130 `/home/hermes/.hermes/state/low-app-auto-update-proof.json`, mode 0600. Operational configuration backups never enter Git or the map. Backup budget/space checks fail closed and do not automatically delete archives. Negative regression checks also verified that rejected work marks cannot reach an app update and failed publication cannot leave an app enrolled.

### Corrected rollback dispatch after PR554
A normal force-recreate removes the original container ID. The validated Compose rollback MUST remain available in that case after restoring the original image/data. Direct start is only the faster branch when the exact original container still exists unchanged. The previous absolute no-Compose-fallback restriction is superseded. Eighteen behavioral regression tests cover live network identities, mismatch rejection, preserved originals and genuinely recreated/missing originals. Source-only tests are followed by a real n8n qualification before Seerr enrollment.

## NetAlertX (CT340, `netalertx-340`)

Fixed profile for `ghcr.io/netalertx/netalertx:latest` (previous `:26.10.0` allowed). The only RW backup root is `/opt/netalertx` (appdata ~11 MB, ext4). Health is HTTP on port 20211 (follows the redirect to `devices.php`, identity `NetAlertX`) plus Docker health.

NetAlertX runs with `network_mode: host`. The engine allows this only for profiles listed in `HOST_PROFILES` that set `network_profile: host`. Source and actual `HostConfig.NetworkMode` must be `host`, the only attached network must be `host`, and its `NetworkID` must equal `docker network inspect host`. No ports or networks may be declared. All other profiles keep the bridge guard (host/none/container modes rejected). Env, caps, mounts, read-only root, user and published ports are still compared against the running container; rollback restarts only the target.

Entries in the n8n validator and forced-SSH `ALLOWED` are exactly `netalertx-340` with `rehearse|apply|enable|qualify` and a numeric execution ID. Not enabled for daily runs.

- alertmanager-104: eksakt eksisterende Compose-prosjekt og tjeneste; bare image overstyres til prom/alertmanager:latest. Eksisterende navngitt datavolum sikkerhetskopieres og tilbakeføres; konfigurasjonen er skrivebeskyttet. Naboer berøres ikke. Kvalifisering i faktisk n8n-kjøring kreves før daglig innmelding.

- semaphore-109: eksplisitt tomannsgruppe med Semaphore og den eksisterende eksklusive PostgreSQL 17-containeren. Begge datasett tas offline til verifisert arkiv og ferdig kontrollert restore-staging. PostgreSQL startes med samme container/image, uten pull eller oppgradering. Første tilbakeføringsprøve krever ingen planlagte oppgaver og ingen aktive jobber; daglig kjøring venter ved aktive jobber. Bruker-, prosjekt-, nøkkel-, mal- og jobbidentiteter kontrolleres. Bare øvrige containere inngår i nabo-vitnene; databaserestarten rapporteres separat. Faktisk n8n-kvalifisering må bestås før daglig aktivering.
