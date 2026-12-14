# Seerr CT210 controlled security patch
Installed publisher image v3.5.1. Latest publisher release v3.5.2 verified 14 December 2026:
https://github.com/seerr-team/seerr/releases/tag/v3.5.2
Fixes GHSA-g9pp-m4jq-g5jr, GHSA-849x-56wc-5rrv and GHSA-5jqc-qgm4-c26c.
Fixed profile seerr-210 preserves the existing seerr project, named container, ports, timezone, init, all capabilities removed, no-new-privileges, existing external network and sole config bind.
The private config contains the application's SQLite database; back up offline, verify every file and SQLite integrity, archive/verify original image, exercise candidate rejection and actual old-data/image restoration, then apply exactly that qualified candidate and enroll daily.
Other CT210 containers are identity/image/start-time witnesses and must remain unchanged. Do not update databases or media managers as dependencies.
Canonical pinned source must be aligned after qualification with automatic unqualified deployment disabled, then read back exact target image and unchanged neighbors.
CT250 normalization attempt337185 changed nothing: Docker ps lists two failed NFS helpers as running, but inspect State.Running=false after old ENOSPC. Keep this separate from the Compose package update; do not hide the health failure or repeat the same failed qualifier.
