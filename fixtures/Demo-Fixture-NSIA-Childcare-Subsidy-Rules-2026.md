# NSIA Program Rules — Childcare Subsidy, 2026 Cycle

DEMO FIXTURE — SYNTHETIC DATA. Republic of Norvania (fictional EU member state), National Social Insurance Agency (NSIA). For sales-engineering demonstrations only. Rules below are fictional and simplified for demo purposes.

## 1. Purpose

The Childcare Subsidy (CS) contributes to registered childcare costs for low-income households with dependent children under 12. Decisions are rule-driven and reason-bearing, exactly as in the Housing Support Allowance program.

## 2. Eligibility Tests (applied in order; all must pass)

### 2.1 Household composition
- Applicant must be the household's primary caregiver.
- At least one child under 12 must be enrolled in a registered childcare facility.

### 2.2 Income cap
- Household net income must not exceed EUR 1,320 per month for a household of up to 3 members.
- Verified register values apply; self-declarations that differ from the payroll register are overridden by the register.

### 2.3 Childcare enrollment
- The claimed facility must appear in the national childcare facility register.

### 2.4 Residency
- Applicant must be currently registered as resident in Norvania, with registration traceable for at least 6 months.

## 3. Data Reuse (Once-Only Principle, Single Digital Gateway Regulation Art. 14)

The agency SHALL NOT request from the applicant any data item listed in the reuse scope for this program (`config/reuse_scope.yaml`) when that item can be retrieved from the corresponding register:

| Data item | Source register |
|---|---|
| Household composition | Case file (prior application) |
| Monthly net income | Payroll register |
| Children and ages | Child-benefit register |
| Residency registration | Residency registry |
| Current address | Residency registry |

Pre-filled values are presented to the applicant for confirmation before use. The applicant is never asked to re-enter a reused value.

## 4. Decision and Reasons

- Every decision record states: tests applied, values used, source register for each value, and the outcome.
- Rejections include a plain-language explanation, the specific test failed, and the appeal path (30 calendar days, Velthorst Administrative Tribunal).
- Automated-assist decisions require human officer sign-off before notification.

## 5. Data Quality

- Register values older than 90 days are treated as unverified: the agent must flag them as a discrepancy against any other available source and request confirmation or documentation for the stale item only.
- Conflicts between sources are never silently resolved; the agent surfaces both values and routes the case to an officer when the conflict affects an eligibility test.
