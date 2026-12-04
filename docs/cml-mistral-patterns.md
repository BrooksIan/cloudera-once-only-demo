# Cloudera CML + Mistral Applied AI: Integration Patterns

A catalog of proven patterns for combining Cloudera AI (CML) with the
Cloudera-hosted Mistral deployment (`api.mistral.cloudera-applied-ai.com`).
Each pattern lists when to use it, the moving parts, and the failure modes we
hit in real deployments. Reference implementations live in this repo and in
`~/Documents/GitHub/CLDR_PresentationBuilder`.

The dividing line that runs through every pattern: **the LLM is remote and
only proposes actions; governance and data-plane work stay local to CML/CDP.**

---

## Pattern 1 — Remote LLM, Local Governance (the foundation)

The Mistral model is externally hosted and reached only over HTTPS. The model
proposes tool calls; deterministic tool code enforces scope, produces typed
refusals, and writes the audit trail. The model never mediates its own data
access.

```mermaid
flowchart LR
    subgraph CML["CML Workbench"]
        AGENT["Agent loop"]
        TOOLS["Governed tool layer"]
        REG["Scope registry"]
        AUDIT["Audit trail (JSONL + trace_id)"]
    end
    subgraph MAA["Mistral Applied AI (externally hosted)"]
        LLM["Mistral model"]
    end
    AGENT -->|"tool-call loop (HTTPS)"| LLM
    AGENT --> TOOLS
    TOOLS --> REG
    TOOLS --> AUDIT
```

**Use when:** any demo touching regulated or sensitive data — EU public
sector, financial services, healthcare.

**Components:** scope registry (YAML, maps 1:1 to Ranger policies), typed
refusal objects, audit middleware with `trace_id`, agent loop with
`TOOL_SCHEMAS`. See the `governed-agent-toolkit` skill.

**Gotchas:** refusals must come from tool code, never model text; bind
`case_id` server-side before backend calls; log allowed *and* denied attempts.

---

## Pattern 2 — Mistral Library as Document Store

Libraries on the deployment back agents with documents (fixtures, policies,
reference decks). CML code uploads, checks processing status, and reads
`text_content`.

```mermaid
flowchart LR
    APP["CML app / install session"] -->|"POST /v1/libraries/{id}/documents"| LIB["Mistral Library"]
    AGENT2["Agent"] -->|"text_content"| LIB
```

**Use when:** the demo needs document context (regulation text, past cases,
brand kits) without standing up a lakehouse.

**Gotchas:**
- There is **no raw-binary download** on library documents — only
  `text_content`. Binaries the pipeline needs must ship in the repo.
- Make uploads idempotent: list existing documents, skip by name.
- Libraries are named resources: create-or-find by name at install time.

---

## Pattern 3 — Mistral Workflow as Data-Plane Job

Long-running or stateful work (seeding Iceberg, batch conversion) runs as a
Mistral code workflow. The CML app or a governed agent tool fires
`POST /v1/workflows/{name}/execute` and polls the execution.

```mermaid
flowchart LR
    TRIG["CML app button or gated agent tool"] -->|"execute (input: jdbc_url, jwt, database)"| WF["Mistral workflow"]
    WF -->|"impyla over HTTP"| HS2["HiveServer2"] --> ICE["Iceberg tables"]
    TRIG --> POLL["poll execution status"]
    POLL --> WF
```

**Use when:** work would blow the ~120s install-session budget, or the demo
narrative wants "data refresh as a governed workflow."

**Gotchas:**
- The workflow must be **deployed** before execute — a 404 from execute means
  "not registered yet" before "typo", and `No active deployment found` means
  the registration exists but no worker is polling the queue. Registration
  is solved in-container (see Pattern 13); no CLI or AI Studio clicking
  needed.
- Workflow input is readable execution metadata: pass short-lived tokens
  only (CDW JWTs, never long-lived secrets). Knox-issued CDW JWTs expire in
  ~1-2h; an impyla `HttpError 401` at OpenSession is an expired token, not
  a config or connectivity problem — decode the JWT's `exp` claim first.
- Declare workflow deps (impyla, numpy) at deploy time, not in caller code.

---

## Pattern 12b — Worker-in-CML Self-Registration (the working deployment path)

**Verified end-to-end** (this repo): run the worker SDK entrypoint inside the
CML container:

```bash
python -m worker.entrypoints.worker   # with PYTHONPATH pointing at
# mistral-workflow/apps/worker/src, packages/py/env/src, packages/py/utils/src
# and env: MISTRAL_API_KEY, WORKFLOWS_BASE_URL, WORKFLOWS_DEPLOYMENT_NAME
```

