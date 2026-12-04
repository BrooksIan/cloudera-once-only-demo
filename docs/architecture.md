# Once-Only Principle Demo — Architecture

## Phase 1 — Library-backed registers (this repo)

The demo runs inside a Cloudera AI workspace. The Mistral model is externally
hosted in Cloudera Applied AI and is reached only over HTTPS; it only proposes
tool calls. Every data access, refusal, and audit record is produced by
deterministic tool code running locally.

```mermaid
flowchart LR
    subgraph CML["Cloudera AI Workspace (CML Workbench AMP)"]
        UI["Streamlit Demo Console<br/>(agent chat, tool events, audit viewer)"]
        AGENT["Agent Loop<br/>tools/once_only/agent.py"]
        TOOLS["Governed Tool Layer<br/>tools/once_only/tools_core.py"]
        REG["Scope Registry<br/>config/reuse_scope.yaml (v2026.1)"]
        AUDIT["Append-only Audit Trail<br/>outputs/audit.jsonl"]
        BACKEND["LibraryBackend<br/>Phase 1"]
    end

    subgraph MAA["Cloudera Applied AI — externally hosted"]
        LLM["Mistral model<br/>(mistral-medium-latest)"]
        LIB["Mistral Library: Once-Only Demo<br/>7 NSIA fixture documents"]
    end

    UI --> AGENT
    AGENT -->|"tool-call loop (HTTPS)"| LLM
    AGENT --> TOOLS
    TOOLS --> REG
    TOOLS --> AUDIT
    TOOLS --> BACKEND
    BACKEND -->|text_content| LIB

    style MAA stroke-dasharray: 6 4
```

### Data flow per demo beat

1. **Legacy form** — the agent reads the 21-field legacy form fixture; nothing
   leaves the library.
2. **Scoped pre-fill** — the model calls `get_register_fields`; the registry
   allows exactly five fields; the backend reads them from the register
   documents; every value returns with source register and as-of date.
3. **Stale register** — the model calls `check_discrepancy`; the residency
   register is 90+ days stale against the demo date, so the discrepancy is
   deterministic, not model-judged.
4. **One real ask** — `request_missing_document` requests only the childcare
   enrollment record (absent from the child-benefit register).
5. **Typed refusal** — any request for health/banking/tax-debt/criminal-record
   domains returns a `TypedRefusal` from the tool layer and is logged with
   outcome `denied`.
6. **Audit trail** — every tool call was already written as a purpose-tagged
   JSONL event; the console displays it.

## Phase 2 — Cloudera-native backends (implemented)

Same tool interface; only the backend file changes. Activate with
`ONCE_ONLY_BACKEND=sql` plus `ONCE_ONLY_HS2_JDBC_URL` and a CDW JWT token
(`ONCE_ONLY_HS2_JWT`, falling back to `ONCE_ONLY_HS2_PASSWORD`).

The SQL backend (`tools/once_only/tools_core.py` `SqlBackend`) connects to
HiveServer2 with impyla: JWT Bearer auth is the default (`NOSASL` + Bearer
token); PLAIN user/password and NOSASL remain available via
`ONCE_ONLY_HS2_AUTH`. `case_id` is bound server-side by `get_register_fields`
before every backend call, so agent-supplied case IDs never reach the query.

Same tool interface; only the backend file changes.

The agent is additionally hosted as a CML model endpoint
(`3_model-once-only-endpoint/endpoint.py`, deployed by the AMP): callers
(Agent Studio workflows, the demo console, scripts) POST
`{"action": "run", "message": ...}` and receive `final`, `tool_events`, and a
`trace_id`; every audit event from that run carries the same `trace_id`, and
is replicated to the Agent Ops & Metrics sink when `ONCE_ONLY_OPS_URL` is set.

The register seed data is provisioned by the Mistral workflow
`once-only-register-loader` (`mistral-workflow/`), launched either from the
console's Phase 2 button or by the agent's governed `start_register_load` tool.
The workflow receives the HiveServer2 JDBC URL, a CDW JWT, and the target
database, connects with impyla over HTTP transport, and performs idempotent
DDL + seed against the `nsia_registers` Iceberg tables.

