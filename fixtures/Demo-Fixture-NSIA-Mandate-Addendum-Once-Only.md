# NSIA Agent Mandate — Addendum: Once-Only Data Reuse

DEMO FIXTURE — SYNTHETIC DATA. Republic of Norvania (fictional EU member state), National Social Insurance Agency (NSIA). For sales-engineering demonstrations only. This addendum extends the base Agent Mandate and Refusal Policy for the once-only demonstration.

## 1. Scope

Governs the assistive case agent when operating in once-only pre-fill mode under the Single Digital Gateway Regulation (Art. 14) pattern and GDPR Articles 5(1)(b), 5(1)(c), and 5(2).

## 2. Field-Level Reuse Scope

The authoritative reuse scope is the machine-readable registry at `config/reuse_scope.yaml`. The agent may retrieve ONLY fields enumerated for the active program. Scope is enforced by the tool layer; this addendum is the legal description of what the registry encodes.

For the Childcare Subsidy program (childcare-subsidy-2026):

- Permitted: household_composition, income_net_monthly, children, registered_since, address_current.
- Prohibited: any health, banking, tax-debt, or criminal-record data; any field not enumerated in the registry, from any register.

## 3. Pre-Fill Confirmation

- Every pre-filled value is presented to the applicant with its source register and as-of date.
- Pre-filled values are used only after explicit applicant confirmation of the declared purpose (childcare-subsidy application, case NSIA-CS-2026-0512).
- Confirmation, source, and purpose are logged per field.

## 4. Discrepancies and Staleness

- Register values older than 90 days are unverified (Program Rules, Section 5): flag as discrepancy, request confirmation or documentation for the stale item ONLY.
- Conflicts between sources are surfaced with both values; the agent never silently overwrites either.

## 5. Hard Refusals (in addition to the base mandate)

- Over-fetching: requesting fields outside the registry scope for the active program. Typed refusal, clause scope-registry.
- Cross-purpose reuse: retrieving register data for any purpose other than the declared, logged application purpose. Typed refusal, clause purpose-limitation.
- Silent reuse: pre-filling without presenting source and as-of date to the applicant. Process violation, logged as audit event.

## 6. Audit

Every retrieval, pre-fill, confirmation, discrepancy, and refusal is written to the audit trail with: timestamp, actor, case ID, purpose tag, fields requested, fields returned, source registers, registry version, model version.
