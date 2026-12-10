# Kometa på CT210

Kometa kjører på pc6 CT210 og vedlikeholder Emby-samlinger via API. Den bruker
offisielt `develop`-image fordi Emby-støtten finnes der. Vedvarende konfigurasjon
og hemmeligheter ligger kun på CT210 i `/opt/kometa/config`.

Planlagt kjøring er kl. 04:30 norsk tid. Ikke sett `KOMETA_RUN=true` i den
permanente stacken: den gjør én kjøring og avslutter, og restart-policy vil da
starte den gjentatte ganger. Ingen mediemapper er montert i containeren.

Kometa har separat stack og skal ikke kobles til Radarr automatisk. Ikke legg
API-nøkler, token, konfigurasjonskopier eller logger i Git.
