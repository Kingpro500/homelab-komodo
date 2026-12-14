# UISP — pc7 CT124

Verified 14 December 2026. Proxmox/Periphery/Komodo server: `pc7-ct124-uisp`. Stack and run directory: `pc7-ct124-uisp`. Existing Compose project `pc9-ct124-uisp` is intentionally retained to preserve network/container identity.

Application data is bind-mounted from `/opt/uisp/data` to `/config`, using an absolute bind with `create_host_path: false`. It was moved atomically on the same filesystem out of the old Git checkout, preserving inode/owner identity. Do not put databases back into a Git checkout. No application image upgrade was performed.

A verified cold essential-data archive is retained on protected Tower storage. Safe proof reference: CT130 `~/.hermes/state/uisp-essential-backup-proof.json`; protected stack/container configuration backups are separate. Never publish their contents or credentials. Stored firmware files are excluded from essential backup, consistent with Ubiquiti's normal backup scope.

The user explicitly requested deletion of the local firmware cache. 114 stored firmware files (4,762,963,364 bytes) were deleted. PostgreSQL, configuration and backup file metadata were checked unchanged during deletion. This did not flash, reset, or delete firmware on managed devices. The cache is `/opt/uisp/data/unms/firmwares`.

UISP's setting `allowAutoUpdateUbntFirmwares` is labelled **Download Latest Firmware** in the running UI. It is separate from Auto Update Scheduler. Automatic firmware pre-download remained enabled because changing it was offered as a separate choice; files were purged again after the final controller restart. The application may refill its cache while this setting remains enabled.

Controller endpoint: `https://10.0.0.195` (`uisp.lan.local`). API base `/nms/api/v2.1`; credential reference only: `UISP_TOKEN` with header `x-auth-token`. Read-only API inventory returned two managed-device records. This is a controller inventory result, not a direct device reachability test.
