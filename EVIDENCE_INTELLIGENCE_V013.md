# EVIDENCE-X v0.13 — Multilingual Evidence Intelligence (engineering release)

## State and non-negotiable boundaries

**Purpose:** provide cited multilingual document leads, context-aware candidate disagreements, next-document instructions (from v0.12), and inspectable measurement tools. **Not** an autonomous court, a validated multilingual foundation model, a criminal adjudicator, or a production evidence authority.

**Supported scripts/languages in the conservative built-in rules:** English, Spanish, Portuguese, German, French, Russian and Ukrainian. Lexicon support is deliberately narrow (explicit paid/unpaid, contract value, grant allocation). It is not a broad semantic comprehension claim. Unstructured prose/tables are outside current validated scope; scanned documents require permissioned OCR and manual verification.

**Optional local model:** an operator may enable `EVIDENCE_X_ALLOW_LOCAL_MODEL=1` and select an installed model served by an Ollama-compatible local `http://127.0.0.1:11434/api/generate`. **No model or model weights are bundled or installed.** Code accepts only loopback HTTP; external providers and nonlocal addresses are rejected. JSON output is untrusted, size-bounded, and quote-anchored to actual original text. Model extraction is not a source of truth. Model-assisted quality has not been measured; it must be evaluated per installed model/language/version and dataset.

## Architecture

1. Existing `Source` stores the original bytes with SHA-256; production configurations encrypt payloads at rest.
2. `app.semantic_v13.source_segments` verifies original bytes and extracts page-located PDF text, visible HTML or bounded text/XML/JSON. PDF scans are paginated (default max 80 pages/request), with explicit coverage metadata. No silent full-document claim for partial windows.
3. `lexicon_extract` returns multilingual, minimal, source-quoted **candidate statements** with a constrained financial predicate. Grants and awards never become `actual_payment`. Missing words and ambiguous number formats are omitted.
4. `extract_source` stores idempotent provenance-linked candidates in `eie_candidates_v13`, with exact transaction/case-reference quote check. If the reference is missing from the quotation: `pending_context`, **not linkable to the research case**.
5. `semantic_disagreements` compares canonical values only after exact subject, scope and same predicate/currency. Missing effective dates and amendments are **mandatory human review gates**. Different currencies/financial instrument categories are incomparable; the output is never an accusation.
6. A `reviewer` role must explicitly promote a directly anchored statement. The existing v0.12 double-checking and distinct-reviewer safeguards then apply. Review establishes that a document *states something*, not that the claim is true or legally decisive.
7. `tools.evaluate_semantic_v13` measures exact candidate type+value precision/recall/F1 against labels, with per-language breakdown, a synthetic pair-disagreement matrix, dataset identity and SHA-256. It rejects purported independent datasets without a reviewer ID and an annotation protocol.
8. `tools.real_corpus_smoke_v13` checks parsing and SHA-256 on real, **previously acquired** files. It performs no network access, no claims adjudication, and cannot compute accuracy on unlabeled documents.

### API

- `POST /v13/documents/extract` `{source_id,subject_id,scope_key,start_page?,max_pages?}` — writes only proposed candidates, includes PDF coverage warning.
- `GET /v13/subjects/{subject_id}/scopes/{scope_key}/semantic-disagreements` — tentative cross-language value disagreements.
- `POST /v13/candidates/{candidate_id}/review` — requires reviewer role and detailed written review, no inference of factual payment.
- `POST /v13/documents/local-model-extract` — opt-in loopback-only model, no external transfer.

### Reproduction

```sh
python -m pip install -r requirements.txt
DATABASE_URL=sqlite:///./fresh_staging_v13.db alembic upgrade head
python -m pytest -q tests/test_semantic_v13.py
python -m tools.evaluate_semantic_v13 --dataset benchmarks/semantic_holdout_v13.json --output validation/semantic-holdout-v13.json
python -m tools.real_corpus_smoke_v13 --archive /path/to/previously-captured-originals.zip --output validation/real-corpus-v13.json
```

On PostgreSQL, enable the existing secure encrypted configuration and run migrations on a **backed-up staging DB** before production consideration. Never run fixture tests against operational investigations.

## Measurement and limits (2026-10-27)

- Synthetic **engineering regression**, 31 short generated examples in 7 languages: 25/25 target candidate records recovered, zero false positives on this **curated/tuned synthetic set**. Precision/recall/F1: **1.0000** in this regression only. Five toy cross-language pairs: 1 positive and 4 negative matched their toy labels. **These figures cannot estimate deployment accuracy.**
- Pilot parsing of 14 **real source-file copies** previously archived in the Pfizer case: 14/14 document files decoded/parsed across bounded page windows, zero verified facts generated. Seven unreviewed lexical cues were found within lengthy issuer PDF reports; each requires verification of the specific reference and source context. **No human-labelled correctness metric can be reported** for these real files.
- Not yet run: independent blinded labelling on external legal/corporate documents, agreement analysis among reviewers, unbiased longitudinal investigation replay, failure/attack exercises on a connected local model, multilingual tables/footnotes/handwriting, high-volume throughput tests and tested backup/restore.

## Independent validation plan (not claimed completed)

Freeze a **nontraining** dataset representing actual source versions and jurisdictions, with permissions, original-byte hashes, official URLs and document date. Have two independent subject-matter reviewers assign labels without showing model output. Resolve disagreements via a third reviewer; retain disagreements and annotator IDs. Measure candidate extraction and material contradiction precision, recall, F1 **per language, document type and entity class**, with bootstrap 95% intervals, source traceability, human-review workload, and inter-annotator agreement. Include adversarial controls (translated amounts, decimal separators, unapproved bank references, amendments/revocations, same-name different entities, temporal mismatches, OCR failures). Conduct separate UAT on a staged PostgreSQL environment and legal/privacy/security review (including GDPR).

**Release gates should be predeclared before that independent trial.** As an engineering proposal rather than a measured result: stratified precision ≥0.95 on automatically surfaced financial-payment claims, calibrated abstention when evidence missing, zero unreviewed automatic approvals, and no known cross-entity/cross-currency payment merging. Any material category below threshold blocks operational deployment.

## Disclosure and security

The GitHub repository was observed as **public** on 27 Oct 2026. Commit only source code, synthetic benchmarks and redacted result summaries; never upload raw investigation records, API keys, unredacted sensitive personal data, model prompts containing nonpublic records or the encryption key. Third-party data processing is off by default. The research supervisor, not EVIDENCE-X, determines lawful reuse and access requests.
