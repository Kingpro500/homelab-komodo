# PC6 versjonsvakt

n8n-workflow `PC6 versjonsvakt`, ID `1oSFCyP72bbiUhqA`, aktiv.

- Trigger: daglig 05:45 Europe/Oslo.
- Manuell trigger: autentisert POST `/webhook/pc6-node-version-check`.
- SSH-kall bruker kun eksisterende credentialreferanser og kjører `node-version-check pc6 <executionID>`.
- Validatoren leser siste ikke-tomme stdoutlinje og avviser SSH-feil, `ok:false`, `published:false` eller feil execution-ID.
- Collector gjør ingen applikasjonsoppdateringer.

## Varsling av versjonsfunn (19. desember 2026)

Den felles collectoren for pc6–pc9 bruker nå scripts/node_version_notifications.py.
Etter verifisert publisering kølegges nye eller endrede versjonsfunn på
/webhook/varsel-ko, med kilde node-version-check/<node>. Det omfatter nyere
appversjoner, endrede images for samme tag (alder fortsatt uavklart),
registry-/innsamlingsfeil og APT-kandidater. Det skjer ingen appoppdatering.

Varslene følger eksisterende digest kl. 06, 12 og 18 Europe/Oslo. Modulen
sammenligner funn per node i /var/lib/node-version-check/<node>-notifications.json;
identiske funn sendes ikke på nytt. Når tidligere funn forsvinner, sendes en
oppklaring. Kø-webhooken svarer etter vellykket tabellinnsetting; en bekreftet
rad-ID må mottas før sammenligningstilstanden lagres. Feil gir feilet versjonsvakt
og beholdt tilstand, slik at neste kontroll prøver igjen.

Installer både collector og varslingsmodul på pc6 i /usr/local/sbin/.
Installer workflow-eksportens endring via n8n API og aktiver ny workflow-versjon;
n8n-containeren trenger ingen restart. Testene kjøres med
PYTHONPATH=scripts python3 -m unittest discover -s tests -p test_node_version_notifications.py.
