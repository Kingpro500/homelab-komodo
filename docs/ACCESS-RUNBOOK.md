# Homelab access runbook

This is the operational source of truth for Codex access checks. It documents
access paths and verification steps, never secret values. Update it whenever
an integration, host, or credential location changes.

> **Start here:** GitHub access routes and the drift guard are at the top of
> [AGENTS.md](../AGENTS.md). A failing `gh`/`GH_TOKEN` in your own sandbox is
> not a lost homelab route — try the fixed routes listed there first.

> **Verified matrix:** what each agent can actually reach (SSH, APIs, tokens by name only) is in [hermes-access.md](hermes-access.md). Keep both files current: any change to an integration, host, key or credential location must update this runbook and the matrix in the same PR. Re-verify the matrix with read-only tests after infrastructure changes.

## Repository boundary — read first

| Repository | Used for | Nothing else |
| --- | --- | --- |
| **GitHub** `git@github.com:Kingpro500/homelab-komodo.git` | Everything: stacks, automation, scripts, operational documentation and **this runbook** | — |
| **Gitea** `http://10.0.0.176:3000/Kingpro500/nettverkskart.git` | **Only** the network map (`docs/network-map/nettverkskart.html` and its versions) and the monitoring page (`docs/network-map/daily-report.html`), published through `nettkart-publish` on PC6/CT120 (`pc6-ct120-monitoring`) | Do not commit or push anything else there, not even on a branch |

This runbook is maintained **only in GitHub**, at `docs/ACCESS-RUNBOOK.md`
(moved out of `docs/network-map/` on 10 November 2026; that folder no longer exists in GitHub). The Gitea repository still
contains older copies of other files, including a short `ACCESS-RUNBOOK.md`.
Those copies are not authoritative and must not be edited or used as a source.


## Mandatory agent behaviour

1. Read this runbook before saying access is missing or a homelab system is
   unavailable.
2. Use the documented path and perform a safe read-only check first.
3. A missing direct connector does **not** mean the system is inaccessible;
   use the documented SSH, API, or service route.
4. Report an exact failed route only after trying it. Do not ask the user to
   repeat known access details or debate whether an integration exists.
5. Read-only verification is normal diagnostics. Any change, restart, deploy,
   credential rotation, or configuration write still requires a task request.
6. If a publish, merge or deploy still cannot be completed after trying the
   documented routes, start the reply with `⛔ KAN IKKE PUBLISERE:` (what, route
   tried, exact error) and register it at once with
   `homelab-blokkert meld "<what>" "<route>" "<exact error>" --av <agent>` on pc6
   or CT120. It stays critical in the drift guard until
   `homelab-blokkert løst <id>`. Never report work as done when it is only
   committed or pushed to a branch.

## Credential references and scope

Only these local Codex secret references are currently used for homelab
automation. They are unversioned regular files in `~/.codex/secure/`, mode
`0600`, and their values must never be displayed, copied, committed, or put in
NetBox/the network map:

| Reference | Used for | Current audit |
| --- | --- | --- |
| `homelab-netbox.env` | NetBox URL and v2 bearer token | working, 6 November 2026 |
| `homelab-unifi.env` | UniFi Network controller session login | working, 6 November 2026 |
| `homelab-edgeswitch.env` | EdgeSwitch WebUI/SSH login | WebUI and SSH CLI working; internal WebUI API login returns HTTP 403, 6 November 2026 |

Configuration backups stored beside these files are protected operational
artifacts, not credential sources. Do not inspect or publish them.

## OPNsense — pc7, `10.0.0.1`

**Known working path:** Hermes, CT130 on PC6 (`10.0.0.120`). (funn 2026-11-10: CT130 ligger nå på pc7, `10.0.0.107`; rute fra pc6: `ssh root@10.0.0.107` og `pct exec 130`.) The API
credentials are held only in `/home/hermes/.hermes/.env` inside CT130. They
must never be displayed, copied, or committed.

The currently deployed Hermes services use authenticated HTTPS calls to these
read endpoints:

- `/api/diagnostics/interface/getInterfaceStatistics`
- `/api/routes/gateway/status`
- `/api/diagnostics/interface/getArp`
- `/api/diagnostics/log/core/system`

The collector and five-second sampler are active on CT130. Hermes stores its
observations locally in SQLite and exposes safe Prometheus metrics on port
`9130`.

**Required response to an OPNsense request:** do not claim that Codex lacks
OPNsense access merely because there is no direct OPNsense MCP connector or
browser login. Start through Hermes. The API has been live-verified on
4 November 2026. Its credentials also successfully read firewall-rule data;
therefore treat the account as sensitive and do not probe write endpoints
without an explicit change request.

**Known accounts:** `codex-opnsense` is an administrative OPNsense account in
the 5 October 2026 configuration backup. Its credential is not stored in this
repository. `hermes` is the deployed monitoring/API account. Never substitute
or rotate either account without instruction.

## Proxmox — CyberCluster

**Known working path:** the Proxmox MCP integration provides cluster status,
resource list, node overview, guest configuration and recent tasks. It is
read-only. It was live-verified on 4 November 2026.

For host- or container-level diagnostics not exposed by MCP, the documented
route is the managed SSH deployment identity to a Proxmox node, followed by
read-only `pct` diagnostics. Do not mistake the lack of console permissions
for a lack of Proxmox visibility.

