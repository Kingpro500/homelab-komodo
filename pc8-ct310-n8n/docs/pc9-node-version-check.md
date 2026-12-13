# PC9 versjonsvakt

n8n-workflow `PC9 versjonsvakt`, eksport for siste kildebolk. Workflowen skal ikke aktiveres eller kjøres som del av denne endringen.

- Daglig trigger: 06:00 Europe/Oslo.
- Manuell trigger: autentisert POST `/webhook/pc9-node-version-check`.
- SSH-kall bruker samme eksisterende credentialreferanser som PC6/PC7/PC8 og kjører dynamisk `node-version-check pc9 <executionID>`.
- Validatoren leser siste ikke-tomme stdoutlinje og avviser SSH-feil, `ok:false`, `published:false` eller feil execution-ID.
- Collector gjør ingen applikasjonsoppdateringer.
- PC9-kilden forberedes separat; PC6-, PC7- og PC8-workflowene, runtime og collector berøres ikke. CT101 og øvrige workflows berøres ikke. Emby CT200/CT203 er fortsatt ekskludert.
