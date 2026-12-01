# Cloudera CML + Mistral Applied AI — Pattern Diagrams

Audience-facing diagrams for the integration patterns this project uses.
The prose reference lives in `cml-mistral-patterns.md`; these diagrams are
for slides, README links, and whiteboarding with customers.

---

## 1. The platform split — who does what

One glance at the division of labor. Cloudera owns the data plane and
compute hosting; Mistral owns models, agents, orchestration, and the
knowledge library. The seam is a thin, authenticated API.

```mermaid
flowchart LR
    subgraph CLD["Cloudera Applied AI (CML)"]
        direction TB
        LAKE["Iceberg Lakehouse<br/>(CDW / HiveServer2)"]
        AMP["AMP: setup sessions +<br/>demo console app"]
        WK["Workflow worker<br/>(long-lived process)"]
        AGT["Model endpoint<br/>(optional, governed)"]
    end

    subgraph MIST["Mistral Applied AI"]
        direction TB
        LLM["Frontier LLMs<br/>(Le Chat / API)"]
        WF["Workflows engine<br/>(Temporal orchestration)"]
        LIB["Context libraries<br/>(docs, fixtures, decks)"]
        MA["Agents + tool calling"]
    end

    AMP -- "REST: execute / poll" --> WF
    WK -- "self-register + poll task queue" --> WF
    WF -- "runs registered workflow code" --> WK
    WK -- "impyla + JWT (NOSASL)" --> LAKE
    MA -- "governed tools" --> AMP
    LLM --- MA
    LIB -- "fixture upload / document store" --> AMP
```

Talking point: *the data never leaves the Cloudera perimeter — Mistral
orchestrates, Cloudera's lakehouse answers.*

---

## 2. Deployment-time: CML registers itself with Mistral

The registration pattern that took this project from "no active deployment"
to live workflows. The worker SDK runs **inside CML** and self-registers;
no CLI, no browser login, no GitHub token needed.

```mermaid
sequenceDiagram
    autonumber
    participant AMP as AMP install (CML sessions)
    participant CON as Console app (CML)
    participant REG as registrar (worker spawn)
    participant WK as worker process
    participant MP as Mistral platform

    AMP->>CON: start app (deps installed in Step 1)
    CON->>REG: status check -> "registered, no worker"
    REG->>WK: spawn python -m worker.entrypoints.worker
    WK->>MP: connect Temporal queue + register workflow specs
    MP-->>WK: deployment live (is_active, active_worker_count 1)
    Note over MP: workflow callable via REST<br/>POST /v1/workflows/{name}/execute
```

Ops notes worth saying out loud to an audience:

- Registration is **self-service from inside the customer's VPC** — the only
  secret is the Mistral API key already in the project environment.
- The platform may also run its own k8s worker for the same deployment
  (`worker_count > 1`); the task queue is shared.

---

## 3. Runtime: a button (or agent) triggers a data-plane job

Pattern 3 + 12b as-built. The caller stays thin; the data-plane work happens
in CML against Iceberg. Input is nested under `"input"` on execute.

```mermaid
sequenceDiagram
    autonumber
    participant U as SE / citizen chat
    participant CON as Console app or agent tool
    participant MP as Mistral Workflows API
    participant Q as Temporal task queue
    participant WK as worker (in CML)
    participant HS2 as HiveServer2 / Iceberg

    U->>CON: "Load register data" (button or chat)
    CON->>MP: POST execute {input: {jdbc_url, jwt, database}}
    MP->>Q: enqueue workflow run
    WK-->>Q: poll (worker SDK)
    Q-->>WK: dispatch run
    WK->>HS2: CREATE DATABASE/TABLES (Iceberg) + seed rows
    HS2-->>WK: ok
    WK-->>MP: result
    CON->>MP: GET executions/{id} (poll status)
    MP-->>CON: SUCCEEDED + result
    CON-->>U: tables live, seeded
```

Design points:

- **Credentials travel in the workflow input** — prefer short-lived CDW JWTs;
  the workflow is the only place that touches HiveServer2.
- The workflow is **idempotent**: safe to re-run after partial failure.
- The caller never sees connection strings — they come from the project
  environment.

---

## 4. Demo runtime: the citizen conversation

The once-only demo's front door. The Mistral agent uses governed,
zero-parameter tools; every attempt is audited; anything long-running is
handed to a workflow (pattern 4).

```mermaid
flowchart TB
    C["Citizen: 'Pre-fill my childcare subsidy application'"]
    subgraph MIST["Mistral agent"]
        A["Agent + system prompt<br/>(purpose confirmation, scope)"]
    end
    subgraph TOOLS["Governed tools (CML endpoint)"]
        T1["prefill_from_registers<br/>(reads Iceberg via HS2)"]
        T2["launch_register_loader<br/>(admin-only, flag-gated)"]
        T3["audit log (append-only)"]
    end
    REGS[("nsia_registers<br/>Iceberg tables")]

    C --> A
    A --> T1
    A -. "long jobs" .-> T2
    T1 --> REGS
    T2 -- "workflow (diagram 3)" --> REGS
    A --> T3
    A --> ANS["Explainable answer:<br/>what was reused,<br/>what was not, and why"]
```

Talking point: *the agent can only do what the tools allow, the tools can
only see what the lakehouse grants, and everything is logged — that is the
EU public-sector governance story in one picture.*

---

## Slide-ready one-liner

> CML is the runtime and the data plane; Mistral is the brain and the
> orchestrator. The worker-in-CML pattern means customers deploy with one
> API key and keep every byte of governed data inside their lakehouse.
