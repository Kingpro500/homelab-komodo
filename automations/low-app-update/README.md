# Low-critical app updates

The n8n workflow calls the fixed PC6 coordinator; static profiles determine the node, running CT, container, compose source and exact mounts. No arbitrary command or path is accepted. Existing Dozzle and Speedtest Tracker pilots retain separate schedules.

Manual authenticated POST `/webhook/low-app-auto-update` accepts `{app,mode}` with allowlisted apps and `rehearse`, `apply` or `enable`. `all/daily` runs only enrolled apps sequentially. Daily schedule: 07:00 Europe/Oslo. Enrollment requires a published rehearsal with a verified image archive, offline app-data archive, healthy candidate, controlled rejection, exact data restoration, original image health, unchanged neighbours, and a later successful apply. A current image is not restarted by apply. Same-image rehearsal intentionally recreates the target and tests restore; it is not described as a version upgrade.

Private backups stay root-only in each CT under `/var/backups/low-app-update`; configuration or credential contents never enter the map or Git. Full data is snapshotted while only the target is stopped. Candidate data is quarantined during restore, never deleted. Image identity and OCI archive blobs, data file hashes/owners/modes, SQLite integrity, app HTTP/process health, runtime mounts/ports/access and neighbour IDs/start times are checked. No OS package updates or global Docker prune occurs. Preflight rejects shared writable data, network-namespace dependencies, active configured alerts, stale source, stopped guests, insufficient backup space or red drift.

PC6 private operational proofs/enrollment live in `/var/lib/low-app-update`; map publishing uses only CT120's official publisher with a global publication lock and exact execution-ID readback. n8n throws whenever `ok` or `published` is false, including a deliberately rejected rehearsal whose rollback passed. Failures never silently enable an app.

Source is installed as `/usr/local/sbin/low-app-update.py`, `low-app-update-engine.py`, `low-app-map-publish.py`, and `low-app-profiles.json` on PC6; engine and profiles in approved target CTs. The forced SSH wrapper allows only the fixed profile/mode/execution-ID forms.
