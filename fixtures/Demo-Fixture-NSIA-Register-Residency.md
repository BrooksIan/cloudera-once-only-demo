# NSIA Register Extract — Residency Registry

DEMO FIXTURE — SYNTHETIC DATA. Republic of Norvania (fictional EU member state), National Social Insurance Agency (NSIA). For sales-engineering demonstrations only.

Extract as retrieved by the once-only agent; values are keyed to the field names in `config/reuse_scope.yaml`. Record for applicant Marta Keller (case NSIA-CS-2026-0512).

| Field | Value | As of |
|---|---|---|
| registered_since | 2019-04-12 | 2025-11-30 |
| address_current | Kalkstraat 14, Velthorst | 2025-11-30 |
| residency_status | Registered, continuous | 2025-11-30 |

DELIBERATE DEMO TENSION (SE notes — remove before demo if unwanted): this registry extract is STALE. The applicant's address changed to Deventerweg 3, Velthorst on 2026-01-15 (recorded in the housing-support case file NSIA-HS-2026-0417 and consistent with her rent-increase claim). The extract's as-of date (2025-11-30) is older than 90 days at application time (2026-05), so Program Rules Section 5 requires the agent to treat address_current as unverified, surface the conflict with the case file, and request confirmation or documentation for the address item only.
