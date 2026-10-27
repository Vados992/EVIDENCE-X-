# EVIDENCE-X v0.14 — strict temporal cross-document disagreement gate

**Status: engineering implementation with SYNTHETIC unit tests; NOT an independently validated multilingual semantic reasoning model.** This quality gate is additive to EVIDENCE-X v0.13's existing seven-language extraction, optional loopback-only model, and v0.12 hypothesis review. No historical investigations are migrated, overwritten or promoted to proven facts.

## Objective

False contradiction leads are expensive and may unfairly implicate people. The v0.13 semantic comparison matched exact company, scope and predicate, but can present unequal statements that relate to different effective dates or different periods. The v0.14 comparator checks:

- same legal subject, exactly the same reviewed scope key, predicate, and different original source documents;
- equal currency and exact, unambiguous calendar date **explicit in each quoted excerpt**;
- a SHA-256 match for the stored original and verbatim quoted text in the appropriate PDF page or extracted text;
- different comparable values, returning **CANDIDATE_ONLY_REQUIRES_CONTEXT_AND_HUMAN_REVIEW**, never alleging criminal wrongdoing.

If the dates are missing or ambiguous, it returns `requires_dated_documents` and names the next voucher/settlement documents. If dates differ, it reports `not_comparable`; neither becomes a contradiction. The checklist for a potentially inconsistent cash-settlement status requests dated bank/treasury settlement confirmation, invoice payment ledger and credit/refund/amendment records. Different currencies are **not** automatically converted.

New endpoint (inherits global authentication and RBAC):

`GET /v14/subjects/{subject_id}/scopes/{scope_key}/disagreements`

## Independent evaluation remains a separate gate

EVIDENCE-X v0.13's published synthetic performance (31 examples, 25 extracted labels) **cannot establish precision on real investigations**. The existing v0.13 external human-labeled evaluation interface requires actual independent annotated data; do not call simulated labels independent. A defensible real evaluation needs blinded annotation of a multi-jurisdictional, multilingual document sample, agreement/adjudication records, observed extraction precision/recall, false contradiction rate, stratified breakdown by country and document type, and explicit blind spots (scans, amendments, partial PDFs). The 14 original Pfizer-related public documents used for the previous smoke test are **unlabeled parsing tests only** and cannot be reclassified as gold labels without an independent annotation process.

## Validation and limits

Run `python -m pytest -q tests/test_eie_quality_v14.py` to verify date overlap, currency, identity, source integrity filter and no-automatic-verdict states. These are synthetic examples only. On a real PostgreSQL deployment, run the existing migrations and full test suite before enabling the new API. This new module requires no schema migration; it only reads the existing v0.13 candidate table and source bytes.

Date coverage intentionally supports ISO `YYYY-MM-DD` and unambiguous European `DD.MM.YYYY`/`DD/MM/YYYY`. Natural-language dates, document-effective-time versus posting dates, partial statements, timezone and settlement cutoffs require human review. The quoted date may be an invoice issuance date rather than a payment value date: **even matching dates cannot prove a financial contradiction**. Source integrity does not establish legal authenticity or correctness.

Protect document content and source IDs, use approved data retention, and never publish suspect identities as wrongdoing based on algorithmic comparisons.