A second workflow on the same worker, `once-only-eligibility`, computes the
deterministic eligibility decision: fixed, versioned rules
(`RULE_VERSION = 2026.12-v1`) evaluated in pure Python against the register
rows — never an LLM — with the determination appended to the
`nsia_register_decisions` Iceberg log. Both workflows follow the same
activity pattern: workflow bodies run on Temporal's deterministic sandboxed
event loop (no threads, no I/O), and all blocking HiveServer2 work lives in
`@activity` functions (`load_registers_activity`,
`decide_application_activity`) with a 300s `start_to_close_timeout`, a 60s
impyla socket timeout, and a small retry budget sized to survive a stale
platform worker after a fresh registration. The chat agent's
`decide_application` tool executes the workflow and blocks on its terminal
state (up to ~180s), returning the full outcome to the model; a read-only
`check_workflow_status` tool fetches results for executions that finish
after that budget. Guarded connection cleanup (`conn.close()` wrapped in
`try/except`) keeps impyla teardown failures from masking the real error.

**Workflow registration** is fully self-contained in the CML container. The
AMP's `Register Mistral workflow` session (and the console's auto-registrar)
runs the worker SDK entrypoint (`python -m worker.entrypoints.worker`) as a
child process. When that worker connects to the platform's Temporal queue it
self-registers every workflow spec it carries, which creates the workflow
deployment `deployment-once-only-register-loader` on the Mistral platform.
No CLI, no archive upload, and no GitHub cloud build are involved — all three
are unsupported on the Cloudera deployment. The worker process stays alive
for the container's lifetime and is what executes workflow runs.

```mermaid
flowchart LR
    subgraph CAS["Cloudera Agent Studio (workflow host)"]
        WF["Once-only workflow<br/>same tool schemas"]
    end

    subgraph CML["CML Workspace (AMP)"]
        REG["workflow_registrar.py<br/>spawns worker entrypoint"] --> WK["Worker process<br/>worker.entrypoints.worker"]
        EP["endpoint.py api_wrapper<br/>health / audit / reset / run"]
        WFC["workflows_api.py client"]
    end

    subgraph MAA["Cloudera Applied AI — externally hosted"]
        TQ["Temporal queue"] ---
        MWF["Mistral Workflows<br/>once-only-register-loader<br/>once-only-eligibility"]
    end

    subgraph PLATFORM["Cloudera Data Platform"]
        ICE["Apache Iceberg<br/>nsia_registers tables"]
        DEC[("nsia_register_decisions<br/>append-only decision log")]
        RANGER["Apache Ranger<br/>field-level policies"]
        NIFI["Cloudera DataFlow (NiFi)<br/>register sync from source systems"]
        OPS["Agent Ops & Metrics<br/>audit sink"]
    end

    WF -->|"POST run"| EP
    EP --> TOOLS2["Governed Tool Layer<br/>(unchanged interface)"]
    TOOLS2 -->|"start_register_load<br/>(gated + audited)"| WFC
    TOOLS2 -->|"decide_application<br/>(waits for terminal state,<br/>returns decision + reasons)"| WFC
    TOOLS2 -->|"check_workflow_status<br/>(read-only follow-up)"| WFC
    WFC -->|"POST /v1/workflows/.../execute<br/>jdbc_url · JWT · database"| MWF
    WK -->|"self-registers workflow specs<br/>+ executes runs (activities:<br/>load_registers, decide_application)"| TQ
    MWF -->|"impyla over HTTP (Knox)<br/>idempotent DDL + seed · CDW JWT"| RANGER --> ICE
    MWF -->|"INSERT determination<br/>(rule-based, versioned)"| DEC
    TOOLS2 --> RANGER
    TOOLS2 --> AUD2["audit.py (schema unchanged)"]
    AUD2 -->|"ONCE_ONLY_OPS_URL"| OPS
    NIFI -->|register refresh| ICE

    style MAA stroke-dasharray: 6 4
```

Enforcement stays outside the model in both phases: the scope registry maps
1:1 to Ranger field-level policies, and the JSONL audit schema maps 1:1 to the
Agent Ops event model.
