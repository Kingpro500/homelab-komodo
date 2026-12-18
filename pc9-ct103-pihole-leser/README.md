# pc9-ct103-pihole-leser — skrivebeskyttet Pi-hole-leser

Komodo-stack på serveren for CT103 (pc9, reserve). Gir DNS-oppslag fra Pi-hole videre til
nettbruk-aggregatoren i `pc6-ct120-web` (`nettbruk/`), som lager
`http://10.0.0.124:3020/nettbruk/`.

- Egen stack etter Rogers valg 18.12.2026, så Pi-hole-stacken aldri deployes på nytt for dette.
- Volumet `pihole-pc8_pihole_data` monteres `:ro`; SQLite åpnes med `mode=ro` (faller tilbake til `immutable=1`). Pi-hole endres ikke.
- Port `10.0.0.118:8095`, svarer bare `10.0.0.124` (CT120). `GET /health`, `GET /rows?after=<id>&limit=<n>` (TSV, bare A/AAAA/HTTPS).
- Pi-hole beholder 91 dager (`maxDBdays`); aggregatene på CT120 beholdes lenger.
