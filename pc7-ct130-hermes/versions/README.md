# Versjonsinnsamling i eksisterende homelab-audit

`POST /versions/collect` på port 9118 krever eksisterende `X-Audit-Token` (eller eksisterende Bearer-form). Tjenesten er fortsatt `/home/hermes/.config/systemd/user/homelab-audit.service`; ingen system-wide unit opprettes.

Innsamlingen bruker kun Komodo `ListServers`, `ListDockerContainers` og `InspectDockerContainer`. CT200 og CT203 filtreres før Inspect-kall. Komodo-nøklene leses kun fra Hermes `.env` og skrives aldri i respons eller logger. Ingen pull eller oppdatering utføres.

Resultatet lagres atomisk og under prosesslås i `~/.hermes/state/versions.json`. Ved feil beholdes `last_valid` og gjeldende status blir `unknown` eller `unavailable`.

Skjemaet inneholder `generated_at`, `source`, `servers`, `identities`, `images`, `installed_tags`, `installed_digests`, `upstream_verified_version`, `status`, `reason`, `errors` og `previous_valid_at`. `latest` gir alltid `unknown`; det er ikke en versjon. Upstream-verifisering bruker offisielle Docker Hub registry-tags; manglende eller utilgjengelig kilde gir `unknown`.

Deployering av scriptet til CT130 følger eksisterende Hermes audit-installasjon. Test må bruke beskyttet lokal credentialreferanse og skal ikke vise token.
