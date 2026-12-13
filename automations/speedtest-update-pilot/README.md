# Speedtest Tracker oppdateringspilot

Kun speedtest-tracker på CT120, ved bruk av appens anbefalte Linuxserver-image. Bruker samme autentiserte n8n/Hermes-kontrollrute som Dozzle, med separat fast allowlist og helper. Ingen tidsplan før faktisk prøve er bestått.

Backup: root-only containerkonfigurasjon, verifisert OCI/legacy imagearkiv og lokal retention-tag. Ved faktisk oppdatering stoppes bare målcontaineren kort for konsistent full backup av /opt/speedtest-tracker. SQLite-integritet, alle arkiverte filhash og antall måleresultater kontrolleres. Ved feil stoppes målcontaineren, gamle data pakkes ut til staging og verifiseres før bytte; kandidatens data beholdes i beskyttet karantene. Gammelt image og gammelt datasett gjenopprettes, så helse og historikk verifiseres. Ingen appdata slettes.

rehearse avviser ny versjon med vilje etter god helse. n8n skal vise error ved ok:false selv når automatisk tilbakeføring er bestått. apply gir normal oppdatering eller CURRENT_NOOP uten omstart hvis nyeste image allerede kjører. Andre container-ID-er/starttidspunkt må være uendret. Pågående hastighetsmåling blokkerer oppdatering. Endret compose-miljø, porter eller mounts avvises før endring. Minst2GiB diskplass og et kontrollert backupbudsjett4GiB kreves; ingen automatiske backup-slettinger.

Kilder: https://docs.speedtest-tracker.dev/other/health-check og https://docs.speedtest-tracker.dev/getting-started/installation/using-docker-compose . Daglig kjøring aktiveres først etter godkjent image+data-rollback og normal oppdatering.


Faktisk verifisering13.12.2026:329572 kontrollert oppdatering tilv1.15.3 og vellykket automatisk gjenoppretting avv1.15.1-image og eksakt gammelt datasett.1464resultater bevart,integritetOK,andrecontainereuendret; n8nerrorerforventet.329584successnormaloppdateringv1.15.1→v1.15.3medkonsistentdatabackup,SQLiteintegritetog1464resultater. DagligapplybegrenseskuntilSpeedtestTracker06:35Europe/Osloetterbeståttprøve. Dozzleogandrejobberendresikke.


Tidsplan faktisk verifisert:329594 success/trigger CURRENT_NOOP, identisk container-ID/image-ID/starttidspunkt. Permanent cron35 6 * * * i Europe/Oslo, aktiv. Ekstern autentiseringskontroll HTTP403 uten header. Beskyttet samlet bevis ligger i Hermes state/speedtest-auto-update-pilot-proof.json.

Arbeidsprosess: La Hermes lage utkast separat før én aktør redigerer og committer i den felles klonen. En lokal timeout på Hermes-klienten beviser ikke at underliggende verktøykjøring er avsluttet; kontroller at kildearbeidet er ferdig før parallell redigering.
