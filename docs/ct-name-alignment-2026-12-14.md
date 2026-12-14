# Verifisert navnesamordning 14. desember 2026

Roger godkjente de fire konkrete planene samlet. Endringene er utført gjennom n8n `/ct-ops` med fornyede, innholdslike planer. Ingen appimages eller datamounter er endret; ingen appcontainer er gjenskapt eller startet på nytt.

| CT/node | Proxmox, Periphery connect_as og Komodo-server | Komodo-stack / GitHub-katalog | Beholdt Compose-prosjekt |
|---|---|---|---|
| 115 / pc7 | `pc7-ct115-unifi` | `pc7-ct115-unifi` / `pc7-ct115-unifi` | `pc6-ct115-unifi` |
| 123 / pc6 | `pc6-ct123-metube` | `pc6-ct123-metube` / `pc6-ct123-metube` | `media-downloaders` |
| 155 / pc6 | `pc6-ct155-ct155` | Ingen stack | Ikke aktuelt |
| 391 / pc6 | `pc6-ct391-rental-archive` | `pc6-ct391-udleje` / `pc6-ct391-udleje` | `pc6-ct109-udleje` |

## Bevis og bevisste avgrensninger

- `ct-ops verify` har ingen avvik, og `map-check` bekrefter grønn målt status og samsvar mellom kartkilde og publisert side for alle fire CT-er.
- `GetServer` og hvert `GetStack.config.server_id` er kontrollert mot faktisk Proxmox-plassering og Periphery-identitet. GitHub repo/branch/file_paths peker til korrekt ny katalog.
- Levende Compose-filer for UniFi og MeTube har identisk SHA-256 med GitHub `main` etter mappeflytting.
- Gamle Compose-prosjektnavn beholdes med vilje for å bevare nettverk, containere og datavolumer. De er ikke gjestens eller Komodo-serverens nye navn.
- CT391s arkivstack er fortsatt stoppet. Ny kildekatalog finnes i GitHub og er konfigurert i Komodo, men er ikke deployet/startet bare for navneretting.
- CT155s nye navn er aktivt i Proxmox og samsvarer med eksisterende Periphery/Komodo. Internt OS-hostnavn gjelder etter neste ordinære restart; ingen restart er utført. Første apply-sluttmåling brukte gammelt klyngeinventar og viste UFULLSTENDIG. Fersk verify og offisiell map-fix/map-check bekreftet korrekt navn og grønn status.
- Private før-/etterbevis ligger på CT130 under `~/.hermes/state/ct<id>-approved-name-*.json`. Ingen credentials er kopiert til dokumentasjonen.

Historiske revisjonsrapporter fra november beholdes som daterte øyeblikksbilder. Denne oppføringen dokumenterer at disse fire navneavvikene nå er rettet. Andre identitets-/byggavvik, blant annet Core og UISP, er ikke lukket av denne bolken.


## Empty run directory diagnostic correction

Core compose file gitops/core/docker-compose.yml exists in main. An empty run_directory incorrectly added a leading slash during repository lookup. The diagnostic now removes that slash; automatic CT110 changes remain protected. CT150 source is now pc6-ct150-browsers, without starting or deploying archived workloads.
