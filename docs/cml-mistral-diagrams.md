# Cloudera CML + Mistral Applied AI — Pattern Diagrams

Audience-facing diagrams for the integration patterns this project uses.
The prose reference lives in `cml-mistral-patterns.md`; these diagrams are
for slides, README links, and whiteboarding with customers. Updated
2026-12-04 to match the as-built activity-pattern architecture and the
chat agent's wait-for-result decision tool.

---

## 1. The platform split — who does what

One glance at the division of labor. Cloudera owns the data plane and
compute hosting; Mistral owns models, agents, orchestration, and the
knowledge library. The seam is a thin, authenticated API.

```mermaid
flowchart LR
    subgraph CLD["Cloudera Applied AI (CML)"]
        direction TB
        LAKE["Iceberg Lakehouse<br/>(CDW / HiveServer2)<br/>registers + decisions log"]
        AMP["AMP: setup sessions +<br/>demo console app +<br/>governed agent tools"]
        WK["Workflow worker<br/>(CML process, worker SDK)<br/>workflow body + activities"]
    end

    subgraph MIST["Mistral Applied AI (external)"]
        direction TB
        LLM["Frontier LLMs<br/>(agent narration)"]
        WF["Workflows engine<br/>(Temporal orchestration,<br/>deterministic sandbox)"]
        K8S["Platform worker fleet<br/>(k8s, rebuilt from<br/>registration)"]
        LIB["Context libraries<br/>(docs, fixtures, decks)"]
        MA["Agents + MCP tools"]
    end

    AMP -- "REST: execute / poll<br/>input nested under 'input'" --> WF
    WK -- "self-register + poll task queue" --> WF
    K8S -- "same task queue" --> WF
    WF -- "dispatch activities" --> WK
    WF -- "dispatch activities" --> K8S
    WK -- "impyla + JWT (auth_mechanism=JWT)" --> LAKE
    MA -- "governed tools (scoped, audited)" --> AMP
    LLM --- MA
    LIB -- "fixture upload / document store" --> AMP
```

Talking point: *the data never leaves the Cloudera perimeter — Mistral
orchestrates, Cloudera's lakehouse answers.* The task queue is shared:
CML workers and the platform's k8s workers both serve it, so workflows
keep running even when no CML process is up.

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
    participant WK as worker process (CML)
    participant MP as Mistral platform
    participant K8S as platform k8s worker

    AMP->>CON: start app (deps installed in Step 1)
    CON->>REG: status check -> "registered, no worker"
    REG->>WK: spawn python -m worker.entrypoints.worker
    WK->>MP: connect Temporal queue + register workflow specs
    MP-->>WK: deployment live (is_active, active_worker_count 1)
    MP->>K8S: rebuild worker from registration (async, ~10 min cadence)
    Note over MP,K8S: task queue is shared - executions work<br/>from either worker; k8s rebuilds LAG a fresh<br/>registration, so first runs may retry onto the<br/>fresh CML worker (see diagram 3)
```

Ops notes worth saying out loud to an audience:

- Registration is **self-service from inside the customer's VPC** — the only
  secret is the Mistral API key already in the project environment.
- The platform also runs its own k8s worker for the same deployment
  (`worker_count > 1`); the task queue is shared, but its code rebuild
  lags a fresh registration by minutes.

---

## 3. Runtime: the activity pattern (blocking data-plane work)

The proven execution shape. Workflow bodies run on Temporal's
deterministic sandboxed event loop where **threads are forbidden** — so all
blocking HiveServer2 work lives in `@workflows.activity` functions that run
on real worker threads, with hard timeouts and retries.

```mermaid
sequenceDiagram
    autonumber
    participant U as SE / citizen chat
    participant CON as Console app or agent tool
    participant MP as Mistral Workflows API
    participant Q as Temporal task queue
    participant WK as worker (CML or k8s)
    participant HS2 as HiveServer2 / Iceberg

    U->>CON: button or chat ("decide my application")
    CON->>MP: POST execute {input: {jdbc_url, jwt, case_id, ...}}
    MP->>Q: enqueue workflow run (3600s run timeout)
    WK-->>Q: poll (worker SDK)
    Q-->>WK: dispatch run
    Note over WK: workflow body (deterministic,<br/>no threads, no I/O)
    WK->>WK: @activity decide_application_activity<br/>(start_to_close 300s, retries)
    WK->>HS2: SELECT registers (JWT auth, 60s socket timeout)
    HS2-->>WK: register rows
    WK->>WK: evaluate_rules() - pure, versioned, no LLM
    WK->>HS2: INSERT INTO nsia_register_decisions (append-only)
    WK-->>MP: result {decision, reasons, rule_version}
    CON->>MP: GET executions/{id} (wait_for_execution, <=180s)
    MP-->>CON: COMPLETED + result
    CON-->>U: CONDITIONAL + per-rule explanation
    Note over CON,MP: if the wait budget expires, the tool returns a<br/>pending payload naming check_workflow_status -<br/>a read-only follow-up tool that fetches the<br/>result on a later turn
