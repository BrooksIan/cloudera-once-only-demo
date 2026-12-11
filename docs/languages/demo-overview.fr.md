# Démonstration du principe « une seule demande » (Once-Only)

> Cette page est un résumé traduit. La documentation en anglais ([README](../../README.md)) fait autorité.

## Ce que démontre cette démo

Ce Blueprint Cloudera montre un agent gouverné appliquant le principe du « only once » de l'UE (article 14 du règlement SDGR) sur Cloudera AI : une citoyenne demandant une subvention pour la garde d'enfants ne soumet jamais deux fois un document que l'État détient déjà. L'agent pré-remplit la demande à partir de données de registres au périmètre délimité, cite chaque valeur avec son registre source et sa date de validité, détecte une divergence due à un registre obsolète, ne demande qu'un seul document réel et refuse les demandes hors périmètre — le contrôle s'effectue dans le code des outils, jamais dans le prompt.

## Cas d'usage

Les États membres de l'UE doivent déployer le système technique « only once » du règlement sur le guichet numérique unique : lorsqu'une citoyenne fournit une information à une autorité publique, l'administration la réutilise — avec consentement et limitation des finalités — au lieu de la redemander. Ce blueprint démontre précisément cette frontière : le modèle demande, le registre de périmètre décide, la piste d'audit le prouve (RGPD 5(1)(b)/(c)/5(2)).

## Fonctionnalités clés

- **Cœur d'application déterministe** — périmètres de réutilisation par champ dans un registre YAML versionné, refus typés, événements d'audit étiquetés par finalité.
- **Pré-remplissage sourcé avec détection d'obsolescence** — chaque valeur indique son registre source et sa date ; une règle déterministe de 90 jours déclenche la demande de l'unique document réel.
- **Piste d'audit en append-only** — JSONL autour de chaque appel d'outil, avec un `trace_id` par exécution.
- **Point de terminaison d'agent hébergé** — déployable comme modèle CML avec le même contrat que la console.
- **Décision d'éligibilité déterministe** — règles fixes et versionnées, jamais un LLM.

## Exécution locale

1. Clonez le dépôt.
2. `cp .env.example .env` et renseignez `MISTRAL_API_KEY` et `MISTRAL_BASE_URL`.
3. `uv sync`, puis `set -a && source .env && set +a`.
4. `uv run python 1_session-upload-kit/upload_kit.py` pour téléverser les documents d'exemple dans votre bibliothèque.
5. `uv run streamlit run app/demo_console.py` et ouvrez l'onglet Agent Console.

## La console dans votre langue

La console (Streamlit historique et nouvelle console TypeScript) est disponible en **français, espagnol, allemand, italien, grec et anglais** : sélectionnez la langue dans l'onglet de l'agent. L'agent répond dans la langue choisie ; les codes de clause juridiques et les noms de registres restent en anglais, tels qu'ils figurent dans l'audit.

## Documentation complète (en anglais)

- [Runbook de la démo](../demo-runbook.md)
- [Diagramme d'architecture](../architecture.md)
- [Modèles d'intégration CML + Mistral](../cml-mistral-patterns.md)
