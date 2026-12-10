# Kometa på PC6 CT210

Status 10. desember 2026: En manuelt opprettet Docker-container `kometa` på
CT210 (`10.0.0.128`) er stanset. Den er ikke en Komodo-stakk. Konfigurasjon
og beskyttede nøkkelreferanser ligger lokalt under `/opt/kometa/config`; ingen
hemmeligheter skal legges i Git.

Containeren ble stoppet etter at `KOMETA_RUN=true` sammen med
`restart: unless-stopped` førte til gjentatte kjøringer. Den opprinnelige
antakelsen om kun daglig kjøring var feil. Ikke start containeren på nytt uten
å rette planleggingen og verifisere at prosessen forblir stabil. Ikke endre
Emby uten eksplisitt oppgave. Nettverkskartet er autoritativt for plassering og
viser at tjenesten er stanset og ikke Komodo-administrert.

Radarr på samme CT er en del av Komodo-stakken
`pc6-ct109-media-automation`, med kilden `pc6-ct109-media-automation/` i
GitHub. Navnet er et kjent eldre navn og skal ikke endres som kosmetisk opprydding.
