# EVIDENCE-X v0.12 — Evidence Intelligence Engine

**Release class:** working deterministic investigation-assistance module, not autonomous AI fact-finding, a court-certified evidence service, or a production multi-tenant system. Existing v0.11 source collectors are unchanged.

## Functional features

* Human-researcher-created hypotheses in five classes: corporate identity, procurement execution, payment continuity, ownership link, and possible conflict-of-interest examination. The engine generates **specific missing-document requests** and exports PDF evidence plans.
* Structured, source-located assertions with explicit subject/entity ID, *exact* project/invoice/contract scope, country, ISO dates and typed financial values. Captured primary bytes are hashed and their integrity checked on entry and on export.
* Candidate contradiction detection **only** among potentially single-valued fields with the same subject, transaction scope, jurisdiction, unit/currency, and overlapping documented dates. Unknown time coverage yields `missing_temporal_scope`, not an accusation. Different currencies do not auto-compare.
* Read-only exact identifier comparison across official registries; suggestions require independent human review and never merge entities or infer familial/ownership connections. Germany HRB/HRA without registering court is explicitly excluded from cross-record identification.
* Optional literal quote verification for actual HTML, JSON, text, XML and reasonably-sized PDF documents. A quote must be found in retained original bytes. An unverified/missing/synthetic source cannot pass evidence acceptance.
* Evidence checklist requirements remain `missing` until **another reviewer** accepts an attachment, after SHA-256 and quote checks. All original bytes remain stored in the existing encrypted `Source` storage. SQL-level relationships are documented provenance pointers, not validated conclusions.
* Hypothesis can only be `close_unsubstantiated` or `escalate_to_legal_review` after independent review; it can **never** become automatically `proven`, `criminal`, or `corrupt`. A completed checklist means sufficient documentary coverage for legal review, not truth or legal admissibility.

## Access and privacy

API available at `/v12/` and local console at `/eie`. The console stores the API key in memory only. All data-changing routes require `X-Evidence-Key`; review routes additionally require role `reviewer` or `admin`. The author of a hypothesis/statement cannot approve their own research, even with an admin key. Use role-specific distinct keys and audit actors for independent reviews.

**Do not load secret dossiers into a public GitHub repository.** Keep original confidential evidence only in an access-controlled installation; do not publish tokens, banking details or personal data. Apply GDPR/DPiA and retention rights before institutional use.

## Schema and deployment

Alembic migration `91a3b7f0e12c` creates additive `eie_assertions_v12`, `eie_hypotheses_v12`, `eie_hypothesis_evidence_v12` tables and index. Existing sources/claims/contracts are **not deleted, migrated automatically or reclassified**. Back up the database and evidence encryption key; run `alembic upgrade head` on a copy before updating any live installation.

SQLite is supported for local developer testing; PostgreSQL 16 is intended for controlled deployments. The existing production security prerequisites remain (encryption, secure roles, TLS, backups, monitoring). The console is not an Internet-facing hosted service.

## API

- `POST /v12/assertions`: propose structured claim anchored to existing Source and an exact locator.
- `POST /v12/assertions/{id}/review`: accept/reject (reviewer; origin source + exact quote required).
- `GET /v12/subjects/{entity_id}/contradictions`: propose dated, scope-matched document disagreements.
- `GET /v12/subjects/{entity_id}/identity-candidates`: exact official identifier leads, no fuzzy identity merges.
- `GET /v12/subjects/{entity_id}/intelligence`: read-only automatic scan of approved source objects, structured awards/payment records, contradiction candidates, exact-ID leads and next-document hypotheses. It never creates or authenticates payments.
- `POST /v12/hypotheses`: generate a new investigation question and evidence requirements.
- `GET /v12/hypotheses/{id}`: detailed evidence coverage, next official documents to request, source locators and hash states.
- `POST /v12/hypotheses/{id}/sources`: attach source-located documentary evidence.
- `POST /v12/evidence/{id}/review`: independent accept/reject; never automatic.
- `POST /v12/hypotheses/{id}/review`: close or refer to independent legal assessment.
- `GET /v12/hypotheses/{id}/report.pdf`: PDF research plan, with missing links and source hashes.

## Validation

```sh
python -m compileall -q app tests
python -m pytest -q tests/test_intelligence_v12.py
DATABASE_URL=sqlite:///./eie_staging.db alembic upgrade head
```

Test negative cases: conflicting values with same dated scope, incomparable currencies/dates, tampering, quote missing, self-approval, unverified metadata links, review-only API, PDF output, migrations. Synthetic fixtures are **tests, not real corporate evidence**.

## Not yet delivered

- Multilingual LLM/NLP extraction and cross-language semantic alignment with calibrated evaluations; v0.12 uses typed assertions rather than an unvalidated LLM. Its suggestion engine is deterministic and auditable.
- Automatic production-scale entity disambiguation, partner banking data, judicial admissibility certification, HSM-managed signing and qualified timestamps.
- Institutional security audit, hosted service deployment, continuous independent source-authentication and verified impact metrics.

**Release gating principle:** provide evidence and clear limitations rather than presenting an AI accusation.
