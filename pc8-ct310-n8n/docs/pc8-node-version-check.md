# PC8 versjonsvakt

n8n-workflow `PC8 versjonsvakt`, eksport for neste kildebolk. Workflowen skal ikke aktiveres eller kjøres som del av denne endringen.

- Daglig trigger: 05:55 Europe/Oslo.
- Manuell trigger: autentisert POST `/webhook/pc8-node-version-check`.
- SSH-kall bruker samme eksisterende credentialreferanser som PC6/PC7 og kjører dynamisk `node-version-check pc8 <executionID>`.
- Validatoren leser siste ikke-tomme stdoutlinje og avviser SSH-feil, `ok:false`, `published:false` eller feil execution-ID.
- Collector gjør ingen applikasjonsoppdateringer.
- PC8-kilden forberedes separat; PC6- og PC7-workflowene, collector og runtime berøres ikke.
