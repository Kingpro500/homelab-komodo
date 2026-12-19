# CT340 additional services

## LiteLLM

LiteLLM runs as the `litellm` container on port 4000. Its configuration is mounted from `/opt/litellm/config.yaml` and must remain mode 600, readable by the container user. The configuration must not enable `dangerously_permit_weak_or_unset_master_key`; a valid master key is required for authenticated API access.

Health verification:

- `/health/liveliness` must return HTTP 200.
- `/v1/models` must require authentication and therefore must not return HTTP 200 without credentials.

## Watchtower avviklet

Watchtower er fjernet fra Compose-kilden og skal ikke startes på nytt.
n8ns node-versjonsvakter dekker versjoner og images og sender nye eller endrede
funn til den eksisterende varselkøen. Digesten sender kl. 06, 12 og 18.
Diun er beholdt uendret, men inngår ikke som verifisert varslingskanal.

Ved utrulling av denne avviklingen: bruk en avgrenset Komodo-deploy uten pull
eller gjenskaping av nabotjenester, og fjern bare Watchtower-containeren. Bekreft
at de andre containeridentitetene og starttidene er uendret. Den gamle
monitor-kontrollkommandoen er fjernet fra n8ns SSH-allowlist, og det gamle
kontrollskriptet returnerer RETIRED uten infrastrukturendring.
