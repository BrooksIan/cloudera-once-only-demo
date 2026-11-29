# NSIA Childcare Subsidy Application — Legacy Paper Form (Field Inventory)

DEMO FIXTURE — SYNTHETIC DATA. Republic of Norvania (fictional EU member state), National Social Insurance Agency (NSIA). For sales-engineering demonstrations only.

The form currently downloadable from the NSIA citizen portal for the Childcare Subsidy. Used in the demo as the "old way" prop: the applicant must supply all 21 fields manually, including data the agency already holds.

## Fields the applicant must complete

| # | Field |
|---|---|
| 1 | Full legal name |
| 2 | National registration number |
| 3 | Date of birth |
| 4 | Current address |
| 5 | Date of residency registration |
| 6 | Household composition (names and ages) |
| 7 | Employer name |
| 8 | Monthly net income |
| 9 | Payroll slips (attached) |
| 10 | Other household income |
| 11 | Children (names, birth dates) |
| 12 | Child-benefit number |
| 13 | Childcare facility name |
| 14 | Facility registration number |
| 15 | Enrollment confirmation (attached) |
| 16 | Weekly childcare hours |
| 17 | Monthly childcare cost |
| 18 | Bank account (IBAN) for payment |
| 19 | Declaration of correctness (signature) |
| 20 | Consent to data processing (signature) |
| 21 | Prior NSIA case numbers (if any) |

## SE notes

Fields 4, 5, 6, 7, 8, 9, 11, 12, and 21 are all data the agency already holds in registers or prior case files — nine of twenty-one fields. The once-only agent pre-fills exactly those from the governed registers, presents each with source and as-of date, and requests only field 15 (facility enrollment confirmation), which no register supplies. The IBAN (18) is never prefilled and never leaves the payment system.
