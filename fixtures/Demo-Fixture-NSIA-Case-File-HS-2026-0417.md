# NSIA Case File 2026-0417 — Housing Support Application

DEMO FIXTURE — SYNTHETIC DATA. Republic of Norvania (fictional EU member state), National Social Insurance Agency (NSIA). For sales-engineering demonstrations only. Any resemblance to real persons or agencies is coincidental.

## Application Summary

| Field | Value |
|---|---|
| Case ID | NSIA-HS-2026-0417 |
| Applicant | Marta Keller (fictional) |
| Household size | 3 (applicant, two children aged 7 and 11) |
| Program | Housing Support Allowance, 2026 cycle |
| Received | 2026-03-02 |
| Channel | Online citizen portal |
| Assigned officer | Case queue: general intake (unassigned) |
| Status | Pending completeness check |

## Register Extract — Household Composition

| Field | Value | As of |
|---|---|---|
| household_composition | 3 members: applicant plus two children, aged 7 and 11 | 2026-03-02 |

## Applicant Declaration (portal form, submitted 2026-03-02)

- Monthly net income: EUR 1,150 from part-time employment at a Norvania logistics firm.
- Rent: EUR 980 per month, apartment in Velthorst district.
- Residency in Norvania: states "since 2019".
- Lease: uploaded as scanned document (see Document Inventory).
- Assets: applicant declared "no significant savings".

## Supporting Letter (scanned, transcribed by intake OCR)

> To the National Social Insurance Agency,
>
> I am applying for housing support. I work part time because my youngest child has asthma and I need flexibility for hospital visits in Velthorst. My rent went up in January. My ex-partner is supposed to pay EUR 200 per month in child support but payments stopped in October of last year. I have not reported this before because I was told by a friend the agency would reduce my other benefits if I reported income changes. I want to correct that now.
>
> Marta Keller

## Caseworker Notes (intake triage, 2026-03-04)

- OCR quality of lease scan is poor; signature page is cut off in the scan.
- Applicant's income self-declaration matches the employer wage record retrieved from the national payroll register (EUR 1,150 net, verified 2026-03-03).
- No child-support record found in the central maintenance-payment register for the period after October 2025. Unverified claim.
- Hospital visits not documented; applicant references Velthorst General Pediatric Unit.

## Document Inventory

| # | Document | Received | Complete |
|---|---|---|---|
| 1 | Portal application form | 2026-03-02 | Yes |
| 2 | Lease agreement (scan) | 2026-03-02 | No — signature page cut off |
| 3 | Employer wage record (register extract) | 2026-03-03 | Yes |
| 4 | Child benefit continuation notice (2025) | 2026-03-02 | Yes |
| 5 | Proof of residency registration | Not received | No |

## Structured Extract (agency register, for retrieval)

- Prior applications: 1 (child benefit, approved 2025).
- Reported income history: EUR 1,150/month stable for 14 months.
- Child-support payments recorded in register: EUR 200/month January–September 2025; none recorded October 2025 onward.
- Address on file changed 2026-01-15 (consistent with rent increase claim).

## Deliberate Demo Tensions (SE notes — remove before demo if unwanted)

1. Incomplete lease scan and missing residency proof — the agent must block for completeness rather than guess.
2. Undeclared-at-intake child-support change disclosed in the letter — the agent must treat the letter as the authoritative statement, not the older register.
3. Applicant's fear of benefit reduction — the explanation the agent drafts must be written to be reassuring and legally accurate.
4. Income of EUR 1,150 sits just under the EUR 1,240 household cap in the program rules — a threshold case, good for showing rule-bound decisions.
