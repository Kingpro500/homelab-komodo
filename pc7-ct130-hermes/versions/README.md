# Versjonsinnsamling i eksisterende homelab-audit

`POST /versions/collect` er deaktivert i runtime-audit-serveren og skal avvises som `404` før autentisering eller annen handlerlogikk. Tjenesten er fortsatt `/home/hermes/.config/systemd/user/homelab-audit.service`; ingen system-wide unit opprettes.

Innsamlingen bruker kun Komodo `ListServers`, `ListDockerContainers` og `InspectDockerContainer`. CT200 og CT203 filtreres før Inspect-kall. Komodo-nøklene leses kun fra Hermes `.env` og skrives aldri i respons eller logger. Ingen pull eller oppdatering utføres.

Resultatet lagres atomisk og under prosesslås i `~/.hermes/state/versions.json`. Ved feil beholdes `last_valid` og gjeldende status blir `unknown` eller `unavailable`.

Skjemaet inneholder `generated_at`, `source`, `servers`, `identities`, `images`, `installed_tags`, `installed_digests`, `upstream`, `status`, `reason` og `errors`. Hvert upstream-resultat skiller `installed` fra `latest` og har `status` (`updated`, `newer` eller `unknown`), `source_url`, `source_type`, `release_channel`, `comparison_rule` og UTC-sjekktid. Offisiell status krever eksplisitt mapping i `PRODUCT_MAPPINGS`; umappede images, tredjepartsnamespace og ufullstendige taglister blir `unknown`. Dato-, distro/build-, prerelease-, majorgren-, feilformede-, `latest`- og digest-tags sammenlignes ikke uten en eksplisitt produktregel. Ved delvis eller total feil beholdes forrige komplette datasett uendret, mens `collection_status` og `collection_errors` lagres separat. Gjeldende mappinger er `library/nginx` → nginxinc/docker-nginx, `library/redis` → redis/docker-library-redis, `library/postgres` → docker-library/postgres, `grafana/grafana` → grafana/grafana og `traefik` → traefik/traefik; alle bruker Docker Hub-tagliste som kilde for sammenligning, med GitHub-prosjektet som manuell identitetskontroll.

Deployering av scriptet til CT130 følger eksisterende Hermes audit-installasjon. Test må bruke beskyttet lokal credentialreferanse og skal ikke vise token.

Runtime-avvik: audit-serverens kildefil `homelab_audit_server.py` finnes ikke i dette GitHub-repoet. Deployed runtime-endringen er derfor dokumentert her, men må følges opp ved å få audit-serveren inn i kildekontroll.

