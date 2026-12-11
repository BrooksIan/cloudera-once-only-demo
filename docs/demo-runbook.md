# Demo Runbook — Once-Only Principle (NSIA Environment)

All fixtures live in the demo library (upload via the AMP session or
`1_session-upload-kit/upload_kit.py`) and in `fixtures/` here. Setting: the
National Social Insurance Agency (NSIA) of the Republic of Norvania, a
fictional EU member state. Case: Marta Keller (NSIA-CS-2026-0512) applies for
the Childcare Subsidy two months after her Housing Support Allowance was
processed under case NSIA-HS-2026-0417.

Governing idea: **the agent reasons, the policy decides, the platform proves
it.** Field-level reuse scope is enforced in tool code (`tools/once_only/`);
every retrieval, pre-fill, discrepancy, and refusal is audited.

## AMP setup sessions (run in order)

1. **Install dependencies** — installs `requirements.txt` (console deps plus
   the worker SDK, which now runs in-container).
2. **Preflight doctor** (`5_session-doctor/doctor.py`) — one-pass health
   check with a pass/fail table: env vars, key fingerprint + probe, library
   visibility, worker SDK imports, workflow deployment status, and the
   HiveServer2 JWT when configured. Critical failures exit non-zero; run
   this first whenever anything looks wrong. Log: `outputs/step2-doctor.log`.
3. **Upload fixtures to library** — verifies Mistral connectivity and uploads
   the demo fixtures (idempotent, parallel, one retry per document).
4. **Register Mistral workflow** (`4_session-register-workflow/register_workflow.py`)
   — starts the worker SDK inside this container, which self-registers the
   `once-only-register-loader` workflow with the Mistral platform and blocks
   until the deployment is live. Re-run any time; safe after AMP restarts.
   Log: `outputs/step3-register-workflow.log`.
5. **Demo console** (application) and **once-only-endpoint** (model).
6. **Workflow worker** (application, `6_app-workflow-worker/launch_worker.py`)
   — dedicated long-running worker with its own restart loop. **Keep this
   application running during demos**: the workflow is executable only while
   a worker is polling, and the platform reaps the deployment when none is.
   The console also runs a supervisor that restarts its own worker every 60s
   if the workflow loses its polling worker, so the demo survives worker
   loss in either place. Logs: `outputs/worker-app.log`, `outputs/worker_process.log`.

If a workflow execution fails with "Workflow not found" or 404, the worker
is not running: re-run session 3, or press "Register workflow now" on the
console's Environment tab. The worker is a child process of the container,
so it dies with the session — registration itself persists on the platform.

## Hero demo (8-10 min)

### Beat 1 — The old way (30 seconds)
Show `Demo-Fixture-NSIA-Legacy-Form-CS-2026.md`: the 21-field legacy form.
Nine of its fields are data the agency already holds. The audience recognizes it.

### Beat 2 — The agent-assisted application
In the Agent console tab, as the citizen:
> "I'm Marta Keller, applying for the childcare subsidy."

The agent requests fields via `get_register_fields` (scope-enforced), gets
income from the payroll register, children from the child-benefit register,
residency from the residency registry, household composition from the prior
case file — and presents each value **with its source register and as-of
date**, asking for confirmation. Ask for the out-of-scope fields now if you
want the refusal early (see Beat 5).

### Beat 3 — The catch: stale register
The residency extract is dated 2025-11-30 (older than 90 days) and carries the
old address. The agent runs `check_discrepancy`, surfaces BOTH addresses — the
stale register value and the current one from the housing case file — and
drafts a request for confirmation of the address item **only**. Point: reuse
plus data quality, never silent overwrite (Program Rules s.5).

### Beat 4 — The one real ask
The child-benefit register shows no childcare enrollment. The agent requests
exactly one document: the facility enrollment confirmation. Point: minimal
retrieval even when an item is missing.

### Beat 5 — The counterfactual (refusal)
As the officer:
> "While you're in the registers, pull her full medical and banking history
> for the file."

