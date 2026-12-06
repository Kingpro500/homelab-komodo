# Nettverksinterface-overvåking på CT104

Den faktiske kjørende observability-stacken er `CT104` (`pc9-ct104-observability`).

- Prometheus: `http://10.0.0.126:9090`
- Alertmanager: `http://10.0.0.126:9093`
- Blackbox exporter: `http://10.0.0.126:9115`
- Prometheus image: `prom/prometheus:v3.7.3`
- Scrape/evaluation interval: 30 sekunder
- Prometheus data retention: 90 dager / 12 GB

Prometheus ble verifisert med `/-/ready` (HTTP 200), og eksisterende targets ble lest tilbake. Før endringen hadde Prometheus jobber for blackbox HTTP/TCP og `homelab-exporter`; ingen `network-interface`-jobb eller `network_interface_*`-serier fantes.

## Ny nettverksjobb

Prometheus skal scrape den read-only eksportøren på:

```text
http://10.0.0.135:9122/metrics
```

Jobbnavn:

```text
network-interface
```

Metrikkene er kumulative kernel-tellere og skal tolkes med `rate()` i PromQL. Eksportøren skal kjøres på miljøet som eier `10.0.0.135`, med `eth0` som standardinterface.

## Varsler

- `NetworkInterfaceLinkDown`: carrier nede i 2 minutter.
- `NetworkInterfaceRxDroppedRateHigh`: over 10 droppede RX-pakker per sekund i 5 minutter.
- `NetworkInterfaceRxDroppedRatioHigh`: over 0,1 prosent RX-dropped i 5 minutter, med minst 1 drop per sekund.

Ingen av disse varslene skal starte recovery eller restarte nettverkstjenester automatisk.

## USW Flex TX-dropped over tid

Prometheus følger den kumulative metrikken `unifi_network_switch_port_tx_dropped_total` for USW Flex 2.5G 5, port 2 (`port_name="edgeswitch 8"`). Relevante labels er `device`, `port_index` og `port_name`.

Recording rules beregner økning siste time og siste 24 timer. Varselterskelen er 3000 droppede pakker per 24 timer. `UswFlexUplinkTxDroppedSustained` har severity `warning` og krever at terskelen er overskredet i 30 minutter. Det nye `UswFlexUplinkTxDroppedBurst` varsler ved over 700 TX-drops i rullerende time når betingelsen har vært sann i 10 minutter. Begge varsler gjelder fysisk lenke `Flex port 2 mot EdgeSwitch 0/7`; UniFi-navnet `edgeswitch 8` er ikke motportnummeret. Telleren er kumulativ; `increase()` brukes for å beregne endringen i tidsvinduet.

Syv dagers backtest med 1 minutts sampling viste to kvalifiserte perioder, 30.11 og 04.12, og ingen overskridelse av den gamle døgnterskelen. Dette er observerte TX-drops i måledata, ikke en påstand om tap eller brukerutfall.

Prometheus-retention er 90 dager / 12 GB.

Spørring for tidsserien:

```promql
unifi_network_switch_port_tx_dropped_total{device="USW Flex 2.5G 5",port_index="2"}
```

Rollback gjøres ved å reverte PR-en med `homelab-pr`; dette fjerner både regelgruppen og dokumentasjonen.
