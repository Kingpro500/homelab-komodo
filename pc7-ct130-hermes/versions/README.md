# Versjonsinnsamling i eksisterende homelab-audit

`POST /versions/collect` er deaktivert i runtime-audit-serveren og skal avvises som `404` før autentisering eller annen handlerlogikk. Tjenesten er fortsatt `/home/hermes/.config/systemd/user/homelab-audit.service`; ingen system-wide unit opprettes.

Proxmox HTTPS er tillatt bare med eksplisitt `PROXMOX_CA_FILE` som peker på den betrodde cluster-CA-en; verifisering kan ikke skrus av. Identiteten leses inne i den kjørende CT-en med tidsbegrenset `pct exec` via riktig Proxmox-node, og matches eksakt mot Komodo-serverens navn/connect_as og allowlistet server-ID. Fritekstsøk i serialisert server-JSON brukes ikke. CT200/CT203 og Emby filtreres før gjestelesing og før alle Komodo per-server-kall.

Resultatet lagres atomisk og under prosesslås i `~/.hermes/state/versions.json`. Ved feil beholdes forrige komplette datasett med opprinnelig `generated_at`, mens `collection_status`, `collection_errors` og `unknown_targets` returneres separat.

Skjemaet inneholder `generated_at`, `source`, `servers`, `identities`, `images`, `installed_tags`, `installed_digests`, `upstream`, `status`, `reason` og `errors`. Hvert upstream-resultat skiller `installed` fra `latest` og bruker `status` (`newer_available`, `installed_newest` eller `unknown`), `source_url`, `vendor_reference`, `source_type`, `release_channel`, `comparison_rule` og UTC-sjekktid. Registry-data kommer faktisk fra Docker Registry v2; `source_url` er den eksakte HTTPS tag-list-URL-en og `vendor_reference` er separat prosjektidentitet. Kun mappingene i `PRODUCT_MAPPINGS` tillates. Registry-paginering krever RFC5988 `Link: <...>; rel="next"`, bearer challenge og token ved 401, med hard grense på 20 sider; ubehandlet Link, ugyldig challenge, timeout eller grense gir `unknown`. `semver-stable` og `major-distro` sammenligner bare samme major; dato-, distro/build-, prerelease-, majorgren-, feilformede-, `latest`- og digest-tags blir `unknown` når regelen ikke kan håndheves. Ved delvis eller total feil beholdes forrige komplette datasett med opprinnelig `generated_at`, mens `collection_status` og `collection_errors` returneres separat. Umappede images og uverifiserte installerte tags blir `unknown`. Gjeldende mappinger er `library/nginx`, `library/redis`, `library/postgres`, `grafana/grafana` og `traefik`.

Deployering av scriptet til CT130 følger eksisterende Hermes audit-installasjon. Test må bruke beskyttet lokal credentialreferanse og skal ikke vise token.

Runtime-avvik: audit-serverens kildefil `homelab_audit_server.py` finnes ikke i dette GitHub-repoet. Deployed runtime-endringen er derfor dokumentert her, men må følges opp ved å få audit-serveren inn i kildekontroll.