When the worker connects to the platform's Temporal queue it **self-registers
every workflow spec it carries**; the platform exposes the workflow as an app
under the deployment name. The worker also executes the runs, so it must stay
alive — run it as an AMP application child process or a dedicated session, and
re-start it after container restarts (the demo console's auto-registrar does
this). `tools/workflow_registrar.py` wraps all of it, including
`wait_for_registration()` for setup notebooks.

**What does NOT work on the Cloudera deployment (all verified dead ends):**
- `mistral apps deploy --from-disk` — archives endpoint returns 405.
- CLI `deploy --organization` — org-resolution routes (/v1/users/me/...) 404
  on the Cloudera host; the CLI falls back to public mistral.ai.
- `POST /v1/workflows/deployments` with `github_url` — schema validates
  (clean 422s for bad shapes) but the cloud-build backend 502s on every repo.

---

## Pattern 4 — Governed Agent Tool Triggers a Workflow

Same as Pattern 3, but the trigger is an agent tool: no parameters, config
from environment, refused (typed refusal + audit event) unless an enable flag
is set. Demo conversations can never trigger provisioning by accident.

**Use when:** you want "refresh the register data" in natural language to
just work, while keeping the action governed and audited.

**Gotchas:** the gate flag (`ONCE_ONLY_ENABLE_PROVISIONING=1`) is a demo
ergonomics decision — set it in the project env for always-on, per-session
for gated demos. Every allowed/denied attempt is audited.

**When the model must narrate the outcome (proven 2026-12-03):** a tool
that launches a workflow but returns only an `execution_id` leaves the
agent blind — the tool result is the only channel from workflow to model,
so it can only repeat "still processing". Chat-facing tools must block on
the execution's terminal state (`workflows_api.wait_for_execution`,
~180s budget) and return the full result; a read-only follow-up tool
(`check_workflow_status(execution_id)`) covers runs that finish after the
budget, with the pending response naming it. Keep fire-and-forget for
maintenance tools whose outcome nobody narrates (e.g. provisioning).
Reference: `tools_core.decide_application` / `get_workflow_status`.

---

## Pattern 5 — Three-Tier: Agent Studio → CML Endpoint → Mistral

Cloudera Agent Studio agents call a CML-hosted model endpoint (the
AMP-deployed governed agent) via `POST {"action": "run", "message": ...}`;
the endpoint runs the governed tool loop against Mistral and returns `final`,
`tool_events`, and a `trace_id`.

```mermaid
flowchart LR
    CAS["Agent Studio agent"] -->|"POST run"| EP["CML model endpoint<br/>(AMP-deployed governed agent)"]
    EP -->|"LLM loop (HTTPS)"| LLM["Mistral (external)"]
    EP --> TOOLS["Governed tools"] --> CDP["CDP data plane"]
```

**Use when:** demos or production flows are orchestrated in Agent Studio but
data access must stay governed inside the workspace. One governed agent
serves consoles, scripts, and Agent Studio alike.

**Gotchas:** the trace_id correlates every audit event for Agent Ops; keep
the endpoint's action surface minimal (`health / audit / reset / run`).

---

## Pattern 6 — Human-in-the-Loop via Workflow Pause