**Managed SSH route:** the Codex deployment identity at
`~/.ssh/codex_fleet_deploy` is the administrative transport to Proxmox nodes.
Use `BatchMode=yes`, `IdentitiesOnly=yes`, and an explicit target node, then
use `pct` for a narrowly scoped guest check. It is not a general-purpose
credential store and the private-key material must never be copied or printed.
PC6 (`10.0.0.120`) and its running CT101, CT113, CT120, and CT130 were
live-verified through this route on 6 November 2026.

## SSH access matrix

There are two deliberately different SSH paths. Do not treat a failed
restricted guest login as a failure of the PC6 administrative transport, or
vice versa.

| Target | Address / route | Access level | Verification state |
| --- | --- | --- | --- |
| PC6 Proxmox | `10.0.0.120`, direct managed deployment identity | Administrative transport for explicitly requested node/guest operations; use narrow `pct` diagnostics by default | Live-verified 6 November 2026 |
| CT101 Pi-hole | via PC6 `pct exec 101` | Guest diagnostics through PC6; no claim of a separate direct SSH route | Live-verified 6 November 2026 |
| CT113 Smokeping/ntopng | via PC6 `pct exec 113` | Guest diagnostics through PC6 | Live-verified 6 November 2026 |
| CT120 NetBox/network map | via PC6 `pct exec 120` | Guest diagnostics and the documented NetBox maintenance route | Live-verified 6 November 2026 |
| CT130 Hermes | via PC6 `pct exec 130` (funn 2026-11-10: nå på pc7 — `ssh root@10.0.0.107` fra pc6, så `pct exec 130`) | Guest diagnostics; preferred path for OPNsense and UniFi monitoring | Live-verified 6 November 2026 |
| PC9 / CT106 / CT108 | direct `codex-fleet-readonly` path where installed | Forced-command, read-only diagnostics only; no shell, Docker socket, file reads, restarts, or package management | Historically verified; re-check before claiming a current direct session |
| PVE / CT115 | direct `codex-fleet-readonly` path where installed | Forced-command, read-only diagnostics only | Historically verified; re-check before claiming a current direct session |
| VM100 Home Assistant OS (pc9) | via PC6 `ssh root@10.0.0.103`, then `qm guest exec 100 -- docker exec <container> …` (QEMU guest agent) | Container-level work in HA apps (Tessera/ESPHome builds, OTA, logs); prefer the HA REST API for entity changes. See [`tessera-screens-runbook.md`](tessera-screens-runbook.md) | Live-verified 19–20 November 2026 |
| PC1 | Proxmox visibility through MCP when online | No current SSH claim; node was previously unavailable | Do not infer direct SSH access |
| OPNsense | no SSH route documented for Codex | Use Hermes authenticated API path | API route live-verified 4 November 2026 |
| Tower/Unraid and Windows | no active Codex SSH route documented | Planned only | Do not claim access |

The restricted `codex-fleet-readonly` identity never grants an interactive
shell or state-changing privilege. The managed PC6 deployment identity is a
separate, sensitive administrative route: use it only for the requested task
and prefer read-only checks. Neither private key nor a command line containing
credential material may be printed, copied, committed, or added to NetBox.

## NetBox — CT120 on PC6

**Known working path:** NetBox runs on CT120 (`10.0.0.124`) and is available
at `http://netbox.lan.local:8001/`. It was live-verified on 4 November 2026:
the CT and `netbox-app`, `netbox-worker`, PostgreSQL, and Redis containers
were running, and the correctly addressed HTTP request redirected to login.

**Automation credential:** the local, unversioned file
`~/.codex/secure/homelab-netbox.env` (mode `0600`) contains `NETBOX_URL` and
`NETBOX_API_TOKEN`. The latter is a complete NetBox v2 bearer token for the
`admin` user and has write permission for the requested inventory automation.
Never print, copy, commit, or add either value to NetBox/map documentation.

Safe verification:

```sh
set -a; source ~/.codex/secure/homelab-netbox.env; set +a
curl -fsS -H "Authorization: Bearer $NETBOX_API_TOKEN" \
  "$NETBOX_URL/api/status/"
```

Use NetBox for topology and inventory; do not claim it is unavailable merely
because an API token is not present in the local workspace.

**Container maintenance route:** when an explicitly requested topology change
cannot use the bearer-token route, managed SSH to PC6 followed by CT120's
`netbox-app` Django management context is available. Its superuser configuration
remains inside CT120 and must never be printed or exported. Read current objects
first and make idempotent, narrowly scoped changes. This route created and
verified the UniFi passive mirror topology on 5 November 2026.

## UniFi Network — `10.0.0.196:8443`

**Known path:** the UniFi Network controller is administered at
`https://10.0.0.196:8443/`. Its local Codex-host credential reference is
`/Users/rogerlillefosse/.codex/secure/homelab-unifi.env`; the file is local,
not versioned, and must remain mode `0600`. An administrator user, `admin`,
is configured for Codex use. Never copy the password or other file contents
into this runbook, Git, NetBox, a network map, or chat.

For diagnostics, verify controller reachability and authenticate only when the
task requires UniFi data or changes. Do not mistake an unavailable direct path
from the Codex sandbox for a controller outage: retry through the documented
PC6 route when appropriate. The credential and PC6 route were live-verified
on 4 November 2026 (`HTTP 200`). UniFi configuration changes require an
explicit task request.

