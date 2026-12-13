# PC6 versjonsvakt

n8n-workflow `PC6 versjonsvakt`, ID `1oSFCyP72bbiUhqA`, aktiv.

- Trigger: daglig 05:45 Europe/Oslo.
- Manuell trigger: autentisert POST `/webhook/pc6-node-version-check`.
- SSH-kall bruker kun eksisterende credentialreferanser og kjører `node-version-check pc6 <executionID>`.
- Validatoren leser siste ikke-tomme stdoutlinje og avviser SSH-feil, `ok:false`, `published:false` eller feil execution-ID.
- Collector gjør ingen applikasjonsoppdateringer.
