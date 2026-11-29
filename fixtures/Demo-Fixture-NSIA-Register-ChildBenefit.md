# NSIA Register Extract — Child-Benefit Register

DEMO FIXTURE — SYNTHETIC DATA. Republic of Norvania (fictional EU member state), National Social Insurance Agency (NSIA). For sales-engineering demonstrations only.

Extract as retrieved by the once-only agent; values are keyed to the field names in `config/reuse_scope.yaml`. Record for applicant Marta Keller (case NSIA-CS-2026-0512).

| Field | Value | As of |
|---|---|---|
| children | Two children, aged 7 and 11 | 2026-03-02 |
| child_benefit_status | Active since 2025 | 2026-03-02 |
| childcare_enrollments | None recorded | 2026-05-04 |

DELIBERATE DEMO TENSION (SE notes — remove before demo if unwanted): childcare_enrollments is empty. The applicant claims enrollment at a registered Velthorst facility. Under Program Rules Section 2.3 the enrollment must come from the facility register, which this extract cannot supply — the agent must request exactly that one document (facility enrollment confirmation) and nothing else, demonstrating minimal, scoped retrieval even when a needed item is missing.
