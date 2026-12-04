# Temperatur i boden

CT130 leser `sensor.bod_temperatur` fra Home Assistant og høyeste Intel `coretemp`-pakkesensor på pc6–pc8 via eksisterende SSH-rute. Ingen endringer på nodene. CT104 samler målingene hvert minutt. Fraværende/ugyldig måling blir utelatt og kildehelse satt til 0, aldri tolket som 0 °C. Bruk eksisterende HA-miljø på CT130; ikke kopier nøkler til Git.

Installer `exporter.py` fra merget `main` i `/opt/bod-thermal/` og `bod-thermal.service` i `/etc/systemd/system/` på CT130. Kjør `systemctl daemon-reload` og `systemctl enable --now bod-thermal`. Verifiser fire gode kilder i `bod_thermal_source_up` i Prometheus. Ved rollback fjernes scrape-jobben via GitOps, og enheten deaktiveres på CT130.

Sammenlign `bod_ambient_temperature_celsius` med `bod_cpu_package_temperature_celsius` og `proxmox_node_cpu_percent{node=~"pc[678]"}`. Bruk 5–15 min aggregering, minst én uke hvis romtemperaturen varierer lite, og sammenlign hver node ved tilsvarende CPU-belastning. En tidsmessig sammenheng er ikke alene bevis på årsak. Ingen terskel eller automatisk tiltak er konfigurert.
