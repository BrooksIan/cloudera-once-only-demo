# Phase 2: Iceberg / Ranger Backend Design

This is the design-first contract for moving the once-only demo from
Mistral-Library fixtures (Phase 1) to Cloudera-native registers (Phase 2)
without changing the tool layer, the agent loop, the scope registry
semantics, or the demo beats.

Target endpoint (SE demo environment): HiveServer2 on the `dw-go01-demo-aws`
Data Warehouse service, Impala/Iceberg tables, Ranger column policies.

## Backend contract (already implemented)

`tools/once_only/tools_core.SqlBackend` implements the same interface as
`LibraryBackend`:

```
fetch_fields(source_docs: list[str], fields: list[str], case_id: str) -> dict
# returns {field: {"value": str, "as_of": "YYYY-MM-DD"}}
```

- `source_docs` are the registry's register keys (Phase 1 document names);
  `config/reuse_scope.yaml -> sql.table_map` maps each to an Iceberg table.
- `case_id` is bound server-side by `get_register_fields`; the backend refuses
  to query without it (the agent can never pass an arbitrary case id).
- Activation: `ONCE_ONLY_BACKEND=sql` + `ONCE_ONLY_HS2_JDBC_URL` (+ auth env
  vars). Everything else — tools, refusal logic, audit, console — is unchanged.

## Iceberg register tables

The registers live in their own database, `nsia_registers` (created by
`tools/provision_iceberg.py`, overridable with `ONCE_ONLY_HS2_DATABASE`).
One wide table per register, one row per case, snake_case columns matching
the scope registry field names, plus `as_of_date` (register snapshot date).

```sql
CREATE DATABASE IF NOT EXISTS nsia_registers;

CREATE TABLE nsia_registers.nsia_register_residency (
  case_id           STRING,
  address_current   STRING,
  registered_since  STRING,   -- ISO date held as string, matches fixture
  residency_status  STRING,
  -- deliberately present so Ranger can deny it in a demo:
  health_sanction_flag STRING,
  as_of_date        DATE
)
STORED BY ICEBERG;

CREATE TABLE nsia_registers.nsia_register_payroll (
  case_id             STRING,
  income_net_monthly  STRING,
  income_source       STRING,
  income_stable_months STRING,
  banking_withdrawal_flag STRING,  -- denied domain column (demo)
  as_of_date          DATE
)
STORED BY ICEBERG;

CREATE TABLE nsia_registers.nsia_register_child_benefit (
  case_id               STRING,
  children              STRING,
  child_benefit_status  STRING,
  childcare_enrollments STRING,   -- 'None recorded' triggers the single ask
  as_of_date            DATE
)
STORED BY ICEBERG;

CREATE TABLE nsia_registers.nsia_case_file (
  case_id                STRING,
  household_composition  STRING,
  as_of_date             DATE
)
STORED BY ICEBERG;

-- Phase 3: append-only decision log written by the once-only-eligibility
-- workflow. Note Hive syntax: STORED BY ICEBERG (the Impala spelling
-- STORED AS ICEBERG is rejected by the HiveServer2 endpoint).
CREATE TABLE nsia_registers.nsia_register_decisions (
  case_id                STRING,
  decision               STRING,
  rule_version           STRING,
  declared_income_eur    STRING,
  register_income_eur    STRING,
  reasons                STRING,   -- JSON: {passed, conditions, failures}
  requested_by           STRING,
  decided_at             STRING
)
STORED BY ICEBERG;
```

Seed rows mirror the NSIA fixtures exactly (Marta Keller,
`NSIA-CS-2026-0512` / case file `NSIA-HS-2026-0417`), including the
deliberately stale residency row (`as_of_date = 2025-11-30`, address
`Kalkstraat 14, Velthorst`) so the discrepancy beat stays deterministic.
Two provisioning paths, both idempotent and equivalent:

1. **Mistral workflow (default, launchable from the console)** —
   `mistral-workflow/` carries two workflows on the same worker:
   `once_only_register_loader.py` (idempotent DDL + seed, deployed as the
   `once-only-register-loader` workflow) and
   `eligibility_decision.py` (the deterministic decision, which appends to
   `nsia_register_decisions`). The console Environment tab has launch
   buttons (`tools/workflows_api.py` triggers
   `POST /v1/workflows/{name}/execute` and waits for the terminal state).
   The CDW JWT travels in the workflow input - use a
   short-lived token.
