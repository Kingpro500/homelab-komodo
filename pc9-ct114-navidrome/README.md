# Navidrome — pc9 CT114

- **CT:** 114 on pc9
- **Address:** `http://10.0.0.172:4533`
- **Deployment:** Komodo GitOps from `Kingpro500/homelab-komodo`
- **Data:** `/opt/navidrome/data` by default
- **Music:** `/media/z Music` (`ND_MUSICFOLDER`). CT114 mp0 binds the whole share `/mnt/pve/Tower-media` read-only as `/media`; the container binds `/media:/media:ro`.

Optional Komodo variables:

- `NAVIDROME_DATA_PATH`
- `NAVIDROME_UID` and `NAVIDROME_GID`
- `TZ`

The library must remain outside Git and is mounted read-only.

## Stale NFS (Unraid «fileid changed»)

Do **not** bind a subfolder of Tower-media (e.g. `z Music` -> `/music`), neither as
a PVE mount point nor as a Docker bind. When Unraid changes the folder's NFS fileid
(pc9 kernel: `NFS: server 10.0.0.101 error: fileid changed`, seen 2026-11-28 and
03:47 on 2026-11-29), a bind whose root is that folder becomes «Stale file handle»
while the host mount stays healthy. A bind of the share root heals itself, because
the subfolder is looked up again. Changed 2026-11-29 from `z Music -> /music`.

Guard: n8n *Media health* (every 5 min, `pc6-media-recovery/media_recovery.py`,
`services["navidrome"]`) lists `/media/z Music`, reads one audio file in the LXC and
through the container, and pings the API. After 3 failed runs it may reboot CT114
(max 2/24 h, 30 min cooldown, only if the pc9 host mount is healthy).
