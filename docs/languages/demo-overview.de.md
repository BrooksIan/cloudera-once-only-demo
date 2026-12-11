# Demonstration des Once-Only-Prinzips

> Diese Seite ist eine übersetzte Zusammenfassung. Die englische Dokumentation ([README](../../README.md)) ist maßgeblich.

## Was diese Demo zeigt

Dieses Cloudera Blueprint zeigt einen geregelten Agenten, der das EU-Once-Only-Prinzip (Artikel 14 der SDGR-Verordnung) auf Cloudera AI durchsetzt: Eine Bürgerin, die einen Zuschuss für Kinderbetreuung beantragt, muss kein Dokument erneut einreichen, das der Staat bereits besitzt. Der Agent füllt den Antrag aus abgegrenzten Registerdaten vor, belegt jeden Wert mit Quellregister und Stichtag, erkennt eine Diskrepanz durch ein veraltetes Register, fordert genau ein echtes Dokument an und lehnt Anfragen außerhalb des Anwendungsbereichs ab — die Durchsetzung erfolgt im Tool-Code, niemals im Prompt.

## Anwendungsfall

Die EU-Mitgliedstaaten müssen das technische Once-Only-System gemäß der Single-Digital-Gateway-Verordnung implementieren: Erteilt eine Bürgerin einer öffentlichen Stelle Informationen, verwendet die Verwaltung diese wieder — mit Einwilligung und Zweckbindung — statt sie erneut abzufragen. Dieses Blueprint zeigt genau diese Grenze: Das Modell fordert an, das Scope-Register entscheidet, die Audit-Aufzeichnung weist es nach (DSGVO 5(1)(b)/(c)/5(2)).

## Hauptfunktionen

- **Deterministischer Durchsetzungskern** — feldgenaue Wiederverwendungsbereiche in einem versionierten YAML-Register, typisierte Ablehnungen und zweckgebundene Audit-Ereignisse.
- **Belegtes Pre-Filling mit Veraltungserkennung** — jeder Wert nennt sein Quellregister und Datum; eine deterministische 90-Tage-Regel löst die Anfrage nach dem einen echten Dokument aus.
- **Append-only-Audit-Aufzeichnung** — JSONL um jeden Tool-Aufruf, mit `trace_id` pro Ausführung.
- **Gehosteter Agent-Endpunkt** — als CML-Modell mit demselben Vertrag wie die Konsole bereitstellbar.
- **Deterministische Entscheidungsfindung** — feste, versionierte Regeln, nie ein LLM.

## Lokale Ausführung

1. Repository klonen.
2. `cp .env.example .env` und `MISTRAL_API_KEY` sowie `MISTRAL_BASE_URL` eintragen.
3. `uv sync`, danach `set -a && source .env && set +a`.
4. `uv run python 1_session-upload-kit/upload_kit.py`, um die Beispieldokumente in Ihre Bibliothek hochzuladen.
5. `uv run streamlit run app/demo_console.py` und den Tab „Agent Console" öffnen.

## Die Konsole in Ihrer Sprache

Die Konsole (sowohl das klassische Streamlit als auch die neue TypeScript-Konsole) ist in **Deutsch, Spanisch, Französisch, Italienisch, Griechisch und Englisch** verfügbar: Wählen Sie die Sprache im Agent-Tab. Der Agent antwortet in der gewählten Sprache; rechtliche Klauselcodes und Registernamen bleiben auf Englisch, so wie sie in der Audit-Aufzeichnung stehen.

## Vollständige Dokumentation (englisch)

- [Demo-Runbook](../demo-runbook.md)
- [Architekturdiagramm](../architecture.md)
- [CML- + Mistral-Integrationsmuster](../cml-mistral-patterns.md)
