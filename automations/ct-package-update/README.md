# CT134 Compose-package canary

Only docker-compose-plugin on running green CT134/PC9. The signed Docker stable repository contains both installed 5.7.0 and candidate 5.8.1. No existing maintainer scripts. The helper audits both downloaded packages, blocks scripts/conffiles/triggers, symlinks, unexpected payloads and dependency changes. It backs up the original signed package and installed file hashes/modes/owners, then exercises actual install and exact downgrade without restarting CT, Docker or Smokeping. Health requires Periphery, clean dpkg state, CLI version and readable RRD. All container IDs/images/start times must remain unchanged. This replaces a whole-CT snapshot rehearsal for this restricted CLI-only package; app and OS updates still require their own backup strategy.

Fixed authenticated n8n route /ct-package-auto-update, profile ct134-compose, modes rehearse/apply/enable. Rehearsal deliberately returns error after a verified downgrade. Daily 07:35 Europe/Oslo is gated by successful matching rehearsal/apply and explicit enable. No full-upgrade, autoremove, Docker Engine update or arbitrary package/CT is allowed. Major version 5 only; any new package payload or maintainer scripts require new qualification. Private state /var/lib/ct-package-update and guest /var/backups/ct-package-update. Map published only by official publisher. No credentials changed. Unit policy tests reject unsafe payloads and mismatched original binaries.

Actual canary 14 December 2026: n8n 334807 installed 5.8.1 and deliberately restored 5.7.0, with exact original package-file hashes, owners/modes, healthy Smokeping/Periphery and unchanged container runtime. Apply 334823 installed 5.8.1 and published successfully. No container, Docker daemon or CT was restarted. Native daily enrollment is the next gated step. Reuse this audited CLI-only package class for larger green-CT batches through a reviewed fixed allowlist, preserving the Core/Emby exclusions and per-target backups. This proof does not qualify Docker Engine or full APT upgrades.

## Current fixed batch scope

Targets CT132/pc7, CT133/pc8 and CT134/pc9, all existing green running Smokeping CTs. Webhook profile smokeping-batch with mode qualify runs CT132 and CT133 serially: signed backup and actual rollback, then matching candidate apply and daily enrollment, without chat stops. One n8n execution contains distinct per-target/per-mode evidence. Failed rollback or apply never advances that target. Enrollment uses ordered matching phases, not different numeric execution IDs, and retains the rehearsal proof. First apply is gated by the exact rehearsed candidate version and SHA256. The maximum official stable APT version is checked so an APT pin cannot be mislabeled current. Scheduled all/daily runs only enrolled fixed targets. No other CTs or packages are accepted. This supersedes the pilot-only target limitation above; all original payload and no-restart guards remain.

## Current fixed fleet scope (supersedes the three-CT pilot limit)

- ct104-compose on pc9
- ct113-compose on pc6
- ct114-compose on pc9
- ct116-compose on pc9
- ct123-compose on pc6
- ct132-compose on pc7
- ct133-compose on pc8
- ct134-compose on pc9
- ct135-compose on pc9
- ct210-compose on pc6
- ct340-compose on pc6
- ct400-compose on pc6

Three bounded qualification batches: compose-batch-a CT104/113/114, compose-batch-b CT116/123/135, compose-batch-c CT210/340/400. Already-current CT120 is not reinstalled. Each target still requires fresh green readiness, official latest stable APT without holds/pin masking, signed package/file verification, real rollback, matching candidate apply and published enrollment. The original Smokeping-only pilot guards are preserved on CT132/133/134; CT113 additionally checks its Smokeping RRD. Other fixed targets require running workloads, configured container healthchecks not unhealthy, Periphery, clean dpkg and working CLI. All targets retain exact container-runtime witnesses. No application image, data, service or CT restart is part of this package class. No Core/Emby or stopped guests are accepted. New helpers do not qualify Docker Engine or full APT upgrades. Completed first batch 335154 updated CT132 and CT133 through all stages automatically in 290.632 seconds; results and actual version rows were verified. The nine new targets are diagnosed, not yet declared updated by this source change.