**Read-only monitoring path:** Hermes CT130 stores a protected deployment copy
at `/home/hermes/.hermes/unifi.env` (mode `0600`) and runs
`unifi-network-collector` every minute. It reads device, uplink and switch-port
status only, retains health history in its local monitoring SQLite database and
exports safe Prometheus metrics on port `9130`. The deployment was verified on
5 November 2026 through PC9 Prometheus. This path has no UniFi write calls.
PC9 alerts when collection has been unavailable for five minutes or switch
mirror port 4 has no link for two minutes; alerts are diagnostic only.
The same exporter now includes USW port 1/4 error and drop counters; PC9
alerts only on a sustained increase. PC9 independently probes controller HTTPS
on `10.0.0.196:8443` (availability only; the local controller certificate is
not used as a trust anchor for this diagnostic probe).

## Oppdatere Komodo (Core + Periphery)

n8n-arbeidsflyten **Komodo-versjonsvakt** sjekker hver dag kl. 09:20 siste release på
GitHub (`moghtech/komodo`) mot versjonen Core kjører (`http://10.0.0.117:9120/version`) og
sender ett varsel per ny versjon via `homelab-alerts`; det kommer på telefonen i neste varsel-digest (kl. 06/12/18, se `pc8-ct310-n8n/docs/varsel-digest.md`).

Rekkefølge ved ny versjon (Periphery skal aldri være eldre enn Core):

1. **Core (CT110 på pc8):** Core og Core-hostens Periphery bruker taggen `2`
   (`COMPOSE_KOMODO_IMAGE_TAG="2"` i `/opt/komodo/compose.env`), dvs. siste 2.x. Oppdater med

   ```bash
   cd /opt/komodo && docker compose -p komodo --env-file compose.env \
     -f ferretdb.compose.yaml -f compose.performance.yaml pull
   docker compose -p komodo --env-file compose.env \
     -f ferretdb.compose.yaml -f compose.performance.yaml up -d
   ```
2. **Periphery i alle CT-er** – på en hvilken som helst node:

   ```bash
   ct-periphery-update --alle --sjekk   # vis hva som er utdatert
   ct-periphery-update --alle           # oppdater alle til Core sin versjon
   ```

   Skriptet kjører Komodo sitt offisielle `setup-periphery.py --version <Core-versjon>` på nytt
   (beholder config), restarter og krever fersk «Logged in to Komodo Core». Periphery som er
   nyere enn Core røres ikke. Nye CT-er (`ct-new`/`ct-komodo`) får automatisk Core sin versjon.

**Regel:** agenter kjører ikke `ct-new` selv. Gjenbruk en tom, Komodo-registrert CT eller be Roger lage en (se `AGENTS.md`, «Ny CT»).

Kommandoer på nodene (`/usr/local/sbin/`, henter alltid siste commit på `main`):
`ct-new`, `ct-komodo`, `ct-periphery-migrate`, `ct-periphery-update`.

## CT-fiks: grunnoppsett og nødretting for Debian-LXC

Brukes på alle nye CT-er før Komodo-registrering, og på eksisterende CT-er som mangler oppdateringer eller har nettverks-/DNS-trøbbel. Trygg å kjøre flere ganger; skriver `OK`/`FEIL` per steg og stopper ikke ved første feil. Kilde: `scripts/ct-fix.sh`.

**Vanlig bruk (én linje, som root i CT-en):**

```bash
printf 'search lan.local\nnameserver 10.0.0.115\nnameserver 10.0.0.118\nnameserver 10.0.0.1\n' >/etc/resolv.conf; command -v curl >/dev/null || { apt-get update && apt-get install -y curl; }; curl -fsSL https://raw.githubusercontent.com/Kingpro500/homelab-komodo/main/scripts/ct-fix.sh | bash
```

DNS satt av skriptet varer til neste CT-omstart. Sett også CT-ens DNS i Proxmox (DNS domain `lan.local`, DNS servers `10.0.0.115 10.0.0.118`), f.eks. `pct set <id> --nameserver "10.0.0.115 10.0.0.118" --searchdomain lan.local` på verten.

**Reserve uten internett/GitHub (lim inn hele blokken):** samme innhold som `scripts/ct-fix.sh`.

