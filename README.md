# Cloudera Blueprint: Once-Only Principle Demo

[![Author-Ian Brooks](https://img.shields.io/badge/Author-Ian%20Brooks-555555)](https://github.com/BrooksIan)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](#license)
[![Python](https://img.shields.io/badge/Python-3.13-blue.svg)](requirements.txt)
[![Cloudera Blueprint](https://img.shields.io/badge/Cloudera-Blueprint-f96702.svg)](METADATA.yaml)
[![Stars](https://img.shields.io/github/stars/BrooksIan/cloudera-once-only-demo?logo=github&cacheSeconds=300)](https://github.com/BrooksIan/cloudera-once-only-demo/stargazers)
[![Forks](https://img.shields.io/github/forks/BrooksIan/cloudera-once-only-demo?logo=github&cacheSeconds=300)](https://github.com/BrooksIan/cloudera-once-only-demo/network/members)

<p align="center">
  <img src="assets/cover.png" alt="Once-Only Principle Demo" width="450" />
</p>

<p align="center">
  <strong>Read this page in your language:</strong><br/>
  <a href="README.md">English</a> ·
  <a href="docs/languages/demo-overview.es.md">Español</a> ·
  <a href="docs/languages/demo-overview.fr.md">Français</a> ·
  <a href="docs/languages/demo-overview.de.md">Deutsch</a> ·
  <a href="docs/languages/demo-overview.it.md">Italiano</a> ·
  <a href="docs/languages/demo-overview.el.md">Ελληνικά</a>
</p>

> **Non-English speaker?** The demo console and the agent both speak your language — pick it in the console's Agent tab, and the agent answers in it. The pages above summarize this demo in your language; this English README remains the complete, authoritative documentation.

## Table of Contents

- [Overview](#overview)
- [Demo](#demo)
- [Use Case](#use-case)
- [Key Features](#key-features)
- [Quickstart](#quickstart)
- [Architecture / Software Components](#architecture--software-components)
- [Target Audience](#target-audience)
- [Repository Structure](#repository-structure)
- [Prerequisites](#prerequisites)
- [Hardware Requirements](#hardware-requirements)
- [Documentation](#documentation)
- [Documentation in your language](#documentation-in-your-language)
- [License](#license)

## Overview

[comment]: <> (Why: First impression for catalog visitors and GitHub readers. Answer "what is this and why Cloudera?" in one scannable paragraph. Audience: executives, architects, and developers browsing the catalog.)

The Once-Only Principle Demo is a Cloudera Blueprint that shows a governed agent enforcing the EU once-only principle (SDGR Article 14) on Cloudera AI: a citizen applying for a childcare subsidy never re-submits a document the state already holds. The agent pre-fills the application from scoped register data, cites every value with its source and as-of date, surfaces a stale-register discrepancy, asks for exactly one real document, and refuses out-of-scope requests — with enforcement in tool code, never in the prompt. It is the first packaged demo instance of the [EU Public-Sector Agent Demo Kit](https://github.com/BrooksIan/cloudera-se-publicsector-kit) pattern.

## Demo

[comment]: <> (Why: Proof that the blueprint works end-to-end. A Reprise or recorded walkthrough lowers adoption friction for SEs and customers who won't clone the repo first. Audience: sales, SEs, and evaluators.)

Reprise walkthrough: *(link populated on publish)*

Until the recording is published, the demo is fully scripted in [`docs/demo-runbook.md`](docs/demo-runbook.md): seven beats — legacy 21-field form, scoped pre-fill with citations, stale residency-register discrepancy, the single real document ask, typed refusal for out-of-scope domains, the deterministic draft determination, and the audit trail — each mapped to a fixture document and a compliance claim (SDGR Art. 14, GDPR 5(1)(b)/(c)/5(2)).

## Use Case

[comment]: <> (Why: Connects technical components to a business problem. Helps catalog filters and internal reviewers assess industry fit and alignment. Audience: solution architects and customer stakeholders validating relevance.)

EU member states must implement the once-only technical system under the Single Digital Gateway Regulation: when a citizen supplies information to one public authority, the administration re-uses it — with consent and purpose limitation — instead of asking again. Agencies need AI agents that pre-fill applications from register data while staying inside GDPR purpose limitation and data-minimisation bounds. This blueprint demonstrates exactly that boundary: the model requests, the scope registry decides, the audit trail proves it.

## Key Features

[comment]: <> (Why: Scannable differentiators for the catalog detail page and README skimmers. Keep these outcome-oriented, not implementation details. Audience: architects comparing blueprints and developers scanning for capabilities.)

- **Deterministic enforcement core** — field-level reuse scopes in a versioned YAML registry, typed `TypedRefusal` objects, and purpose-tagged audit events; only the agent loop touches the network.
- **Cited pre-fill with staleness detection** — every pre-filled value carries its source register and as-of date; a deterministic discrepancy check (90-day staleness rule) triggers the single real document ask.
- **Append-only audit trail** — JSONL middleware around every tool call, with optional replication to an Agent Ops & Metrics sink (`ONCE_ONLY_OPS_URL`); every run is stamped with a `trace_id`.
- **Hosted agent endpoint** — the governed agent is also deployable as a CML model (`3_model-once-only-endpoint/`) with a REST-style contract Agent Studio workflows can call, unchanged from the console experience.
- **Two-backend design** — Phase 1 reads registers from Mistral Libraries; Phase 2 swaps in HiveServer2/Iceberg/Ranger (`ONCE_ONLY_BACKEND=sql`) with the tool interface unchanged.
- **Deterministic eligibility decision** — the `once-only-eligibility` Mistral workflow applies fixed, versioned rules (`rule_version`-pinned; never an LLM) to the registers and appends the determination to an append-only Iceberg decision log. The chat tool waits for the workflow's terminal state and hands the full outcome to the agent, so it narrates per-rule reasons in the same reply; a read-only `check_workflow_status` tool covers executions that finish late.
- **One-command CML deployment** — packaged as a CML Workbench AMP: install deps, verify deployment connectivity, upload fixtures into a Mistral library, launch the demo console (TypeScript by default; Streamlit fallback).

## Quickstart

[comment]: <> (Why: The minimum path from clone to working demo. Reduces time-to-first-success for developers and SEs running the blueprint in a lab. Link out to Reprise or docs if setup is long. Audience: hands-on implementers.)

### Deploy as a CML AMP (recommended)

1. In CML, create a project from this git repo.
2. At install, fill the prompted environment variables: `MISTRAL_BASE_URL` and `MISTRAL_API_KEY` (required), `MISTRAL_MODEL`, `DEMO_LIBRARY_NAME` (optional; defaults to `Once-Only Demo`).
3. The AMP runs: dependency install → **preflight doctor** (one-pass health check with a pass/fail table) → fixture upload (parallel, idempotent) → **workflow registration** (blocks until live) → demo console + **dedicated workflow worker** applications.
4. Workflow registration is fully in-container: the AMP starts the worker SDK (`python -m worker.entrypoints.worker`), which self-registers the `once-only-register-loader` workflow with the Mistral platform under deployment `deployment-once-only-register-loader`. No Mistral CLI and no AI Studio clicks are needed. Two components keep the deployment live: the **Workflow worker** application (long-running, restarts itself if it exits) and a **supervisor thread in the console** (checks every 60s and restarts a worker if the workflow loses its polling one). If anything misbehaves, run the doctor session first and check `outputs/worker_process.log` from the console's Environment tab. Set `ONCE_ONLY_AUTO_REGISTER=0` to disable, or override the deployment name with `ONCE_ONLY_WORKFLOW_DEPLOYMENT`.

### Run locally

1. Clone the repository.
2. `cp .env.example .env` and fill in `MISTRAL_API_KEY` and `MISTRAL_BASE_URL`.
3. `uv sync`, then `set -a && source .env && set +a`.
4. `uv run python 1_session-upload-kit/upload_kit.py` to upload the fixtures into your library.
5. `uv run streamlit run app/demo_console.py` and open the Agent Console tab.
6. **Prefer another language?** The default console is TypeScript and speaks Español, Français, Deutsch, Italiano, Ελληνικά, and English — pick one in the Agent tab and the agent answers in the same language. Force the legacy Streamlit console with `CONSOLE_MODE=streamlit`.
7. Run the tests any time with `uv run pytest tests/`.

## Architecture / Software Components

![Platform split: Cloudera Applied AI (CML) vs Mistral Applied AI](docs/images/platform-split.jpeg)

[comment]: <> (Why: Shows how Cloudera products and supporting services fit together. Helps platform teams validate dependencies and security review scope. Audience: architects, platform engineers, and technical reviewers.)

- **Cloudera AI (CML) Workbench AMP** — hosts the demo console and install sessions in the customer's or SE's workspace.
- **Cloudera Applied AI (Mistral serving) — externally hosted** — serves the Mistral model and the Libraries API that backs the register documents in Phase 1, plus the `once-only-register-loader` Mistral workflow that provisions the Iceberg registers (launched by the agent's `start_register_load` tool or the console button).
- **Governed tool layer** (`tools/once_only/`) — scope registry, typed-refusal tools, discrepancy check, and audit middleware between the model and the data.
- **TypeScript demo console** (React SPA + Fastify BFF, six languages) — deployment check, library inspector, scope-registry viewer, agent console with tool-event expanders, and audit-trail viewer. Legacy Streamlit console kept as fallback (`app/demo_console.py`).
- **Phase 2 targets** — Agent Studio workflow orchestration with Iceberg registers, Ranger policy enforcement, and Cloudera DataFlow (NiFi) register sync behind the same tool interface.

Component and data-flow diagram: [`docs/architecture.md`](docs/architecture.md).

```mermaid
flowchart LR
    subgraph AMP["CML Workbench AMP (this repo)"]
        INST["Install sessions<br/>0: deps · 1: fixture upload"]
        UI["TypeScript Demo Console<br/>agent chat · tool events · audit viewer<br/>six languages → en es fr de it el"]
        EP["Hosted Agent Endpoint<br/>3_model-once-only-endpoint<br/>health / audit / reset / run"]
        AGENT["Agent Loop<br/>tools/once_only/agent.py"]
        TOOLS["Governed Tool Layer<br/>tools/once_only/tools_core.py"]
        WFC["Workflows Client<br/>tools/workflows_api.py"]
        REG["Scope Registry<br/>config/reuse_scope.yaml"]
        AUDIT["Audit Middleware<br/>JSONL + trace_id"]
    end

    subgraph MAA["Cloudera Applied AI (Mistral) — externally hosted"]
        LLM["Mistral model<br/>mistral-medium-latest"]
        LIB["Mistral Library: Once-Only Demo<br/>7 NSIA fixture documents"]
        MWF["Mistral Workflows<br/>once-only-register-loader<br/>once-only-eligibility"]
    end

    subgraph CDP["Cloudera Data Platform (Phase 2)"]
        HS2["HiveServer2<br/>JWT Bearer (default) / PLAIN / NOSASL"]
        RANGER["Apache Ranger<br/>field-level policies"]
        ICE["Apache Iceberg<br/>nsia_registers tables<br/>+ nsia_register_decisions log"]
        OPS["Agent Ops & Metrics<br/>audit sink"]
    end

    INST -->|"uploads fixtures"| LIB
    UI --> AGENT
    EP --> AGENT
    AGENT -->|"tool-call loop<br/>HTTPS to external serving"| LLM
    AGENT --> TOOLS
    TOOLS --> REG
    TOOLS --> AUDIT
    TOOLS -->|"Phase 1: ONCE_ONLY_BACKEND=library"| LIB
    TOOLS -->|"Phase 2: ONCE_ONLY_BACKEND=sql"| HS2
    TOOLS -->|"start_register_load tool<br/>(gated by ONCE_ONLY_ENABLE_PROVISIONING)"| WFC
    TOOLS -->|"decide_application tool<br/>(waits for terminal state,<br/>returns decision + reasons)"| WFC
    TOOLS -->|"check_workflow_status tool<br/>(read-only follow-up)"| WFC
    WFC -->|"POST /v1/workflows/once-only-register-loader/execute<br/>jdbc_url · JWT · database"| MWF
    MWF -->|"impyla over HTTP<br/>idempotent DDL + seed"| HS2
    HS2 --> RANGER --> ICE
    AUDIT -->|"ONCE_ONLY_OPS_URL"| OPS

    style MAA stroke-dasharray: 6 4
```

The Mistral model and the register-loader workflow run externally in Cloudera
Applied AI — the AMP reaches them only over HTTPS (`MISTRAL_BASE_URL` with
`MISTRAL_API_KEY`); nothing model-side runs inside CML. Governance stays local:
the model only proposes tool calls, the scope registry decides what may be
read, typed refusals are produced by tool code, and every call lands in the
append-only audit trail — the same contract whether the backend is the Mistral
library (Phase 1) or Iceberg registers through HiveServer2 with JWT auth
(Phase 2). The `start_register_load` tool launches the externally hosted
register-loader workflow, which writes the register seed data back into
Iceberg over HiveServer2; the `decide_application` tool launches the
eligibility workflow, waits for its terminal state, and returns the
deterministic determination — with `check_workflow_status` as a read-only
follow-up for runs that finish after the wait budget.

## Target Audience

[comment]: <> (Why: Sets expectations for skill level and role so readers self-select before investing in deployment. Also guides catalog positioning and demo narrative. Audience: blueprint authors and catalog curators; indirectly helps readers.)

- Sales engineers demonstrating SDGR/once-only compliance scenarios to EU public-sector accounts.
- Solution architects evaluating the governed-agent pattern (scope enforcement, typed refusals, auditability).
- Blueprint authors packaging further public-sector demos from the kit template.

## Repository Structure

[comment]: <> (Why: Orients new contributors and forked repos to where code, deploy configs, and metadata live. Keeps blueprint repos consistent across the catalog. Audience: developers extending the blueprint and reviewers auditing repo completeness.)

| Path | Description |
| --- | --- |
| `.project-metadata.yaml` | AMP install runbook (runtimes, env vars, tasks) |
| `0_session-install-deps/` | AMP install session: Python dependencies |
| `1_session-upload-kit/` | AMP session: connectivity check + fixture upload into the Mistral library |
| `2_app-demo-console/` | TypeScript demo console (React SPA + Fastify BFF) and the AMP application launcher; auto-selects Node runtime, Streamlit fallback |
| `3_model-once-only-endpoint/` | AMP model: hosted agent endpoint (health / audit / reset / run actions, trace_id correlation) |
| `app/` | Legacy Streamlit console source (fallback mode) |
| `config/` | Versioned once-only field reuse-scope registry (`reuse_scope.yaml`) |
| `fixtures/` | Synthetic NSIA demo environment (7 documents with deliberate tensions) |
| `tools/once_only/` | Governed tool layer: registry, tools, audit, agent loop |
| `tools/libraries_api.py` | Minimal Mistral Libraries API client |
| `tools/workflows_api.py` | Minimal Mistral Workflows API client (trigger + poll) |
| `tools/provision_iceberg.py` | Direct Iceberg provisioning script (workflow-free fallback) |
| `mistral-workflow/` | Mistral workflow app (canonical `mistral.json` + worker module) carrying two workflows: `once-only-register-loader` (idempotent Iceberg provisioning) and `once-only-eligibility` (deterministic rule-based decision, appends to `nsia_register_decisions`); registered at AMP launch by the console's auto-registrar, or manually with `mistral apps deploy` |
| `tests/` | Deterministic tests for the enforcement core (no network) |
| `docs/` | Demo runbook, architecture diagram, CML + Mistral patterns |
| `docs/images/` | Image assets for the README and documentation |
| `assets/` | Cover image |
| `METADATA.yaml` | Catalog metadata for the Cloudera blueprint website |

## Prerequisites

[comment]: <> (Why: Surfaces blockers before someone starts deployment—entitlements, API keys, tooling. Reduces failed installs and support churn. Audience: developers and SEs preparing an environment.)

- Cloudera AI workspace with permission to create projects and launch applications.
- Mistral deployment URL and an app key with Editor permission on the demo library.
- Python 3.13+ with [uv](https://docs.astral.sh/uv/) for local runs (the CML runtime provides Python 3.13 for the AMP).
- No GPU: model inference is remote; the demo console and tool layer are CPU-only.

## Hardware Requirements

[comment]: <> (Why: Sets realistic expectations for demo vs. production sizing. Helps SEs pick lab instances and customers plan capacity. Audience: platform engineers and infrastructure teams provisioning environments.)

| Deployment | Minimum |
| --- | --- |
| Launchable / demo | 2 vCPU, 8 GB RAM, 5 GB storage — no GPU (LLM inference is remote) |
| Production / enterprise | 4 vCPU, 16 GB RAM, 20 GB storage — no GPU required; Phase-2 backends (Iceberg, Ranger, DataFlow) size with the existing platform, not this demo |

## Documentation

[comment]: <> (Why: Points to deeper material without bloating the README. Optional but valuable for complex blueprints. Audience: implementers who need runbooks, API refs, or video overviews beyond the quickstart.)

- [Demo runbook](docs/demo-runbook.md) — six beats mapped to fixtures and compliance claims.
- [Architecture diagram](docs/architecture.md) — component and data-flow view, Phase 1 and Phase 2.
- [CML + Mistral integration patterns](docs/cml-mistral-patterns.md) — eleven reusable patterns with selection guide.
- [Kit template](https://github.com/BrooksIan/cloudera-se-publicsector-kit) — the demo-kit pattern this repo instantiates.
- [CML AMP packaging conventions](https://github.com/cloudera/CML_Community_AMP_Template) — the template this repo follows.
- [Cloudera AI documentation](https://docs.cloudera.com/machine-learning/) — workspace, applications, AMP catalog.

## Documentation in your language

[comment]: <> (Why: EU-facing blueprint — SEs and customers work in their own language. Points to translated overview pages without duplicating deployment detail. Audience: non-English-speaking evaluators and delivery teams.)

The demo console and the agent endpoint support six languages (English, Español, Français, Deutsch, Italiano, Ελληνικά). Translated overview pages live under [`docs/languages/`](docs/languages/README.md):

- [Español](docs/languages/demo-overview.es.md)
- [Français](docs/languages/demo-overview.fr.md)
- [Deutsch](docs/languages/demo-overview.de.md)
- [Italiano](docs/languages/demo-overview.it.md)
- [Ελληνικά](docs/languages/demo-overview.el.md)

English remains the authoritative documentation; the translated pages cover the demo story, use case, key features, quickstart, and how console/answer localization works.

## License

MIT — see [LICENSE](LICENSE).
