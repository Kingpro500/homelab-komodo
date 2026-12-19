# Ukentlig container-TRIM på PC6–PC9

Node-lokal systemd-timer søndag 04:00 Europe/Oslo, med inntil 30 minutters
tilfeldig forsinkelse og innhenting av en mistet kjøring etter nedetid.
Eksisterende fstrim.timer beholdes for vertens egne filsystemer.

Systemd er valgt fordi oppgaven tilhører vertens lagring, fungerer uten n8n,
har journal, feilkode og vedvarende timer. Ingen ekstra cron- eller n8n-jobb.

Skriptet finner gjeldende lokale LXC-er fra Proxmox ved hver kjøring. Kun
kjørende, ulåste rootdisker på local/local-lvm behandles. Ekstra mountpoints,
nettverkslagring, VM-er og Emby CT200/203 er ekskludert. Stoppede CT-er startes
ikke. Ingen snapshots, filer eller sikkerhetskopier slettes.

Installer ct-root-trim.py som root:root 0755 i /usr/local/sbin og unit-filene
som root:root 0644 i /etc/systemd/system. Kjør systemd-analyze verify,
systemctl daemon-reload og systemctl enable --now ct-root-trim.timer.
Test med systemctl start --no-block ct-root-trim.service; kontroller Result,
ExecMainStatus, journal og neste timerkjøring. Feil gir failed unit; logger
leses med journalctl -u ct-root-trim.service. Ingen separat telefonvarsling.

Avvik: Dette er vedlikehold på Proxmox-vertene, ikke en Komodo Compose-stack.
Komodo-servere, stacker og gjesteidentiteter endres ikke. Kilden ligger i
GitHub; aktiv status og tidsplan dokumenteres i det publiserte Gitea-kartet.
Sammenlign sha256 på alle tre filer mellom GitHub og hver node.

Deaktivering: systemctl disable --now ct-root-trim.timer. Ingen gjester
eller data må endres for å stoppe planen. TRIM frigjør slettede blokker,
men begrenser ikke datavekst eller plassen snapshots holder igjen.

## Tidligere cron på PC8

PC8 hadde /etc/cron.d/pct-fstrim (søndag 03:30) fra november. Journalen
viste `pct: not found` ved hver kjøring 15./22./29. november og 6./13. desember:
cron manglet /usr/sbin i PATH. Denne oppføringen er kommentert ut og bevart
med henvisning til systemd-timeren, slik at det bare finnes én aktiv CT-plan.
Den gamle helperen beholdes som historikk, men planlegges ikke lenger.