```

Design points:

- **The tool result is the only channel from workflow to model.** A tool
  that launches a workflow and returns "just launched" leaves the agent
  blind to the completion — it can only repeat "still processing".
  Chat-facing tools must block on the terminal state and return the full
  outcome; keep fire-and-forget for maintenance tools nobody narrates.
- **Credentials travel in the workflow input** — prefer short-lived CDW
  JWTs (~1-2h from Knox); the activity is the only place that touches
  HiveServer2, and an `HttpError 401` at OpenSession means an expired
  token, not a config error.
- **Timeouts everywhere:** `start_to_close_timeout` on the activity, 60s
  socket timeout on impyla, 3600s workflow run timeout. A missing timeout
  leaves executions RUNNING forever with no error anywhere.
- **Retries are deliberate:** the decision INSERT is append-only and only
  runs on a successful attempt, so retries cannot duplicate rows; retries
  exist to survive a stale platform worker picking up the task right
  after a fresh registration.
- The register loader uses the same shape (`load_registers` activity,
  idempotent DDL + seeds).

---

## 4. Demo runtime: the citizen conversation

The once-only demo's front door. The Mistral agent uses governed,
zero-parameter tools; every attempt is audited; deterministic decisions
are delegated to the workflow — the agent narrates, never rules.

```mermaid
flowchart TB
    C["Citizen: 'Pre-fill my childcare subsidy application'"]
    subgraph MIST["Mistral agent (external LLM)"]
        A["Agent + system prompt<br/>(purpose confirmation, scope,<br/>presents draft determinations,<br/>never final rulings)"]
    end
    subgraph TOOLS["Governed tools (CML endpoint)"]
        T1["prefill_from_registers<br/>(reads Iceberg via HS2)"]
        T2["launch_register_loader<br/>(admin-only, flag-gated)"]
        T4["decide_application<br/>(runs eligibility workflow,<br/>waits, returns decision)"]
        T5["check_workflow_status<br/>(read-only follow-up)"]
        T3["audit log (append-only)"]
    end
    REGS[("nsia_registers<br/>Iceberg tables")]
    DEC[("nsia_register_decisions<br/>append-only decision log")]

    C --> A
    A --> T1
    A -. "long jobs" .-> T2
    A --> T4
    A -. "late completion" .-> T5
    T1 --> REGS
    T2 -- "workflow (diagram 3)" --> REGS
    T4 -- "once-only-eligibility workflow" --> DEC
    T4 -- "result + reasons" --> A
    T5 -- "fetched result" --> A
    A --> T3
    A --> ANS["Explainable answer:<br/>determination + per-rule reasons,<br/>what was reused, what was not, and why"]
```

Talking point: *the agent can only do what the tools allow, the tools can
only see what the lakehouse grants, the decision itself is deterministic
and versioned — and everything is logged. That is the EU public-sector
governance story in one picture.*

---

## Slide-ready one-liner

> CML is the runtime and the data plane; Mistral is the brain and the
> orchestrator. Deterministic decisions run as versioned workflow
> activities against the lakehouse; the agent narrates but never rules.
> The worker-in-CML pattern means customers deploy with one API key and
> keep every byte of governed data inside their lakehouse.
