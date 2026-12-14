# EVIDENCE-X v0.16 — whole-PDF evidence processing and real-source validation preparation

**Release classification:** engineering preview on top of the unmerged v0.15 PR. **Not a scientifically validated autonomous investigator.**

## What changed

- `/v16/research/full-document-cycles` accepts the same human-gated source/subject/hypothesis constraints as v0.15 and a **per-window** budget of 1–40 pages. For eligible preserved PDFs of up to **2,000 pages** and the existing v0.13 **6 MB source limit**, all pages are visited in consecutive windows. The already existing v0.15 savepoint **aborts the entire source** on any window failure.
- Original-byte SHA-256 must match before processing. Each page has extracted-text hash and a precise `pdf:page:N` locator. The cycle report includes total pages, visited pages, window count, warnings and candidate provenance; it does **not** mark candidates proven.
- Low/zero-text pages are marked `LOW_TEXT_PAGES_NO_OCR_POSSIBLE_SCANNED_CONTENT`. `whole_document_checked=False` in this situation, even when all PDF objects were visited. There is no OCR or visual interpretation in v0.16. Image-heavy annexes will require separately validated extraction.
- API enforces existing authentication and reviewer gates. No new migration: receipts persist in the v0.15 database schema.
- `tools/real_originals_smoke_v16.py` audits preserved primary-source and national audit ZIPs **locally**; no scraping and no publication of source text. Produces PDF page-count, SHA, text-page hashes and extraction coverage. It does not measure factual correctness.
- `tools/prepare_annotation_tasks_v16.py` creates separate, **unlabelled** blinded tasks for two human reviewers from real source documents. The tasks are not gold data. Original files and extracted snippets remain off public GitHub.

## Case study: source coverage, not fact accuracy

Local reprocessing of the Pfizer official original-byte archive and the national procurement archive confirmed 7 PDF originals (5 plus 2), 654 pages in total. All seven SHA-256 digests matched their prior receipts. **120 pages** had fewer than 30 extracted characters (85 in the Commission APA, 34 in Portuguese audit, 1 in German report) and need imaging/layout/OCR validation before any whole-document completeness claim. Neither semantic precision nor recall was measured; independent labels do not exist yet.

`python -m tools.real_originals_smoke_v16 <previously_archived_evidence.zip> <national_evidence.zip> --output local-report.json`

`python -m tools.prepare_annotation_tasks_v16 <archive1.zip> <archive2.zip> --output-dir restricted-review-tasks`

**Never commit** downloaded original bytes, extracted private content, API keys, annotation packets or protected personal records into this public source repository. A generated blind packet is merely a data collection invitation; reviewer identities and independent judgments must be externally verified. Pre-register language/genre stratification and add two blinded external annotators and independent adjudicator before reporting precision, recall or F1.

## Remaining strict release gates

1. Confirm GitHub CI startup and full v0.15/v0.16 tests. All jobs in v0.15 PR #19 were marked failed **before any step logs appeared**, making a code-level diagnosis impossible from available logs. This is not a passing test result, nor a proven application-code failure; inspect repository Actions settings / runner allocation and rerun after the infrastructure issue is resolved.
2. Review actual pages, especially image-heavy contractual annexes; add legally permitted OCR / tables parser with original image coordinates and separate fidelity validation.
3. Independent, blinded human annotations on real cases, held-out testing per language and document genre, measurement of exact quote/identity/date and false positive rates, external reproducibility.
4. Institutional security review, GDPR DPIA, immutable signed audit chain, scheduled backup and restore test, least-privilege deployment.

**Status:** DOCUMENT PARSING COVERAGE measured; FULL DOCUMENT INTERPRETATION NOT PROVEN; INDEPENDENT VALIDATION NOT COMPLETED.
