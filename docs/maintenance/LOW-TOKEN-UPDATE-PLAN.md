# Oppdateringer med hardt modellbudsjett

- Faste n8n-jobber gjør diagnose, backup, oppdatering, reell tilbakeføring, helsekontroll og kartpublisering uten modellkall per mål. Bolker på 50; eksisterende CT-låser, standardkontroll og tjenestevern gjelder.
- Alle modellroller i Hermes bruker Sonnet via Claude-abonnementet. ChatGPT vurderer en ny metode og mottar kompakt sluttresultat; ingen automatisk OpenAI-kontrollør i Hermes.
- Isolert Hermes-agent kjører uten gateway, minne, bakgrunnskontroll eller delegering. Kun terminalverktøy for avgrensede kildeoppgaver. Runtime-arbeid gjøres av kvalifiserte faste n8n-jobber.
- Hard grense per vedvarende oppgave-ID: høyst 6 faktiske Sonnet-kall, inkludert komprimering og feilforsøk. Før hvert kall reserveres høyst 800 outputtokens; samlet reservasjon kan aldri overstige 5000. Faktisk maksimalt seks ganger 800 = 4800 tokens. Maksimal serialisert request er 120000 byte, og oppgaveprompt 12000 byte.
- Reservasjonen skrives og fsync-es under fil-lås før leverandøren kalles. Nytt agentobjekt, prosess, vurdering eller retteforsøk nullstiller ikke budsjettet. Korrupte eller ukjente budsjettfiler avvises. Ingen automatisk økning eller nullstilling.
- Budsjettstopp er SystemExit før neste leverandørkall. Oppgaven avgrenses på nytt; allerede kvalifiserte n8n-mål fortsetter. Høyst ett retteforsøk innen det samme budsjettet.
- Abonnementsvakten krever verifisert abonnement, avslått ekstraforbruk, ingen API-overstyring og tom fallback-liste. Betalingsinnstillinger endres ikke.
- Kjørings-ID, faktisk før/etter-versjon, tilbakeføringsbevis og publisering lagres i kort sjekkpunkt. Et fast skript følger n8n til sluttresultat; ingen modellpolling per steg.
- Målet er minst 80 prosent færre ChatGPT-runder. Mål faktisk forbruk per gjennomført oppdatering, ikke antall startet kodearbeid eller tester.

Adapterkontrakten kontrolleres før modellbruk: native Claude Code må ha max-turns 1, ingen native verktøy, null interne retries og avslått native komprimering. Både synkron og asynkron adapter må gå gjennom samme tellende _create. Endres denne kontrakten, stoppes kjøringen før inferens. Dette er kontrollert mot den faktisk installerte adapteren; budsjettene beskytter ikke mot at en administrator bevisst endrer programfiler eller oppretter en ny oppgave-ID.
