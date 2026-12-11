# Dimostrazione del principio once-only

> Questa pagina è un riassunto tradotto. La documentazione in inglese ([README](../../README.md)) fa fede.

## Cosa dimostra questa demo

Questo Blueprint Cloudera mostra un agente governato che applica il principio once-only dell'UE (articolo 14 del regolamento SDGR) su Cloudera AI: una cittadina che richiede un sussidio per l'assistenza all'infanzia non presenta mai due volte un documento che lo Stato possiede già. L'agente pre-compila la domanda con dati di registri a perimetro delimitato, cita ogni valore con il registro di origine e la data di validità, rileva una discrepanza dovuta a un registro non aggiornato, chiede un solo documento reale e rifiuta le richieste fuori perimetro — l'applicazione delle regole avviene nel codice degli strumenti, mai nel prompt.

## Caso d'uso

Gli Stati membri dell'UE devono implementare il sistema tecnico once-only ai sensi del regolamento sul Gateway Digitale Unico: quando una cittadina fornisce un'informazione a un'autorità pubblica, l'amministrazione la riutilizza — con consenso e limitazione della finalità — invece di richiederla di nuovo. Questo blueprint dimostra esattamente quel confine: il modello richiede, il registro di perimetro decide, la traccia di audit lo dimostra (GDPR 5(1)(b)/(c)/5(2)).

## Caratteristiche principali

- **Nucleo di applicazione deterministico** — perimetri di riutilizzo per campo in un registro YAML versionato, rifiuti tipizzati, eventi di audit etichettati per finalità.
- **Pre-compilazione con fonti e rilevamento dell'obsolescenza** — ogni valore indica il registro di origine e la data; una regola deterministica dei 90 giorni attiva la richiesta dell'unico documento reale.
- **Traccia di audit append-only** — JSONL su ogni chiamata agli strumenti, con `trace_id` per ogni esecuzione.
- **Endpoint agente ospitato** — distribuibile come modello CML con lo stesso contratto usato dalla console.
- **Decisione di idoneità deterministica** — regole fisse e versionate, mai un LLM.

## Esecuzione locale

1. Clonare il repository.
2. `cp .env.example .env` e compilare `MISTRAL_API_KEY` e `MISTRAL_BASE_URL`.
3. `uv sync`, poi `set -a && source .env && set +a`.
4. `uv run python 1_session-upload-kit/upload_kit.py` per caricare i documenti di esempio nella propria libreria.
5. `uv run streamlit run app/demo_console.py` e aprire la scheda Agent Console.

## La console nella tua lingua

La console (sia quella Streamlit classica sia la nuova console TypeScript) è disponibile in **italiano, spagnolo, francese, tedesco, greco e inglese**: seleziona la lingua nella scheda dell'agente. L'agente risponde nella lingua scelta; i codici di clausola legali e i nomi dei registri restano in inglese, così come compaiono nell'audit.

## Documentazione completa (in inglese)

- [Runbook della demo](../demo-runbook.md)
- [Diagramma dell'architettura](../architecture.md)
- [Pattern di integrazione CML + Mistral](../cml-mistral-patterns.md)
