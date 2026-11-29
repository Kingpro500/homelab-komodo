# Roon Server — pc9 CT 220

- **CT:** 220 on pc9 (stopped, `onboot: 0`)
- **Address:** `10.0.0.125`
- **Network:** host mode inside its dedicated LXC so Roon LAN discovery and multicast work normally.
- **Music:** CT220 mp0 binds the whole share `/mnt/pve/Tower-media` read-only as `/media`; the container binds `/media:/media:ro`. Set Roon's storage folder to `/media/z Music` (was `/music` before 2026-11-29). Never bind a Tower-media subfolder: it goes «Stale file handle» when Unraid changes the folder's NFS fileid (see `pc9-ct114-navidrome/README.md`).
- **Backup bind (mp1) is still a subfolder** (`z downloads/roon` → `/backup`, rw) and can go stale the same way; a reboot of CT220 heals it.
- **Roon app state:** `/opt/roon/app` and `/opt/roon/data` in the CT.
- **Backups:** Tower's existing Roon backup folder is mounted at `/backup` read-write.

Komodo variables required: `ROON_APP_PATH`, `ROON_DATA_PATH`, `ROON_BACKUP_PATH`, and `TZ` (`ROON_MUSIC_PATH` is no longer used).