```bash
bash <<'CTFIX'
export DEBIAN_FRONTEND=noninteractive
FAIL=0
LOG=/var/log/ct-fix.log
: > "$LOG"
ok(){ printf '  OK    %s\n' "$1"; }
bad(){ printf '  FEIL  %s\n' "$1"; FAIL=1; }
echo "== CT-fiks $(hostname) $(date '+%F %T')"

echo "-- 1. Nettverk"
ip -4 -br addr show scope global
GW=$(ip -4 route show default | awk '{print $3; exit}')
[ -n "$GW" ] && ok "default gateway $GW" || bad "ingen default gateway – sjekk Network i Proxmox"
ping -c2 -W2 10.0.0.1 >/dev/null 2>&1 && ok "OPNsense 10.0.0.1 svarer" || bad "når ikke 10.0.0.1"

echo "-- 2. DNS"
printf 'search lan.local\nnameserver 10.0.0.115\nnameserver 10.0.0.118\nnameserver 10.0.0.1\n' > /etc/resolv.conf
getent hosts komodo.lan.local >/dev/null && ok "lokal DNS (komodo.lan.local)" || bad "lokal DNS"
getent hosts deb.debian.org  >/dev/null && ok "ekstern DNS" || bad "ekstern DNS"

echo "-- 3. Disk"
apt-get clean
USE=$(df --output=pcent / | tail -1 | tr -dc 0-9)
[ "$USE" -lt 90 ] && ok "rotdisk ${USE}% brukt" || bad "rotdisk ${USE}% full – utvid disken eller rydd før oppdatering"

echo "-- 4. Reparer og oppdater pakker (logg: $LOG)"
APT="apt-get -qq -o Dpkg::Use-Pty=0 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
step(){ local msg="$1"; shift; if "$@" >>"$LOG" 2>&1; then ok "$msg"; else bad "$msg – siste linjer i loggen:"; tail -n 15 "$LOG" | sed 's/^/        /'; fi; }
step "avbrutte installasjoner reparert" sh -c "dpkg --configure -a && $APT -f install -y"
step "pakkelister hentet" $APT update
step "alle pakker oppdatert" $APT full-upgrade -y
step "verktøy installert (curl jq dig ping nano htop)" $APT install -y curl jq ca-certificates dnsutils iputils-ping nano htop
step "ubrukte pakker fjernet" $APT autoremove -y

echo "-- 5. Tidssone"
ln -sf /usr/share/zoneinfo/Europe/Oslo /etc/localtime
echo Europe/Oslo > /etc/timezone
ok "tidssone Europe/Oslo, klokka er $(date '+%T')"
locale -a 2>/dev/null | grep -qiE "^(en_US\.utf-?8)$" || { echo "LANG=C.UTF-8" > /etc/default/locale; export LANG=C.UTF-8; ok "locale C.UTF-8 (en_US.UTF-8 finnes ikke)"; }

echo "-- 6. Kontroll"
curl -fsS -m10 -o /dev/null https://deb.debian.org && ok "HTTPS ut på internett" || bad "HTTPS ut feiler"
if command -v docker >/dev/null; then
  systemctl is-active --quiet docker && ok "Docker kjører" || bad "Docker kjører ikke"
  docker ps --format '        {{.Names}}: {{.Status}}'
fi
[ -f /var/run/reboot-required ] && echo "  MERK  omstart anbefalt – kjør 'pct reboot <id>' fra verten"
[ "$FAIL" = 0 ] && echo "== ALT OK" || echo "== NOE FEILET – lim inn utskriften til Claude"
CTFIX
```

## EdgeSwitch 8 — `10.0.0.190`

**Known path:** management is HTTPS at `https://10.0.0.190/` (Kea reservation since 2026-11-10; was .32/.19).  The local,
unversioned credential reference is
`~/.codex/secure/homelab-edgeswitch.env` (mode `0600`); it contains only the
URL and login values and must never be displayed, copied into this runbook, or
committed.  Use the management UI or its authenticated API for an explicitly
requested configuration change.  First verify reachability with a safe HTTPS
GET.  NetBox is the inventory record for its management address and topology,
not a credential store.

**Current API status:** the expected new-WebUI route is
`POST /api/v1.0/user/login`, followed by `X-Auth-Token` on read-only
`GET /api/v1.0/device`, `/interfaces`, `/statistics`, and `/system`. On the
6 November 2026 audit, that login returned HTTP 403 and no token. Do not claim
API access is working and do not retry configuration writes through it until
the authentication method or account has been repaired. The HTTPS login page
itself is reachable. A protected pre-upgrade backup exists locally; never
print or inspect its contents in chat.

**Preferred automation route:** direct SSH CLI on TCP/22, using the same local
`homelab-edgeswitch.env` reference. It was authenticated and read-verified on
6 November 2026 with `show version`: ES-8-150W, firmware 1.12.2. Start every
task with display-only CLI commands such as `show version`, `show interfaces`
or `show running-config`; any configuration command requires an explicit task
request and a fresh backup. Do not use the unsupported internal WebUI API for
automation. The switch warns that CLI changes can affect device access, so keep
WebUI and CLI changes deliberate and documented.

**Passive capture quality:** CT113 exposes read-only eth1 kernel counters on
port `9102`; PC9 scrapes them as `passive-capture-interface`. Alerts cover
missing metrics, carrier loss and sustained RX drops. These counters measure
evidence quality for ntopng, not a production-path outage.

## GitHub repository access

The configured `origin` for this repository is
`git@github.com:Kingpro500/homelab-komodo.git`. Read access over SSH was
live-verified on 4 November 2026. A read check does not prove push access;
never test push by creating a throwaway commit. Use the configured GitHub
connector or an explicitly requested normal Git workflow when a write is
needed.

## Gitea network-map source and publication

Gitea at `http://10.0.0.176:3000/Kingpro500/nettverkskart.git` is exclusively
the authoritative source and publisher for the network map. The clean source
is on PC6/CT120 at `/opt/moved-services/nettkart-repo`; publication runs only
through `/usr/local/sbin/nettkart-publish`, which pushes, validates, archives,
and atomically replaces the live map. Gitea read/push and the publisher route
were live-verified on 6 November 2026. Never use this copy to deploy any other
homelab file.

## GitHub source boundary

GitHub (`git@github.com:Kingpro500/homelab-komodo.git`) is the source for all
non-network-map code, stacks, automation, and operational documentation.
Read access was live-verified on 6 November 2026. Do not mix GitHub changes
into the Gitea map publisher, and do not publish an unreviewed dirty worktree.

## Komodo control plane

