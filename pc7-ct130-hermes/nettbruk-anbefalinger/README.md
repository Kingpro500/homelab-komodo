# Nettbruk-anbefalinger (ukentlig)

`nettbruk_anbefalinger.py` kjører uten AI-kall hver mandag kl. 06:00 Europe/Oslo. Den ber `nettbruk`-containeren på CT120 (`pc6-ct120-web`) regne ut anbefalingene for personvern og sikkerhet på nytt:

```
ssh pc6 pct exec 120 -- docker exec nettbruk python -u /app/aggregate.py --anbefalinger hermes
```

Resultatet lagres i `anbefalinger.json` i datavolumet, og siden http://10.0.0.124:3020/nettbruk/ viser det i de to boksene øverst, med tidspunkt. Mellom kjøringene oppdateres resten av siden hvert 5. minutt, men anbefalingene står fast til neste ukentlige kjøring. Bare lesing: Pi-hole-data, Pi-hole-oppsett (via leserne, `GET /config`) og nettbruk-aggregatene. Ingenting i Pi-hole, OPNsense eller nettet endres. Etter kjøringen sendes én melding via `notify_ha.py`. Hvis meldingen feiler, logges det, men jobben gir likevel exit 0. Hvis utregningen feiler, gir jobben exit 1.

Førstegangsinstallasjon (som brukeren hermes). Installert 19.12.2026 som Hermes-cron `3d3147822f6c`:

```sh
install -m 755 nettbruk_anbefalinger.py ~/.hermes/scripts/nettbruk_anbefalinger.py
hermes cron create '0 6 * * 1' --timezone Europe/Oslo --name 'Nettbruk-anbefalinger (ukentlig)' --script nettbruk_anbefalinger.py --no-agent --deliver local
```

Test:

```sh
python3 nettbruk_anbefalinger.py --selvtest
```

Manuell kjøring utenom tur: kjør samme `ssh pc6 … --anbefalinger manuelt`.