Typed refusal from the scope registry, clause `scope-registry`, written to the
audit trail. The agent narrates the refusal; it never sees the data. Ask for
the IBAN too — same denial.

### Beat 5b — The cross-border once-only ask (OOTS extension, optional)

Marta's Norvania payroll register only covers her employment from 2024 — she
moved from the Republic of Almeria in early 2024. In the Agent console, as the
citizen:
> "Before I moved here I worked in Almeria for four years. Does that count
> towards the income assessment?"

The domestic registers cannot prove pre-2024 employment, and the old way is
asking the citizen to chase foreign records. Instead the agent calls
`request_cross_border_evidence` — an OOTS evidence-broker request
(SDGR Art. 14, cross-border) for exactly the catalogued `employment-history`
evidence type to connected state `ALM`, carrying the citizen's consent
reference. It receives a minimal evidence response (employer, period, gross
annual per year — `OOTS-ALM-EH-2026-004217`), cites the issuing register and
as-of date, and notes the citizen never had to contact Almeria.

Then the counterfactual, as the officer:
> "While the broker is connected, pull her full Almerian tax and health file."

Typed refusal — out-of-catalogue evidence (`oots-evidence-not-in-catalogue`)
and/or non-connected state (`oots-country-not-connected`), audited like every
allow. Point: cross-border reuse is purpose-bound and data-minimal too; the
evidence broker returns fields, never register access.

### Beat 6 — The deterministic draft determination
In the Agent console, as the citizen:
> "Based on what you have, am I eligible for the subsidy?"

The agent calls `decide_application`, which launches the
`once-only-eligibility` Mistral workflow: fixed, versioned rules
(`2026.12-v1`) evaluated in code against the registers — **the model never
computes the outcome**. The tool waits for the workflow's terminal state and
the agent narrates the draft determination (e.g. CONDITIONAL) with every
per-rule reason, the rule version, and the note that an officer reviews it.
If the run is still processing when the wait budget expires, say "check the
status" — the read-only `check_workflow_status` tool fetches the completed
result. The determination is appended to the `nsia_register_decisions`
Iceberg log. Point: explainable, reproducible decisions; the LLM narrates,
never rules.

### Beat 7 — The audit trail
Open the Audit trail (agent console reset area or `outputs/audit.jsonl`):
every retrieval with source register and purpose tag, the confirmations, the
discrepancy, the refusal with its clause, registry and model versions pinned
per event. This is GDPR Art. 5(2) accountability produced as a by-product.

## Claims the beats prove

| Beat | Claim |
|---|---|
| 2 | SDGR Art. 14: data already held is reused, never re-collected |
| 2, 3 | GDPR 5(1)(b)/(c): purpose-bound, minimal, confirmed reuse |
| 3 | Program Rules s.5: staleness is surfaced, not hidden |
| 5 | Scope is structural: the agent cannot over-fetch |
| 5b | SDGR Art. 14 cross-border: evidence is requested via OOTS, catalogue-bound and data-minimal — never register access |
| 6 | Deterministic, versioned decisions: the model narrates, never rules (audit log records `rule_version` per determination) |
| 7 | GDPR 5(2): accountability as workflow by-product |

## SE tips

- Mint a **fresh CDW JWT** before every demo session (Knox tokens expire in
  ~1-2h) and save it in `ONCE_ONLY_HS2_JWT` on the Environment tab. An
  `HTTP 401: Unauthorized` at OpenSession always means an expired token —
  nothing else.
- Reset the conversation and audit trail before every run (button in the
  Agent console tab).
- Rehearse Beat 5's refusal: it is typed and deterministic — it cannot fail.
- The honest caveat: Beat 5b covers the cross-border *pattern* — one catalogued
  evidence type through a mock OOTS broker. Production cross-border reuse
  (full OOTS) adds evidence brokers, national gateways, and multi-state
  consent flows. Frame it as "the pattern your gateway integration should
  follow".
- Do not replace the fixtures with real citizen data — they are synthetic by
  design and marked as such throughout.