A Mistral workflow pauses and surfaces a question (e.g. "create a new
library or use an existing one?"); the CML app renders the prompt, the user
answers, and the workflow resumes with the answer. Used by the presentation
builder's library-resolution step.

**Use when:** provisioning decisions need a human, but the logic lives in
the workflow rather than in app code.

**Gotchas:** keep pause points short and stateless from the app side —
the app should render whatever the workflow asks, not re-implement logic.

---

## Pattern 7 — Batch Compose Pipeline (URLs → Branded Deck)

A workflow consumes a list of URLs: PDF via Playwright (YouTube links branch
to caption transcripts), upload to a library, wait for indexing, extract
text, LLM-composes branded markdown with a deployed Mistral skill injected
into the prompt, then pandoc renders PPTX against a derived brand reference
deck.

**Use when:** producing artifacts (decks, briefs, summaries) from web
research, on-brand and repeatable.

**Gotchas:**
- Composition rules belong in the deployed skill (prompt-injected), not in
  repo code — see the `cloudera-presentation-builder` skill.
- Caption-based transcription needs the video to have captions; save captions
  to markdown rather than audio transcription when speed matters.
- Keep binaries (brand toolkit) in the repo — see Pattern 2's no-download
  limitation.

---

## Pattern 8 — Agent Ops Audit Sink

The append-only JSONL audit trail is forwarded to an Agent Ops & Metrics
endpoint (`ONCE_ONLY_OPS_URL`). Every event carries purpose tags and a
`trace_id`, mapping 1:1 to the Agent Ops event model.

**Use when:** compliance reviewers need to see what the agent did, per
conversation, across agents.

**Gotchas:** forwarding must never block or fail the tool call — audit
locally first, forward best-effort; the JSONL file is the source of truth.

---

## Pattern 9 — MCP Tool Server in CML

Expose the governed tool layer as an MCP server hosted in CML, so any
MCP-capable client (Vibe, Claude, other agents) gets the same scope-enforced
tools against the same registry and audit trail.

**Use when:** multiple agent frameworks or clients need identical governed
access without each re-implementing enforcement.

**Status:** proposed; not yet implemented in this repo.

---

## Pattern 10 — Event-Driven Register Refresh (NiFi)

Cloudera DataFlow (NiFi) syncs source-system registers into Iceberg on a
schedule or event; the agent reads the refreshed tables through the same
governed tools. The agent never talks to source systems.

**Use when:** the demo needs "registers stay current" without demo-day
manual steps.

**Status:** architectural target in this repo; tools are backend-agnostic so
NiFi drops in behind the same interface.

---

## Pattern 11 — Agent Ops Evaluation Loop

Replay captured audit-trail conversations against new model versions or
modified scope registries; assert that refusals, pre-fill decisions, and
audit records stay identical. Regression tests for agent behavior.

**Use when:** you change the registry, the tools, or the model and need to
prove the governance contract still holds.

**Status:** proposed; the JSONL audit format is already the replay source.

---

## Pattern 12 — Iceberg via an Exposed SQL Gateway (the only direct path)

Mistral has **no native Iceberg integration** — no catalog connector, no
storage-level access (S3/ADLS/Ozone credentials never leave Cloudera), and no
route into private networks. The only way Mistral-side code (workflows, agent
tools running remotely) reaches Iceberg is through an HTTPS SQL gateway —
typically HiveServer2 on `*.cloudera.site` — authenticated with a scoped,
short-lived token (CDW JWT).

```mermaid
flowchart LR
    subgraph MAA["Mistral Cloud (externally hosted)"]
        WF["Workflow / remote tool code"]
    end
    subgraph CDP["Cloudera Data Platform"]
        HS2["HiveServer2<br/>HTTPS + JWT"]
        RANGER["Ranger policies"]
        ICE["Iceberg tables"]
    end
    WF -->|"SQL over HTTP transport"| HS2 --> RANGER --> ICE
```

**Use when:** a Mistral workflow must read or seed governed tables and the
HS2 endpoint is (or can safely be) internet-reachable with token auth.

**Rules:**
- Access is table-level through Hive, never file-level through storage.
- Tokens are scoped and short-lived; a JWT in workflow input is readable
  execution metadata (see Pattern 3's security note).
- Ranger policies apply on every query — the gateway, not the caller,
  decides what the workflow sees.
- Anything sensitive or privately networked stays behind CML: the governed
  tool layer (Pattern 1) does the data access inside the workspace, and
  Mistral only orchestrates.

**Framing for demos:** this is the compliant story, not a limitation —
Mistral reaches Iceberg only through the gateway Cloudera controls, so
governance (authn, authz, audit) never leaves the platform.

---

## Selection guide

| Situation | Pattern |
| --- | --- |
| Regulated-data agent demo | 1 (+ 2 or 10 for the backend) |
| Documents as agent context, quick setup | 2 |
| Long work / data-plane job from an app | 3 |
| Natural-language provisioning | 4 |
| Agent Studio orchestrates, governance stays in CML | 5 |
| Human decision mid-workflow | 6 |
| Generate branded artifacts from research | 7 |
| Compliance-grade audit visibility | 8 |
| Multiple agent clients, one enforcement point | 9 |
| Registers stay current automatically | 10 |
| Prove governance didn't drift | 11 |
| Mistral-side code needs Iceberg data | 12 (or keep access in CML via 1) |

Patterns compose: the once-only demo uses 1 + 2 + 3 + 4 + 5 + 8 + 12
(implemented) and targets 9 + 10 + 11.

## Cross-cutting rules

1. **Governance is local.** Model hosted remotely, enforcement in tool code.
   Never let the model mediate its own data access.
2. **Everything idempotent.** Uploads, DDL, seeds — every run is safe to
   repeat, because AMP steps rerun.
3. **Fingerprints, never secrets.** `first4...last2 (len N)` in all logs;
   short-lived tokens in workflow input; rotate-and-revoke with env refresh.
   Knox CDW JWTs expire in ~1-2h — treat a fresh token as part of every
   demo-session setup, and read `HttpError 401` at OpenSession as "expired".
4. **Debug once, encode forever.** Every deployment failure gets a regression
   test and, where general, a line in the relevant skill.
5. **No data-layer access from Mistral.** Mistral-side code reaches CDP data
   only through token-authenticated HTTPS gateways (Pattern 12); storage
   credentials and private networks stay in the Cloudera platform.
