# Hermes versjonspilot CT120

Workflow-ID: `5kxYbr4jvKu8lZAJ`

- Aktiv tidsplan: 05:25, timezone `Europe/Oslo`.
- Produksjonstest: `POST /webhook/hermes-versjonspilot-7f3c9d2a1b6e4f8c`.
- Webhook og innsamling bruker den eksisterende n8n-credentialen `Homelab Audit Header`.
- Innsamlingen går til `http://10.0.0.135:9118/versions/collect`.
- Resultatet godtas bare når det er ferskt og dekningen kun er server-ID `6abcbce68543c3aee6060079` (CT120).
- Feil, ukjent dekning eller manglende fersk tid gir `unknown` og beholder siste gyldige resultat.

Eksporten inneholder ingen hemmelige verdier. Credentialreferansen beholdes som runtime-metadata; tokenverdien ligger kun i n8n.

Verifisering kjøres med én autentisert POST fra Hermes. Ikke bruk n8n CLI eller ekstra broker-prosess.
