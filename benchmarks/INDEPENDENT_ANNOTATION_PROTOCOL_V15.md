# Independent validation protocol — EVIDENCE-X v0.15

**Status: evaluation harness, not independent scientific validation.** Before claiming measured precision/recall on real investigations, curate independently labeled corpora of original, legally obtained documents in each target language, document genre and jurisdiction. Retain bytes and SHA-256 in a restricted corpus, not in Git history.

## Dataset contract

Create a local JSON file with `dataset_class: external_dual_annotator_pending_audit`, `dataset_id`, `annotation_protocol`, `annotation_organization`, `collection_description`, and `documents` (see `benchmarks/synthetic_example_v15.json` for syntax). Each document has `id`, extracted `text`, `text_sha256`, `scope_key`, `language`, `source_file` relative to the restricted corpus root, `original_sha256`, `original_source_url`, `text_locator_reviewed_by`, and exactly two `annotations` with distinct `reviewer_id` values and `items`.

Each item must provide `predicate`, structured `value`, and **literal `quote` present in text**. Reviewers annotate independently and blind to model proposals. Record positive/negative examples, negation, different accounting periods, distinction of authorized grant amount versus paid settlement, translation pitfalls, scanned PDFs, tables and missing appendices. Use unambiguous invoice/contract IDs, legal identity and dates. Annotator disagreements are excluded from metrics and queued for adjudication; no synthetic adjudication permitted.

## Reproduction

`python -m tools.evaluate_independent_v15 benchmarks/synthetic_example_v15.json --output validation/v15-synthetic.json`

For a *real* dataset, supply `--corpus-root <restricted original files folder>`; the evaluator checks physical original-document hashes and whether extracted text was separately reviewed. Release redacted results when lawful, not protected original files.

Measure **precision, recall, F1, abstention, false positives, false negatives, and per-language breakdown** with stress tests of date/amount/negation. Pre-register sampling and reviewer independence. An easy synthetic set is not a performance estimate. The date-scoped semantic comparator also requires an independently annotated pairwise benchmark.

## Release gate

Do not label the system 'autonomous investigative AI proven on real cases' until qualified independent annotators, pre-registered splits, leakage checks, secure source preservation, blinded gold labels, third-party adjudication and externally replicated results exist. Evaluator result `external_independent_validation_completed` remains **false** regardless of self-declared dataset metadata.
