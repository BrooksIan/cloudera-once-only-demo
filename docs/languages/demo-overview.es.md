# Demostración del principio de única solicitud (Once-Only)

> Esta página es un resumen traducido. La documentación en inglés ([README](../../README.md)) es la fuente autorizada.

## Qué muestra esta demo

Este Blueprint de Cloudera muestra un agente gobernado que aplica el principio de única solicitud de la UE (artículo 14 del Reglamento SDGR) en Cloudera AI: una ciudadana que solicita un subsidio de cuidado infantil nunca vuelve a presentar un documento que el Estado ya posee. El agente pre-rellena la solicitud con datos de registros delimitados, cita cada valor con su registro de origen y fecha de vigencia, detecta una discrepancia por un registro obsoleto, pide exactamente un documento real y rechaza solicitudes fuera de ámbito — con la aplicación en el código de herramientas, nunca en el prompt.

## Caso de uso

Los Estados miembros de la UE deben implementar el sistema técnico de única solicitud bajo el Reglamento del Portal Digital Único: cuando una ciudadana facilita información a una autoridad pública, la administración la reutiliza — con consentimiento y limitación de finalidad — en lugar de volver a pedirla. Este blueprint demuestra exactamente ese límite: el modelo solicita, el registro de ámbito decide, la pista de auditoría lo demuestra (RGPD 5(1)(b)/(c)/5(2)).

## Características clave

- **Núcleo de aplicación determinista** — ámbitos de reutilización por campo en un registro YAML versionado, rechazos tipados y eventos de auditoría con etiqueta de finalidad.
- **Pre-relleno citado con detección de obsolescencia** — cada valor indica su registro de origen y fecha; una regla determinista de 90 días activa la petición del único documento real.
- **Pista de auditoría de solo anexado** — JSONL en cada llamada a herramientas, con `trace_id` por ejecución.
- **Endpoint de agente alojado** — desplegable como modelo de CML con el mismo contrato que usa la consola.
- **Decisión de elegibilidad determinista** — reglas fijas y versionadas, nunca un LLM.

## Cómo ejecutarla localmente

1. Clone el repositorio.
2. `cp .env.example .env` y rellene `MISTRAL_API_KEY` y `MISTRAL_BASE_URL`.
3. `uv sync`, luego `set -a && source .env && set +a`.
4. `uv run python 1_session-upload-kit/upload_kit.py` para subir los documentos de ejemplo a su biblioteca.
5. `uv run streamlit run app/demo_console.py` y abra la pestaña Agent Console.

## Consola en su idioma

La consola (tanto la Streamlit clásica como la nueva consola TypeScript) está disponible en **español, francés, alemán, italiano, griego e inglés**: seleccione el idioma en la pestaña del agente. El agente responde en el idioma elegido; los códigos de cláusula legales y los nombres de los registros permanecen en inglés, tal como aparecen en la auditoría.

## Documentación completa (en inglés)

- [Runbook de la demo](../demo-runbook.md)
- [Diagrama de arquitectura](../architecture.md)
- [Patrones CML + Mistral](../cml-mistral-patterns.md)
