# Oppdateringer med lavt modellforbruk

- Faste versjonssjekker, backup, oppdatering, helsekontroll og kartpublisering kjøres i n8n uten modellkall per komponent.
- Hermes bruker Sonnet gjennom Claude Code-abonnementstillegget. ChatGPT kontrollerer nye metoder. Global modellstandard endres ikke.
- Abonnementsinnlogging, lokal bekreftelse på avslått ekstraforbruk, fravær av API-overstyringer og tom fallback-liste kreves før en AI-oppgave hentes. Manglende innlogging gir ingen modellkall og ingen gjentatt køkjøring. Kontoens betalingsinnstillinger endres ikke.
- Én AI-oppgave om gangen. Ett forslag, normal utføring og høyst ett rettingsforsøk. Ingen automatisk ny forslagsrunde etter avvisning. Ny vurdering gjelder en konkret ny løsning.
- Normalt to Sonnet-kall og to ChatGPT-kall per NY oppdateringsklasse, eventuelt ett Sonnet-rettingsforsøk. Ingen slike kall per mål i allerede kvalifiserte bolker.
- Bolker på opptil 50 komponenter. Stoppede mål, vernede tjenester og reelle blokkeringer skilles ut mens andre mål fortsetter.
- Kort privat sjekkpunkt i ~/.hermes/state/update-checkpoint.json: faktisk kjørings-ID, resultat, neste handling og nødvendig blokkering. Ikke hele samtalen og ikke hemmeligheter.
- Statuskontroll skjer med JSON/faste kommandoer. AI brukes ved en ny feil eller beslutning, ikke som kontinuerlig polling. Feilresultater beholdes, og modellen skal aldri gjøre dem grønne uten bevis.
