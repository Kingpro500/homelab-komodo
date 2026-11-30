# Nettverkskart-vakt (n8n)

Workflow `Nettverkskart-vakt` (id `Vpp9OIz3GzupC0JJ`), kjører daglig 08:30 på n8n (CT310 på pc8). Eksport: `pc8-ct310-n8n/workflows/nettverkskart-vakt.json` (ingen hemmeligheter; Proxmox-tilgangen er en credential-referanse).

Hva den sjekker:
1. Alle CT/VM i Proxmox (`/cluster/resources?type=vm`) mot `data-vmid` på kartet (http://10.0.0.124:3020/). Manglende CT/VM gir varsel.
2. Hull i kartversjoner: de siste 30 versjonene må ha et endringsnotat (kart eller `endringer.html`).

Varsling: via `homelab-alerts`, ett varsel per nytt funn (lagres i workflow static data, nullstilles når funnet er rettet). Ingen automatiske endringer.

Bakgrunn: flere AI-tråder oppdaterer kartet samtidig. `nettkart-publish` slår nå sammen kopier (`nettkart-merge`), og vakten fanger det som likevel glipper, også endringer som ikke går via publiseringsskriptet.

Flyt: `Daglig 08:30` → `Hent Proxmox-ressurser` (HTTP Request, credential «Proxmox inventory read (n8n)», samme som NetBox- og CT-ops-flytene, `allowUnauthorizedCerts`) → `Sammenlign Proxmox mot kart` (Code) → `Send via homelab-alerts`.

Endret 30. nov 2026 (Claude):
- Vakten hadde aldri fullført siden den ble laget 11. nov. Kodenoden kalte `this.helpers.httpRequest` med `skipSslVerification`, som n8n ikke kjenner (riktig navn er `skipSslCertificateValidation`), så TLS-sjekken mot Proxmox' selvsignerte sertifikat feilet hver dag med «unable to verify the first certificate».
- Proxmox-kallet er flyttet ut av kodenoden til en egen HTTP Request-node med credential. Kodenoden inneholder ikke lenger noe token (før: hardkodet `hermes@pve!provisioner`, et token med skriverettigheter). Rotasjon gjøres i credentialen, ikke i koden.
- Første vellykkede kjøring kan gi mange varsler på en gang, fordi ingen funn er sendt før.
