# OOTS Evidence Broker Response — Republic of Almeria

> **SYNTHETIC DEMO FIXTURE** — every name, identifier, employer, and amount on
> this page is invented for the Once-Only Principle Demo. It mirrors the
> deterministic mock-broker response in `tools/once_only/tools_core.py`
> (`_OOTS_BROKER_RESPONSES`); in production this document is the SDG
> evidence-broker response behind the national gateway.

## Evidence response

| Item | Value |
|---|---|
| Evidence ID | OOTS-ALM-EH-2026-004217 |
| Evidence type | employment-history |
| Issuing register | Almeria Social Security Employment Register |
| Issuing member state | Republic of Almeria (ALM) |
| Subject | Marta Keller (case NSIA-CS-2026-0512) |
| As-of date | 2024-01-15 |
| Requesting state | Republic of Norvania (NSIA) |
| Purpose tag | childcare-subsidy-application |
| Consent reference | NSIA-CONS-2026-0512-OOTS |

## Evidence content (minimal fields only)

- **employer_name**: Almeria Costa Logistics S.L.
- **employment_period**: 2020-03-02 to 2023-11-30
- **gross_annual_eur**: 2020 — EUR 21,400 · 2021 — EUR 22,800 · 2022 — EUR 24,100 · 2023 (to departure) — EUR 18,750

## What this response does NOT contain

No bank details, no health data, no tax-debt or criminal-record data, no
performance or disciplinary records, and no access to the underlying register.
The evidence broker returns exactly the fields catalogued in the Norvania
reuse registry (`reuse_scope.yaml`, `oots.evidence_types`) — nothing else can
be requested, and any out-of-catalogue request is refused and audited.

## Why this evidence exists in the demo

Marta Keller moved from Almeria to Norvania in early 2024. The NSIA payroll
register only covers her Norvania employment; her pre-2024 employment history
exists solely in Almeria's register. Under the once-only principle (SDGR
Art. 14, cross-border), the agent requests this single catalogued evidence
type through the OOTS evidence broker instead of asking the citizen to chase
foreign employment records from a former employer or administration.
