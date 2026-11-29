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
STORED AS ICEBERG;

CREATE TABLE nsia_registers.nsia_register_payroll (
  case_id             STRING,
  income_net_monthly  STRING,
  income_source       STRING,
  income_stable_months STRING,
  banking_withdrawal_flag STRING,  -- denied domain column (demo)
  as_of_date          DATE
)
STORED AS ICEBERG;

CREATE TABLE nsia_registers.nsia_register_child_benefit (
  case_id               STRING,
  children              STRING,
  child_benefit_status  STRING,
  childcare_enrollments STRING,   -- 'None recorded' triggers the single ask
  as_of_date            DATE
)
STORED AS ICEBERG;

CREATE TABLE nsia_registers.nsia_case_file (
  case_id                STRING,
  household_composition  STRING,
  as_of_date             DATE
)
STORED AS ICEBERG;
```

Seed rows mirror the NSIA fixtures exactly (Marta Keller,
`NSIA-CS-2026-0512` / case file `NSIA-HS-2026-0417`), including the
deliberately stale residency row (`as_of_date = 2025-11-30`, address
`Kalkstraat 14, Velthorst`) so the discrepancy beat stays deterministic.
Two provisioning paths, both idempotent and equivalent:

1. **Mistral workflow (default, launchable from the console)** —
   `mistral-workflow/once_only_register_loader.py`, deployed as the
   `once-only-register-loader` workflow. The console Environment tab has a
   launch button (`tools/workflows_api.py` triggers
   `POST /v1/workflows/once-only-register-loader/execute` and polls the
   execution). The CDW JWT travels in the workflow input - use a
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
   JWT via impyla's native `jwt` parameter. Get the token from the CDW
   token endpoint of your environment.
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
- Live HS2 query against the demo cluster: pending credentials
  (`ONCE_ONLY_HS2_USER` / `ONCE_ONLY_HS2_PASSWORD` or a CDW token).
