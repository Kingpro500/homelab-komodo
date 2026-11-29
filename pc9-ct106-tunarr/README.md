# Tunarr — pc9 CT106 (10.0.0.122:8005)

| | |
|---|---|
| **Komodo-server** | `pc9-ct106-tunarr` (systemd-Periphery, `connect_as` i `/etc/komodo/periphery.config.toml`) |
| **Komodo-stack** | `pc9-ct106-tunarr`, `project_name = tunarr` |

Egen Tunarr-worker, uavhengig av Tunarr på pc6 (CT250). Konfigurasjon i
`/opt/tunarr/config` på verten.

## Mediestiene må bli stående

De seks stiene under `/media` (`/media/james-bond` osv.) er det Tunarr lager kanaler av.
Siden 29. nov 2026 er de **symlenker** i CT-ens rotfilsystem inn i `/tower`, som er
hele Tower-media-delingen (CT106 mp0 `/mnt/pve/Tower-media` → `/tower`, ro). Containerne
binder `/tower` og `/media`. Tidligere var hver mappe en egen PVE-bind (mp0–mp5);
`james-bond` ble «Stale file handle» da Unraid endret mappens NFS-fileid (03:47
29.11), mens binds av delingsroten leges selv. Bind aldri undermappene direkte igjen.

Symlenkene (opprettes i CT-en, eies av root):

| `/media/…` | → `/tower/…` |
|---|---|
| `james-bond` | `3 Folder Emby/James Bond` |
| `adam-carolla` | `YouTube/shows/Adam Carolla` |
| `powerful-jre` | `YouTube/shows/PowerfulJRE` |
| `autotopnl` | `YouTube/shows/AutoTopNL` |
| `harrys-garage` | `YouTube/shows/Harry's garage` |
| `theo-von` | `YouTube/shows/Theo Von` |
 Fram til 12. nov 2026 manglet de i denne filen,
mens de lå i Komodos vertsfil — stacken kjørte altså ikke det som sto i Git.
Blir de borte, mister kanalene filene sine.

Stale NFS overvåkes av stacken `pc9-ct106-nfs-health` i samme CT (stat + listing;
varsler, men remounter eller restarter ingenting) og av n8n *Media health*
(`pc6-media-recovery`, lister og leser en fil; kan reboote CT106, maks 2/døgn).

## Hvorfor bildet er festet

`image` står fast på `2026.9.3`. `latest` ødela artwork i 2026.10.3.

## Deployer du denne, må du deploye nfs-health etterpå

`tunarr-nfs-health-session-checker` i stacken `pc9-ct106-nfs-health` kjører med
`network_mode: "container:tunarr"`. Når Tunarr gjenopprettes, forsvinner
nettverks-navnerommet den låner: containeren dør med exit 137 og nekter å
starte igjen med `docker start`. Det skjedde her 12. nov 2026.

Rett vei tilbake er å deploye `pc9-ct106-nfs-health` i Komodo etterpå.

## Minnegrensen er verdt et blikk

`mem_limit: 4g` i en CT med 4 GB RAM. Tunarr kan altså i prinsippet spise alt
minnet i CT106 og ta med seg naboene. Ikke endret 12. nov 2026 — det er Rogers
avgjørelse om grensen skal ned eller CT-en opp.
