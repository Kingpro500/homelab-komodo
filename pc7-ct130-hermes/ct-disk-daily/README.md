# Daglig diskbruk på CT-kort

Hermes CT130 på PC7 kjører ct-disk-daily.timer daglig 06:20 Europe/Oslo, med Persistent=true og ny prøve etter 15 minutter ved feil. Ingen AI-kall eller n8n-redeploy.

ct_disk_daily.py bruker eksisterende Hermes SSH-identitet til PC6 og leser pvesh /cluster/resources. Proxmox rapporterer rotfilsystemets bruk og størrelse; NFS/bind-mounts er ikke inkludert. Hvert CT-kort får en separat .ct-disk-linje i 10px med brukt/total GiB, prosent og ledig. Tidspunkt vises ved musepeker; ct-disk.json inneholder målinger og kontrolltid. .ct-method, strømstyring og tjenestestatus beholdes.

Stoppede/ukjente CT-er måles ikke som null. Tidligere måling beholdes og merkes som siste måling; ellers vises ingen fersk måling. Ingen gjester startes eller monteres. Publisering skjer bare i CT120s autoritative arbeidskopi gjennom nettkart-publish. Skitten arbeidskopi eller rød drift-vakt stopper kjøringen og utløser senere ny prøve. Ingen ny credential, port, Komodo-stack eller Proxmox-konfigurasjon.

Installer skriptet som /home/hermes/.hermes/scripts/ct_disk_daily.py (hermes, 0755) og unit-filene i /etc/systemd/system på CT130. Kjør systemctl daemon-reload og systemctl enable --now ct-disk-daily.timer. Test: systemctl start ct-disk-daily.service; journalctl -u ct-disk-daily.service; kontroller kart og ct-disk.json. Kildekode er GitHub; kartdata og korttekst publiseres til Gitea.
