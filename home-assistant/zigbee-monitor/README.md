# Zigbee-monitor (Aqara-diagnose), pc9

Midlertidig diagnoselogger fra 30. nov 2026 for Aqara-sensorer som faller ut. Kun lesing.

| Fil | Installert som |
|---|---|
| `zmon.sh` | pc9 `/root/zigbee-monitor/zmon.sh`, cron `/etc/cron.d/zigbee-monitor` hvert 5. min |
| `zmon_inner.py` | kjøres i `homeassistant`-containeren via `qm guest exec 100` (leser `zigbee.db` og registre read-only) |
| `zcheck.py` | pc9 `/root/zigbee-monitor/zcheck.py`, sammendrag og DROP-flagg for overvåkede sensorer |

Utdata: `/root/zigbee-monitor/zmon.jsonl` på pc9, og VictoriaLogs CT135 (`source:zigbee-monitor`, strøm per `ieee`).
Felt: `last_seen_min`, `hb_min` (siste Xiaomi-heartbeat), `batt_mV` (heartbeat, ellers cluster 1 attr 0x20), `batt_pct` (cluster 1 attr 0x21 / 2, samme som HA), `hb_parent` (forelder-router fra heartbeat,
tag 0x0A), `route` (relays), `nbr_parent` (fra naboskanning).

Varsling og diagnose: n8n [Aqara Zigbee-vakt](../../pc8-ct310-n8n/docs/aqara-zigbee-vakt.md) → Hermes-kø.

Fjerning: `rm /etc/cron.d/zigbee-monitor` på pc9 (og eventuelt `/root/zigbee-monitor`).
Krever PATH med `/usr/sbin` i cron (rettet 30. nov: uten den fant cron ikke `qm`).
