# Dozzle autooppdateringspilot

Kildeartefakt for én autorisert pilot på CT340/PC6. Workflowen er manuell og inaktiv; den deployer ikke n8n eller appstacken.

## Sikkerhetsgrenser

- `scripts/dozzle-update-pilot.py` kjøres via PC6 til `pct exec 340` og bruker kun den faste Dozzle-composefilen.
- Preflight avviser uventet image, compose-prosjekt, avhengigheter, mounts, portbindinger, privilegier og andre containerendringer.
- Oppdatering bruker `docker compose pull dozzle` etterfulgt av `up -d --no-deps --pull never dozzle`.
- Config/container-inspeksjon, compose-kildehash, andre container-ID-er og image tarball lagres med mode 0700/0600 under `/var/backups/dozzle-update-pilot` på CT340. Image-backup er nødvendig før endring; kontrollen av ledig plass krever minst 512 MiB.
- Kandidatversjon og innebygd/HTTP helse kontrolleres. Rehearse avviser med vilje etter god helse og krever rollback til gammel image/version; resultatet har `ok: false`, slik at n8n feiler med vilje. Apply godkjenner bare forventet offisiell release-versjon.
- Kartpublisering skjer kun gjennom `/usr/local/sbin/nettkart-publish`; helperen verifiserer live kart etterpå.
- n8n tillater bare `dozzle-update-pilot rehearse|apply <numerisk execution ID>`, med eksisterende SSH- og Homelab Audit Header-credentials. Ingen tidsplan.

## Kilder og årlig kontroll

- Offisiell release: `https://github.com/amir20/dozzle/releases/latest`
- Offisiell helsesjekk: `https://dozzle.dev/guide/healthcheck`
- Driftskilde: `pc6-ct340-additional-services/docker-compose.yml`
- Backupens størrelse og retention må kontrolleres årlig på CT340. Ikke slett backup eller endre retention automatisk; vurder ledig disk og at siste verifiserte gamle image fortsatt kan rulles tilbake.


Verifisert 13.12.2026: kjøring329409 oppdaterte til v11.6.2 og utførte kontrollert automatisk tilbakeføring til originalt v11.4.3-image med god helse. n8n viste forventet error ved ok:false. Normal kjøring329413 success oppdaterte fra v11.4.3 til v11.6.2 med backup og helsesjekk; andre container-ID-er og starttider var uendret. Daglig apply er avgrenset til Dozzle kl.06:15 Europe/Oslo. En oppdatert app gir CURRENT_NOOP uten omstart. Sikkerhetsvurdering friskmeldes aldri automatisk etter ny appversjon.