2. **Direct script** — `tools/provision_iceberg.py`, run in a CML session
   with the SQL backend env vars; bootstraps impyla itself.

## Ranger policy mapping (scope registry -> platform)

The registry and Ranger encode the same scope; the demo shows both holding:

| Registry entry (config/reuse_scope.yaml) | Ranger policy |
| --- | --- |
| `allowed_fields` per program | SELECT allowed on exactly those columns of the mapped tables for user `nsia-agent` |
| `denied_domains: [health, banking, tax-debt, criminal-record]` | No policy grants those columns to `nsia-agent`; requests fail at the platform even if the tool layer were bypassed |
| `version: 2026.1` | Ranger policy version comment; audit events record the registry version alongside |

The demo narrative: the typed refusal comes from the tool layer *before* any
query; a direct SQL probe with the agent's credentials fails in Ranger.
Same scope, two independent enforcement points.

## Authentication

The CDW HS2 endpoint accepts (in order of demo convenience):

1. **JWT (CDW token) — default** — `ONCE_ONLY_HS2_AUTH=jwt` (the default when
   unset) with the token in `ONCE_ONLY_HS2_JWT`, or in
   `ONCE_ONLY_HS2_PASSWORD` as a fallback. Sent as SASL NOSASL with a Bearer
   JWT via impyla's native `jwt` parameter (combining `jwt` with
   `auth_mechanism="NOSASL"` raises `NotSupportedError` — always use
   `auth_mechanism="JWT"`). Get the token from the CDW token endpoint of
   your environment. Knox-issued tokens expire in ~1-2h: an impyla
   `HttpError 401` at OpenSession means an expired token — decode the JWT's
   `exp` claim and mint a fresh one; a run that died at OpenSession made no
   writes, so the idempotent re-run is clean.
2. **PLAIN (LDAP user/password)** — `ONCE_ONLY_HS2_AUTH=PLAIN` with
   `ONCE_ONLY_HS2_USER` / `ONCE_ONLY_HS2_PASSWORD`; needs `pip install sasl`
   (prebuilt wheels may be missing on some platforms).
3. **NOSASL** — for environments where the gateway handles identity
   (`ONCE_ONLY_HS2_AUTH=NOSASL`); works without the `sasl` Python package.

Dependencies: `uv sync --extra sql` (adds `impyla`). Everything else is
already in the base dependency set.

## What stays where

| Concern | Phase 1 | Phase 2 |
| --- | --- | --- |
| Register storage | Mistral library documents | Iceberg tables (HiveServer2/Impala) |
| Scope decision | `config/reuse_scope.yaml` via `registry.py` | unchanged |
| Refusals | `TypedRefusal` in tool layer | unchanged, plus Ranger as backstop |
| Audit sink | `outputs/audit.jsonl` | unchanged (Agent Ops sink comes with the Agent Studio slice) |
| Demo console | Streamlit, `ONCE_ONLY_BACKEND=library` | same app, `ONCE_ONLY_BACKEND=sql` |

## Verified so far

- Endpoint TCP/TLS reachability from the SE laptop: OK (port 443).
- JDBC URL parsing, column projection, as-of extraction, case_id binding,
  and missing-field refusals: covered by stubbed tests (15 passing).
- Live HiveServer2 queries against the demo cluster (2026-12-03): OK —
  impyla over HTTP transport with `auth_mechanism="JWT"`, 60s socket
  timeout, against `hs2-default-hive-aws.dw-go01-demo-aws` on port 443.
- `once-only-register-loader` workflow: live run created and seeded the
  `nsia_registers` Iceberg tables idempotently.
- `once-only-eligibility` workflow: live runs evaluated the versioned rules
  and appended determinations to `nsia_register_decisions`
  (e.g. `NSIA-CS-2026-0512` → CONDITIONAL, `2026.12-v1`), verified both
  from a chat agent tool run and a direct blocking-function dev loop.
- Chat agent integration (2026-12-04): `decide_application` waits for the
  workflow's terminal state and returns the full outcome;
  `check_workflow_status` fetches late-finishing results.
