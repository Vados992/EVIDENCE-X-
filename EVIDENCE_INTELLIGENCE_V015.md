# EVIDENCE-X v0.15 — bounded research-cycle orchestration and validation gates

**Status:** runnable source-to-hypothesis workflow, not autonomous investigation, factual adjudication or production certification. No network requests are performed by the cycle. It processes explicitly selected and already-archived source IDs using the v0.13 multilingual candidate extractor, the v0.14 date-sensitive disagreement comparator and the v0.12 human-gated evidence/hypothesis registry.

## One controlled cycle

1. Validate an existing subject ID, exact contract/invoice/grant reference, legal research question and up to 20 source IDs. Do not search for people's private bank records or silently merge related names.
2. Check each source against SHA-256 and reject `reference_only`, `user_supplied_unverified`, `synthetic_test_fixture` and other unverified origin statuses. Parser failures and non-searchable image PDFs become `UNSUPPORTED_OR_UNREADABLE` rather than 'no evidence'. Retain truncated-page warnings.
3. Extract *candidates* only from archived bytes, with exact quotations, source IDs and locator paths. The cycle receipt includes candidate IDs, source locators and quote digests, not duplicate raw excerpts. Read protected original evidence through existing RBAC-controlled routes. No automatic acceptance.
4. Compare date- and reference-scoped candidates from **only the source IDs selected and integrity-checked in this cycle** via v0.14. Unmatched dates, currencies, jurisdictions or accounting basis go to a human review queue, not a misconduct finding.
5. Create or reuse an **unverified** research hypothesis; produce a list of source classes needed for it, including payment voucher requirements. Unreviewed documents never satisfy requirements in the report.
6. Save the cycle's JSON snapshot and SHA-256 into a migrated table, append an existing hash-linked audit entry. View prior receipts at `GET /v15/research/cycles/{receipt_id}`. These hashes detect local inconsistency, **not administrator tampering if both bytes and checksums can be rewritten**. Trustworthy external signatures/timestamps are still needed.

Use local web console `/eie-cycle` with an investigator API key; see `/docs` for `POST /v15/research/cycles`. API access uses existing role/key firewall. The cycle intentionally does not automatically fetch additional public sources; document requests are recommendations for authorized researchers.

## Independent evidence-quality evaluation

`tools/evaluate_independent_v15.py` implements a separate, reproducible metric harness: per-language TP/FP/FN, precision, recall, F1, abstentions, plus explicit annotation disagreements/exclusions. The only bundled fixture is synthetic; it **cannot establish accuracy on real investigations**. A real corpus must include preserved originals, SHA-256, extraction text and its checksum, per-document source URL, separate extracted-text reviewer and two independently labeled, blinded gold sets. It is forbidden to label self-supplied annotations as independently audited by the tool; even `external_dual_annotator_pending_audit` reports `external_independent_validation_completed: false`.

**Known exclusions**: no OCR for scans; large PDFs are capped at 40 pages/request; limited financial lexicon (not comprehensive multilingual NLU); legal-causal arguments and entity ownership require human counsel; note dates need expert interpretation. v0.13 real-source parsing smoke tested 14 source files but **no independent real-corpus precision/recall has been measured**. A model is not trusted to determine payment by mere allocation, and no illegal transfers or wrongdoing are inferred from corporate proximity.

## Testing and migration

- `python -m pytest -q tests/test_eie_cycle_v15.py tests/test_independent_eval_v15.py`
- `python -m tools.evaluate_independent_v15 benchmarks/synthetic_example_v15.json`
- Fresh staging DB: `DATABASE_URL=postgresql+psycopg://... alembic upgrade head` (after backup and migration review); use controlled CI PostgreSQL first. **Do not run migrations against a live evidence database without backup/rehearsal.**
- Code and synthetic benchmark are safe for a public repository; do not commit restricted source originals, private annotations, credentials or subject-specific bank data.
