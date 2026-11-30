# Aqara Zigbee-vakt

Opprettet 30. nov 2026. n8n-ID `H7wBgz05myb1w51E`, aktiv.

**Formål:** finne når og hvorfor gamle Aqara-temperatursensorer (`lumi.weather`, WSDCGQ11LM) faller ut av
Zigbee-nettet (ZHA i Home Assistant, VM100 pc9, Nabu Casa ZBT-2).

## Flyt

1. Hvert 10. minutt: `POST http://10.0.0.7:8123/api/template` med credential «Home Assistant Bearer (n8n)».
   Malen lister alle temperatursensorer med produsent `LUMI` (navn, område, modell, tilstand, `last_reported`).
   Nye eller omdøpte sensorer kommer med automatisk.
2. «Vurder og dedupliser» varsler bare ved overgang:
   - stille: ikke rapportert på over **120 min** (to tapte heartbeats) eller `unavailable`
   - tilbake: rapportert innen 15 min
   - Første kjøring er baseline. Sensorer som allerede var døde, varsles ikke før de har kommet tilbake og falt igjen.
3. Varsel går til `homelab-alerts` (felles kanal, stilletid og digest, se [varsel-digest](varsel-digest.md)).
4. Ved «stille» legges en **read-only** oppgave i Hermes-køen (`kategori: diagnostics`, ressurs `ha:home-assistant`).
   Hermes leser VictoriaLogs (`source:zigbee-monitor`) og HA-historikk og konkluderer: batteri, router/signal,
   sensor eller ukjent. Kontrollkommandoen bekrefter at loggeren har levert data siste 30 min.

## Datakilde for diagnosen

`home-assistant/zigbee-monitor/` (cron på pc9, hvert 5. min, kun lesing) dekoder Xiaomi-heartbeaten (0xFF01) fra
`zigbee.db`: batteri-mV og forelder-router. I tillegg logges rute (relays) og naboer. Linjene sendes til VictoriaLogs
(CT135, 10.0.0.211:9428, 30 dagers retention) og kan vises i Grafana (CT154, 10.0.0.166).

## Gjenoppretting

Importer `workflows/aqara-zigbee-vakt.json`. Credentials: «Home Assistant Bearer (n8n)» og «hermes-ko token»
(ingen hemmeligheter i eksporten). Deaktiver: `POST /api/v1/workflows/H7wBgz05myb1w51E/deactivate`.

Eksport: [workflows/aqara-zigbee-vakt.json](../workflows/aqara-zigbee-vakt.json)
