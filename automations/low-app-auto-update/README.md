# Lavkritisk autooppdatering

Dette er kildeartefaktet for en avgrenset n8n/Hermes-flyt. Workflowen er inaktiv inntil hver profil har en separat live rehearsal, kontrollert rollback, normal apply, helsebevis og kartbevis.

## Allowlist og scope

Profiler: it-tools (CT340, stateless), grovemap (CT340), searxng (CT340), beszel (CT340), myspeed (CT120), flaresolverr (CT210), koito og multi-scrobbler (CT114), grafana (CT154 bare uten alert rules), samt smokeping-113/132/133/134. Dette er kandidater, ikke automatisk godkjenning. Stoppede CT-er, preeksisterende usunn app, mount-avvik, ukjent compose/image, alert-regler, manglende full RW-backup eller manglende rollback blokkerer profilen.

DNS, auth, databaser, Komodo, n8n, Hermes, kart, PKI, Gitea, backup, aktiv avspilling, media/library-writers og persondata er ikke i allowlisten. Emby røres aldri. OS-pakker oppdateres ikke.

## Kontrollgrenser

`low-app-update-engine.py` krever fast profil, riktig CT, forventet image, running målcontainer og nøyaktige RW-mounts. Den tar image-save og offline dataarkiv, bevarer metadata/hash-tree, verifiserer kandidathelse, lar rehearsal feile med vilje, og gjenoppretter original image og eksakte data ved rollback. Andre containeres ID/image/starttidspunkt sammenlignes før/etter. CURRENT_NOOP er uten restart når image allerede er nyeste. Backup slettes aldri automatisk.

n8n bruker eksisterende Header- og tvungen SSH-credential, fast allowlist og numerisk execution-ID. Køen er seriell og fortsetter ikke stille etter en feil: hvert resultat må være `ok:true`, `published:true` og ha samme execution-ID. Permanent tidsplan skal først aktiveres etter live bevis for alle profiler som faktisk er enrolled.

## Publisering og bevis

Kartendringer skal gjøres gjennom `nettkart-publish` fra CT120 `/opt/moved-services/nettkart-repo` og leses tilbake fra `http://10.0.0.124:3020/appversjoner.html`. Denne kilden redigerer ikke kart-HTML direkte. Privat proof skal ligge mode 0600 i `/home/hermes/.hermes/state/low-app-auto-update-proof.json`; ingen secrets lagres i repo.

Dozzle 06:15 og Speedtest 06:35 er eksisterende piloter og endres ikke. Denne workflowen er `active:false` i source inntil deployment og live verifikasjon er gjennomført.