Komodo Core is hosted on PC9/CT110 (`10.0.0.117:9120`). (funn 2026-11-10: CT110 ligger nå på pc8, samme IP.) Use the managed
Proxmox SSH route for host/container diagnostics. No separate Codex-held
Komodo API credential is currently registered in the local secure-reference
catalog; do not infer the service is unavailable from that fact, and do not
invent or store a credential in this repository. Use the established Komodo
session or an explicitly documented credential reference when an authenticated
operation is requested.

**Verified local API route:** when an administrative Komodo action is requested,
run the request inside Core's trusted CT110 context. The local-login response
is wrapped: the bearer value is `data.jwt`, not a top-level `jwt` or `token`.
Pass that value unchanged as the `Authorization` header to the Core API. A
read-only `POST /read/ListRepos` with `{}` returned HTTP 200 on 6 November
2026. Keep the local admin values and the JWT in process-local variables only;
never print them, put them in a shell history, Git, NetBox, or this runbook.

For a new Komodo server, use the established public-key server registration
flow first. Do not create an onboarding key when the server already has an
accepted Periphery public key. After Periphery reports a successful Core login,
create and deploy application stacks through the Core API or UI from their
versioned GitHub source.

### Stack API procedure and checks

For a requested stack deployment, use the existing Komodo repository resource
and create the Stack through `POST /write/CreateStack`, then start it through
`POST /execute/DeployStack`. Keep all authentication values process-local.
The minimum stack configuration is the target `server_id`, the `linked_repo`,
the branch, `run_directory`, `file_paths`, and an explicit project name.

There are three implementation details that are easy to get wrong:

1. The local-login bearer is the `data.jwt` field and is passed unchanged in
   `Authorization`.
2. `GET /read/GetStack` serializes the database identifier as
   `_id["$oid"]`; `POST /write/UpdateStack` requires that inner text value as
   its `id`, not the JSON object.
3. `file_paths` are relative to the configured `run_directory`. For example,
   a repository source at `pc7-ct124-uisp/docker-compose.yml` with
   `run_directory: pc7-ct124-uisp` must use
   `file_paths: ["docker-compose.yml"]`.

Before declaring a deploy active, verify all of the following: the stack
reports no `info.missing_files` or `info.remote_errors`; the target has the
expected running container; and the service responds on its intended local
endpoint. A successful `DeployStack` acceptance only means Core queued the
operation, not that the service is ready. This procedure and the file-path
correction were verified while deploying UISP to `pc9-ct124-uisp` on
6 November 2026.

## Claude (Cowork) access route

Claude runs in the Claude desktop app (Cowork). Its own cloud/VM sandbox cannot
reach the LAN (`403 blocked-by-allowlist`), so every homelab action goes through
a local MCP server on Roger's Mac mini. **Before saying any access is missing,
check this table and test the listed route.** No secret value is ever printed,
committed or written to NetBox or the map; only the file locations are listed.

### Transport

