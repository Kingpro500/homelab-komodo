# Kometa på PC6 CT210

Status 10. desember 2026: Kometa kjører på CT210 (`10.0.0.128`) i
Komodo-stakken `pc6-ct210-kometa`, med kilde i `pc6-ct210-kometa/`.
Konfigurasjon og beskyttede nøkkelreferanser ligger lokalt under
`/opt/kometa/config`; ingen hemmeligheter skal legges i Git.

Den opprinnelige containeren ble stoppet etter at `KOMETA_RUN=true` sammen med
`restart: unless-stopped` førte til gjentatte kjøringer. Den opprinnelige
antakelsen om kun daglig kjøring var feil. Den nye stacken benytter
`KOMETA_TIMES=04:30` og kjører uten `KOMETA_RUN`. Den gamle containeren er
beholdt stanset som `kometa-legacy-stopped` for tilbakerulling. Ikke endre
Emby uten eksplisitt oppgave. Nettverkskartet er autoritativt for plassering.

Radarr på samme CT er en del av Komodo-stakken
`pc6-ct109-media-automation`, med kilden `pc6-ct109-media-automation/` i
GitHub. Navnet er et kjent eldre navn og skal ikke endres som kosmetisk opprydding.
