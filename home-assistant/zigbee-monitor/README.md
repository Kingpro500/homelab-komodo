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

## Vern for Termostat B (ovn lite soverom), 1. des 2026

Bakgrunn: ved re-paring av 105 Sov1 (Aqara T1) leverte ZHA først en falsk **0,0 °C**. Termostat B (generic_thermostat) slo på `switch.b_stikk`, og ovnen sto på i 72 min (00:06–01:18), fordi T1 bare rapporterer ved endring.

Laget i HA via API (UI-hjelpere, ikke YAML):
- **Template-sensor** `sensor.105_sov1_temp_filtrert` («105 Sov1 temp filtrert»): speiler `sensor.103_benjamin_temp_aq_temperatur`, men ignorerer 0/≤5 °C og ikke-numeriske verdier (beholder siste gyldige verdi).
- **Termostat B** (config entry `01K3H2PFSTMPTKHWRE75P2943H`) har nå `target_sensor: sensor.105_sov1_temp_filtrert` (var den rå sensoren).
- **Automasjon** `vern_termostat_b_stille_sensor`: slår av `switch.b_stikk` og lager en varsling hvis rå-sensoren ikke har rapportert på **30 min**, er utilgjengelig eller viser ≤5 °C mens ovnen står på.

Tilbakestilling: sett target_sensor tilbake i Termostat B-alternativene, og slett hjelperen og automasjonen.
Termostaten «stue» (`sensor.100_stue_aq_temperatur`, gammel lumi.weather) har ikke dette vernet ennå.

## 2026-12-17: ZHA-skjema v17
HA 2026.12 (ca. 8. des.) migrerte `zigbee.db` fra `*_v16` til `*_v17` (`devices` → `zigbee_devices_v17`). zmon leste de gamle tabellene og logget frosne verdier i 9 dager uten å feile. `zmon_inner.py` bruker nå v17. `zcheck.py` faller tilbake til `nbr_parent` (naboskapstabellen) for forelder, og skriver `DROP ALLE STILLE` hvis alle sensorer samtidig er stille, som tegn på nytt skjemabytte.