| Item | Value |
| --- | --- |
| MCP server | `homelab-ssh`, tool `ssh_run`, on the Mac (`~/.local/share/homelab-ssh-mcp/homelab-ssh-mcp.pl`, core Perl + `/usr/bin/ssh`) |
| Installer / source | `~/Documents/claude-homelab/install.sh` (copies the server out of `~/Documents`, which macOS blocks for Claude's child processes) |
| Targets | `pc1` 10.0.0.112, `pc6` 10.0.0.120, `pc7` 10.0.0.107, `pc8` 10.0.0.102, `pc9` 10.0.0.103 (root); guests via `pct exec`, Unraid VM201 via `qm guest exec 201` |
| SSH identity | Claude's own key `~/.ssh/claude_fleet` on the Mac (copy of `/root/.ssh/claude_fleet` on PC8); public key in the cluster-wide `/etc/pve/priv/authorized_keys`. Created 2026-11-09; revoke by removing the `claude-cowork` line |
| Audit | every command and exit code: `~/.local/share/homelab-ssh-mcp/ssh-audit.log` on the Mac |

### Systems and credential references

| System | Address | Route / credential reference | Verified |
| --- | --- | --- | --- |
| Proxmox CLI | all nodes | root SSH above | 2026-11-09 |
| Proxmox API | 10.0.0.120:8006 | Hermes `.env`: `PROXMOX_URL`, `PROXMOX_TOKEN_ID`, `PROXMOX_TOKEN_SECRET` | 2026-11-09 (200) |
| OPNsense API | 10.0.0.1 (VM191 on PC7) | Hermes CT130 `/home/hermes/.hermes/.env`: `OPNSENSE_URL/API_KEY/API_SECRET`; real memory exporter `10.0.0.135:9133` | 2026-11-09 |
| UniFi Network | 10.0.0.196:8443 (PC7 CT115, static; was .132), `unifi.lan.local` | Hermes `unifi.env` (`UNIFI_URL/USERNAME/PASSWORD`) | 2026-11-10 (login 200) |
| EdgeSwitch 8 | 10.0.0.190 (Kea reservation, MAC 74:ac:b9:d0:21:64) | Hermes `edgeswitch.env`; CLI runner `/home/hermes/es-cli.sh` (default host .190) | 2026-11-10 |
| EdgeRouter X (switch, bod) | 10.0.0.191 (static, switch0) via USW Flex 2.5G | GUI login `rogeredgemax` (password held by Roger, not stored); old router config backup PC8 `/root/backups/edgerouter-x/` | 2026-11-10 |
| USW Flex 2.5G 5 | 10.0.0.192 (Kea reservation) | managed by UniFi Network | 2026-11-10 |
| UniFi AC Pro | 10.0.0.193 (Kea reservation) | managed by UniFi Network; device SSH via UniFi site mgmt settings | 2026-11-10 |
| UISP | 10.0.0.195 (PC7 CT124, static; was .17), `uisp.lan.local` | PC8 `/root/.config/claude/uisp.env` (`UISP_URL`, `UISP_TOKEN`, header `x-auth-token`); EdgeSwitch ES-8-150W adopted 2026-11-09 (CLI `service unms key` + `service unms`, saved with `write memory`; config backup in Hermes `/home/hermes/.hermes/backups/`)  Re-adopted 2026-11-10 after IP change (EdgeSwitch + EdgeRouter X). | 2026-11-10 (200) |
| Home Assistant | 10.0.0.7:8123 (PC9 VM100) | Hermes `.env`: `HASS_URL`, `HASS_TOKEN` | 2026-11-09 (200) |
| Emby | 10.0.0.150:8096 (PC6 CT200) | Hermes `.env`: `EMBY_API_KEY` | 2026-11-09 (200) |
| Unraid | 10.0.0.101 (PC6 VM201) | Hermes `.env`: `UNRAID_URL`, `UNRAID_API_KEY` (GraphQL); root shell via `qm guest exec 201` | 2026-11-09 (200) |
| Komodo Core | 10.0.0.117:9120 (PC8 CT110) | `/root/claude-kapi.sh /read/... '{json}'` inside CT110 (logs in with `compose.env` admin, JWT process-local); Hermes `.env` also has `KOMODO_API_KEY/SECRET` | 2026-11-09 |
| n8n | 10.0.0.119:5678 (PC8 CT310) | API key labelled `hermes` in the n8n database / Hermes `.env` `N8N_API_KEY`; header `X-N8N-API-KEY`. Workflows read Proxmox only through the n8n credential «Proxmox inventory read (n8n)»; no tokens in Code nodes (Nettverkskart-vakt moved 2026-11-30) | 2026-11-08 |
| NetBox | 10.0.0.124:8001 (PC6 CT120) | Django shell: `docker exec netbox-app /opt/netbox/venv/bin/python manage.py shell` | 2026-11-09 |
| Network map | Gitea 10.0.0.176:3000 | CT120 `/opt/moved-services/nettkart-repo` + `/usr/local/sbin/nettkart-publish` (credentials in `/etc/nettkart/`) | 2026-11-09 (v2.163) |
| GitHub push | github.com | deploy key `claude-cowork-pc6` (`/root/.ssh/claude_github_deploy` on PC6, clone `/root/claude-work/homelab-komodo`) | 2026-11-09 |
| GitHub PR/merge | api.github.com | fine-grained token PC8 `/root/.config/claude/github.env` (`GITHUB_TOKEN`); Hermes `.env` `GITHUB_TOKEN` (admin) as fallback | 2026-11-09 (#82–#85) |
| Prometheus / Alertmanager | 10.0.0.126:9090 / :9093 (PC9 CT104) | `docker exec` in CT104; silences with `amtool` | 2026-11-09 |
| Pi-hole | .115 (PC6 CT101), .118 (PC9 CT103), .116 (PC1 CT102) | `docker exec` in the CT | 2026-11-08 |
| Uptime Kuma | CT120, PC9 CT106 | `sqlite3 /app/data/kuma.db` in the container | 2026-11-08 |

### Rules for Claude

Read-only verification first. Changes, restarts, moves and credential work only
on an explicit request from Roger. Never delete stacks, servers, containers, CTs
or data because they look unused; ask first. Repository work uses
`agent/claude/<task>` branches and pull requests; the network map is updated and
published after every homelab change.

## Facts merged from the former Gitea runbook copy

These were only in the Gitea copy (commits `1a1751f`, `248cbab`) and are kept
here so that copy can be retired:

- Hermes CT130 also holds secured EdgeSwitch material and runs a read-only
  collector for port health, errors/drops and PoE. It does not change switch
  configuration.
- Hermes' OPNsense route was re-verified on 6 November 2026 with the read-only
  `/api/core/system/status` call; `opnsense_status_sampler_up 1` confirmed the
  runtime sampler.
- Prometheus, rules, targets, alert state and Blackbox probes: PC9/CT104.
  Long-term observability data and correlation: ClickHouse on PC6/CT117.
- Stop rule: if the user says **stop**, terminate running work immediately and
  do not continue credential discovery or configuration changes.


## Network map and NetBox

Use this runbook for agent behaviour and access paths. Use the network map and
NetBox for topology, addresses, ownership, dependencies and service state.
Neither is a secret store. Add a link/reference here when a new management API
or diagnostic route is introduced.

## Tessera ESP32 screens (Home Assistant)

Install, layout, settings, OTA flashing and troubleshooting of the Tessera touch screens
(Stue `10.0.0.3`, Sov 2 `10.0.0.23`) are documented in
[`tessera-screens-runbook.md`](tessera-screens-runbook.md). Tiles are changed through Home Assistant
events (`esp_screens_*`), not through the Tessera HTTP API, which only accepts HA ingress.

## Updating this runbook

Update the relevant section in the same change that adds, removes, or moves a
management path. Include: system, preferred route, credential reference (not
the credential), permitted action level, and a safe verification method.

## Hermes-kø (`hermes-ko`) — n8n til Hermes

Oppgaver til Hermes legges i n8n-workflowen `hermes-ko` (`POST http://10.0.0.119:5678/webhook/hermes-ko`,
Header Auth `X-Ko-Token`). Tokenet ligger i CT130 `/home/hermes/.hermes/ko.env` (0600) og i n8n-credentialen
`hermes-ko token`; det skal aldri vises eller committes. Kjørerne på CT130 (`hermes-ko-infra.timer` og
`hermes-ko-general.timer`, samt de dokumenterte read-only-lane-timerne) henter oppgavene og kjører Hermes med `--yolo`.
Bruk og nødstopp: [pc7-ct130-hermes/hermes-ko/README.md](../pc7-ct130-hermes/hermes-ko/README.md).
Lagt til 14. november 2026.

## Hermes-kø (`hermes-ko`) — n8n til Hermes

Oppgaver til Hermes legges i n8n-workflowen `hermes-ko` (`POST http://10.0.0.119:5678/webhook/hermes-ko`,
Header Auth `X-Ko-Token`). Tokenet ligger i CT130 `/home/hermes/.hermes/ko.env` (0600) og i n8n-credentialen
`hermes-ko token`; det skal aldri vises eller committes. Kjørerne på CT130 (`hermes-ko-infra.timer` og
`hermes-ko-general.timer`, samt de dokumenterte read-only-lane-timerne) henter oppgavene og kjører Hermes med `--yolo`.
Bruk og nødstopp: [pc7-ct130-hermes/hermes-ko/README.md](../pc7-ct130-hermes/hermes-ko/README.md).
Lagt til 14. november 2026.


## n8n — daglig versjonssjekk og publisering (13. desember 2026)

Fast kontrollrute: n8n CT310 -> eksisterende credential `pc6 ct-ops (tvungen kommando)` -> PC6 `ct-ops-n8n` -> allowlist `node-version-check pc6|pc7|pc8|pc9 <numerisk execution-ID>`. Ingen generell shell eller ny port. PC6 bruker eksisterende administrativ SSH-rute for PC7–PC9.

Daglige aktive workflows, Europe/Oslo:

| Node | Workflow-ID | Tid | Faktisk forespørsel / schedule-test |
| --- | --- | --- | --- |
| PC6 | 1oSFCyP72bbiUhqA | 05:45 | 328614 / 328621 |
| PC7 | IGMJIyMNVwGt054n | 05:50 | 328649 / 328661 |
| PC8 | G0FE1Ap3twlaS3Sn | 05:55 | 328665 / 328669 |
| PC9 | vhp9QMCNV4augPSQ | 06:00 | 328679 / 328686 |

Samlet autentisert forespørsel: workflow `T7985afsXnO0OcFQ`, POST `/webhook/all-node-version-check`. Eksisterende n8n-credential `Homelab Audit Header`; aldri legg headerverdien i kart, URL eller dokumentasjon. Webhook svarer straks; ferdigstatus krever n8n `success`, full forventet CT-dekning og identisk execution-ID i alle fire `automatic-versions-pcN`-avsnitt på appversjoner.html. Uautentisert POST er kontrollert til HTTP403.

Samlet faktisk kjøring328698: success,47/47kjørendeCT,115Docker-containere,oppfriskning avAPTmetadata47/47,ingen innsamlingsvarsler. CT200/203 er uttrykkelig ekskludert; stoppede CT-er startes aldri.

Collector installeres fra `scripts/node-version-collector.py` og `scripts/node-version-projects.json` på PC6 /usr/local/sbin. Appversjon leses med fast versjonskommando der tilgjengelig; tidligere direkte kontroll kan gjenbrukes bare ved identisk immutable image-digest. Historisk bekreftet grunnlag finnes i Gitea-kartcommit70dddd4; kartdata kopieres ikke til GitHub. Baseimageversjon er ikke appversjon. DockerHub-tagmetadata og offentlige registryHEAD brukes uten imagepull. Uavklarte oppslag er aldri bevis på siste versjon. Eksisterende sikkerhetsgrader beholdes.

Dette oppsettet oppfrisker pakkelister og rapporterer versjoner/kandidater; det installerer eller oppgraderer ingen pakker eller apper. Publisering går utelukkende gjennom CT120 nettkart-publish, serialisert med en lås. Validator kaster feil ved ok:false, published:false, feil execution-ID eller SSH-feil.

Tilbakeføring: deaktiver de nye workflowene via n8nAPI; gjenopprett helper fra forrige GitHub-kilde gjennom homelab-pr. Ingen credential-rotasjon, containerrestart eller endring av andre workflows er nødvendig.


## Dozzle — avgrenset automatisk oppdatering, verifisert13.12.2026

Kun CT340 på PC6, tjeneste dozzle i pc6-ct340-additional-services-v2. n8n workflow HeZ8w4RxaT3sfI9d har autentisert POST /webhook/dozzle-auto-update-pilot med body.mode apply eller rehearse. Samme eksisterende Homelab Audit Header og pc6 ct-ops (tvungen kommando) brukes; ingen ny credential, port eller generell shelltilgang. Fast SSH-allowlist: dozzle-update-pilot (rehearse|apply) <numerisk execution-ID>. Helper scripts/dozzle-update-pilot.py installeres root-only på PC6 og CT340 /usr/local/sbin.

Daglig apply kl.06:15 Europe/Oslo, kun Dozzle. Før endring kreves fungerende app, verifisert beskyttet backup under CT340:/var/backups/dozzle-update-pilot og ingen Dozzle-avhengigheter/delte nettverksnavnerom. Bare compose pull dozzle og up --no-deps --pull never dozzle brukes. OCI/legacy backupidentitet og blobhash kontrolleres. Ved feil retagges originalt image, eventuelt lastes bildearkivet, og bare Dozzle gjenopprettes og helsesjekkes. Andre container-ID-er/starttider må være identiske. Beskyttede backupkonfigurasjoner og logger skal aldri publiseres.

Faktiske bevis:329409 kontrollert avvisning etter ny v11.6.2, automatisk tilbakeføring til original v11.4.3 og god helse; n8n error er forventet.329413 success normal oppdatering v11.4.3→v11.6.2.329431 success i trigger-modus CURRENT_NOOP uten omstart. Alle resultater publisert automatisk i kartets appversjoner.html. Ingen andre apper har automatisk oppdatering fra denne piloten. Tilbakeføring av oppsettet: deaktiver bare workflow HeZ8w4RxaT3sfI9d; backup beholdes og øvrige versjonsjobber endres ikke.


## Speedtest Tracker — avgrenset automatisk oppdatering, verifisert13.12.2026

Kun speedtest-tracker på CT120/PC6, prosjekt pc6-ct120-monitoring. Eksisterende n8n/Hermes-rute og samme credentials som Dozzle; ny fast allowlist speedtest-update-pilot (rehearse|apply) <numerisk execution-ID>. Root-only scripts/speedtest-update-pilot.py på PC6 og CT120. Ingen ny port, nøkkel eller generell shelltilgang.

Workflow dWq4SNCldjI95WaM, autentisert POST /webhook/speedtest-auto-update-pilot med body.mode apply/rehearse. Daglig apply06:35 Europe/Oslo, kun denne appen. Image lscr.io/linuxserver/speedtest-tracker:latest følger apputgiverens Docker-dokumentasjon. Backup under CT120:/var/backups/speedtest-update-pilot inneholder konfigurasjon, verifisert OCI/legacy image og konsistent offline tar av /opt/speedtest-tracker. Aldri publiser backupinnhold eller logger. Gamle data flyttes til beskyttet karantene ved tilbakeføring; verifisert snapshot pakkes ut i staging og kontrolleres før data og gammelt image gjenopprettes. Ingen appdata slettes automatisk. Minst2GiB ledig plass og kontrollert backupbudsjett gjelder.

Faktiske bevis:329572 kontrollert avvisning etter frisk v1.15.3, gjenopprettet v1.15.1-image og eksakt opprinnelig filtre. SQLite-integritetOK og1464måleresultater bevart; n8nerrorforventet.329584success normalv1.15.1→v1.15.3 med image- og databackup og god helse.329594success i trigger-modus CURRENT_NOOP, uten endret container-ID/image-ID/starttid. Andre containere uendret. Resultater publisert automatisk i appversjoner.html#speedtest-auto-update-pilot.

Tilbakeføring av selve oppsettet: deaktiver kun workflow dWq4SNCldjI95WaM. Dozzle og de øvrige versjonsjobbene beholdes uendret. Kode og prosedyre: automations/speedtest-update-pilot/README.md.


## Low-critical app update route — verified 13 December 2026

- n8n workflow `6W6tj02t4cm4cFfv`, daily 07:00 Europe/Oslo; authenticated POST `/webhook/low-app-auto-update` on the existing CT310 n8n endpoint. Reuses the protected Homelab Audit Header credential; never print/export its value into documentation.
- Fixed body fields: allowlisted `app` plus `mode` (`rehearse`, `apply`, `enable`); `all/daily` runs enrolled profiles serially. `watchtower/monitor` can only set the existing controller to monitor-only.
- PC6 forced SSH wrapper calls `/usr/local/sbin/low-app-update.py`; only versioned profiles select node, running CT, Compose service and mounts. Guest engine `/usr/local/sbin/low-app-update-engine.py`; private archives `/var/backups/low-app-update/<profile>`, directories 0700/files 0600.
- Enrollment and safe execution history: PC6 `/var/lib/low-app-update`. CT130 proof `/home/hermes/.hermes/state/low-app-auto-update-proof.json` (0600). Actual schedule test `330283` verified 14/14 publication and health.
- Public status is only the officially published `appversjoner.html#low-app-auto-update`; all writes use CT120's `nettkart-publish`. Existing administrative transport/access rules still apply. This route grants no wildcard updates or authorization to modify excluded infrastructure.

## UISP current verified route — 14 December 2026

UISP runs on PC7 CT124, `https://10.0.0.195`, API `/nms/api/v2.1`. Begin by checking this controller, then its inventory; never infer the state of an EdgeRouter from an ARP miss or one failed probe. Stack/run directory is now `pc7-ct124-uisp`, with intentionally retained Compose project `pc9-ct124-uisp`. Persistent data is `/opt/uisp/data` outside Git. The former relative checkout bind has been removed.

Credential references only: PC8 `/root/.config/claude/uisp.env`, or Codex `~/.codex/secure/homelab-uisp.env`, `UISP_TOKEN` and `x-auth-token`. The local Codex URL reference still named old `.17`; the confirmed current endpoint is `.195`. Do not expose tokens. GET `/devices` returned 200/two inventory records; GET `/tasks?count=100&page=1` returned 200. This does not assert direct managed-device reachability.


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
