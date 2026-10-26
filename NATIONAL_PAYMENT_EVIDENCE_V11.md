# EVIDENCE-X v0.11 — National Vaccine Procurement Evidence: Primary Source Protocol

**As of 2026-10-26; scope: Portugal, Germany, Poland, EU judgment, and Pfizer SEC subsidiary records.**

## Independently discoverable primary publications

| Ref | Official document | Fact it can support | Prohibited inference |
| --- | --- | --- | --- |
| PT-TDC-2023-13 | Tribunal de Contas, audit report 13/2023, pp. 50–54 | 38,037,199 Comirnaty doses ordered; 61,192,803 doses across six products; €991.6m aggregate order value; €352.0m net vaccine purchase expenditure **across multiple manufacturers** as of 2022-03-31; €41.3m EU initial contribution | No Pfizer-specific cash receipt or bank destination proven |
| DE-20/5883 | Bundestag Drucksache 20/5883, p. 59 | €3,872m (2021) and €6,694m (2022) German government COVID vaccine procurement expenditure **across manufacturers** | Neither figure is Pfizer-specific revenue |
| US-PFE-EX21 | SEC Pfizer Exhibit 21 as of 2025-12-31 | Pfizer reports Laboratórios Pfizer, Lda., Portugal as listed subsidiary (list is not exhaustive) | Does not establish where COVID procurement funds were paid |
| PL-KAS-2026 | Polish Ministry of Finance 2026-04-02 notice | Audit referral and investigation commenced concerning ministry procurement decisions; reported contractual obligation of nearly PLN 8bn | Not proof money paid or any Pfizer criminal conviction |
| PL-MZ-2026 | Polish Health Ministry 2026-04-01 notice | Unfinalised Belgian first-instance Pfizer Export v Poland judgment, approx 64m doses; Ministry announces intent to appeal | Not a final unappealable finding and not proof of settlement |
| EU-T36-23 | General Court judgment CELEX:62023TJ0036, 2025-05-14 | Commission access refusal annulled for inadequate explanation of non-possession of texts | Court did not establish bribery, a bank transfer, or wrongdoing by Pfizer |

## Original-byte collection

Use `python -m tools.national_originals_v11 --output validation/national-originals` in a **networked** environment. The script makes read-only HTTPS requests solely to hard-coded official hosts, rejects disallowed redirects, bounds file size, retains SHA-256, and distinguishes `captured_identity_tokens_match`, `captured_requires_identity_review`, and `blocked`. With offline fixtures, `pytest -q tests/test_national_originals_v11.py` must pass.

The GitHub Actions workflow uploads the original-byte archive as an expiring artifact (30 days) rather than making unreviewed documents part of source-control history. The receipt documents every unsuccessful request. An HTTP 200 or a correct SHA-256 **does not** establish issuer authenticity or unaltered context beyond what was received.

## Financial chain gates

A record is a **Pfizer-specific settled payment** only if a reliable record identifies the payer, payee legal identity (no alias-based merging), invoice/order reference, currency, actual value date, the paid amount, payment status and source provenance. National aggregate expenditure or an accrued liability is not enough. In the absence of that level of detail, `PFIZER_SPECIFIC_PAYMENT_NOT_DOCUMENTED` is the only allowable conclusion.

## Necessary lawful access requests

1. **Portugal DGS / ACSS / financial authorities**: 2020–2024 invoices, supplier legal identity, paid-order schedules, payment confirmation IDs, refunds/credit notes and accounting ledgers for Comirnaty under APA/PA; redaction of personal details and genuine commercial secrets may be applied. Refer to audit 13/2023, section 9.2 and footnote 157, which says auditors inspected vouchers making up >50% of aggregate vaccine expenditure.
2. **European Commission DG SANTE**: Contract/addendum publication status, aggregate vaccine-funding disbursement by legal recipient and date, and records specifying the entity which paid 2020–2023 APA advances. Request any part of a record that is releasable under Regulation 1049/2001; do not request private payment credentials.
3. **German Bundesministerium für Gesundheit**: actual paid schedules by legal recipient and fiscal year for COVID vaccines, separating centrally and bilaterally procured supplies, invoice identifiers and reasons for redactions.
4. **Polish Ministry of Health**: non-confidential contract, order and accounting fulfilment by legal counterparty, including Pfizer Export if applicable, and procedural status of the appeal and official 2026 inquiry.

**No external access request has been sent by this workflow.**
