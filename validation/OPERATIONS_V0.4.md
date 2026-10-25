# EVIDENCE-X v0.4 — operational validation protocol

**Release status:** Operational checks and a real PostgreSQL integration test have been implemented. A successful validation requires an actual connected PostgreSQL instance and successful primary-document HTTP capture. Offline unit-test success is **not** proof of either.

## A. Local/production-like PostgreSQL environment

1. Install Docker Desktop (Windows) or Docker Engine with Compose (Linux). Confirm `docker compose version` and ensure port 8018 is free. Do **not** delete/replace any existing EVIDENCE-X volume.
2. Copy `.env.example` to `.env`, set random `POSTGRES_PASSWORD` (32+ characters), `EVIDENCE_X_API_KEY` (32+ characters), and a real Fernet `EVIDENCE_X_EVIDENCE_KEY` generated with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Store key in a secret manager and a separate tested recovery procedure. Never commit `.env`.
3. Run `docker compose config --quiet` to preflight values, then `docker compose up --build -d`; check `docker compose ps` and migration logs: `docker compose logs --tail=100 migrate postgres api`.
4. Check `http://127.0.0.1:8018/health/ready` using `X-Evidence-Key` (it is protected by RBAC). Expect `database: postgresql`, `schema_migrated: true`, and `state: ready_for_controlled_testing_not_public_production`.
5. Confirm encrypted evidence bytes with a designated integration test database, **not** by modifying production investigation records. CI runs `tests/test_postgres_v4.py` against PostgreSQL 16 after Alembic migrations. Never re-run tests against a DB containing real user evidence.
6. Ensure audited backups, restore test, TLS termination, role-based operator accounts, least privilege, restricted ingress, logging and retention policies prior to multi-user deployment. A localhost port binding alone is not production network security.

## B. Official-provider contract tests

Run `python tools/probe_sources.py --output validation/live-source-probe.json`. The output classifies each HTTP observation independently: `compatible_shape`, `reachable_needs_schema_review`, `http_error`, `redirect_requires_review`, `network_unavailable`, or `shape_incompatible`.

- A 200 response **does not** establish a source document's authenticity or data completeness.
- F&T PIC JSON structure is deliberately marked `schema_review_required` until mapped to a versioned public object specification. The public example PIC returned a 10.1 MB response on 25 October 2026; this connector's documented limit is now 16 MB for that route only (other endpoints remain bounded separately).
- TED public notices are not universally representative of pandemic/centralised purchase contracts; no-match is not a negative finding.
- CORDIS pages and official court pages may use anti-bot gates. Do not bypass access controls.
- `response_sha256` is an observation of the captured **probe** response, not a source-ingested original (probes do not add anything to the evidence DB).

The CI workflow runs probes in a non-blocking job and archives JSON. When the provider is unavailable, the report must say **validation blocked**, not 'no record exists'. No private API key is needed for tested public endpoints.

## C. Real-document end-to-end investigation

Run **only in a fresh migrated test database**, after configuring the database and encryption key:

```bash
python -m tools.validate_case_live --output validation/case_live
```

The case contacts the original European Court of Auditors Special Report 19/2022 and a stable EUR-Lex URL for Case T-36/23. HTTP responses must include identifiable full document content; blank responses, redirects, HTTP errors and anti-bot pages do not qualify. Captured **original bytes** are stored with SHA-256, cited as *context* for claims in `under_review`, and then packaged into a verifiable ZIP containing original source bytes, JSON, PDF and a manifest. No corporate ownership path or personal allegation is manufactured.

Results:

- `CAPTURED_UNREVIEWED`: two HTTP source originals captured; **human source, factual and legal review still pending**.
- `PARTIAL_SOURCE_COVERAGE`: at least one original captured, one or more blocked.
- `BLOCKED`: zero source originals captured; **no dossier created**.

The E2E test with fixtures (`tests/test_case_v4.py`) is only a synthetic *pipeline* check and must never be described as a live provider check. Source authentication, eIDAS qualified timestamps, payment trails and legal admissibility require separate, independent evidence and review.

## D. GitHub Actions

Workflow `.github/workflows/ci.yml` now adds:

- `unit`: offline deterministic regression suite (no PostgreSQL).
- `postgresql-integration`: actual PostgreSQL 16 service, Alembic migration, encrypted round-trip, persisted evidence, audit and PDF/ZIP verification.
- `external-provider-compatibility`: actual read-only requests, produces JSON artifact; upstream failures classified but do not break code CI.
- `live-primary-document-case`: on push/PR (and manual dispatch) using a **temporary migrated PostgreSQL 16 instance**, produces validation JSON and an original document packet only after successful capture. This job tolerates upstream failures but its validation receipt must state `BLOCKED` when no source was captured.

A workflow result is not deemed successful until GitHub Actions provides a visible success result for the relevant job. Operator must review logs and artifacts; external source compatibility is independent of code test success.

## E. Observed GitHub CI smoke validation on 25 October 2026

Initial official API probes returned compatible shapes for GLEIF, French Recherche Entreprises, TED, CORDIS public HTML and ECA report. BORME returned HTTP 400 prior to sending the officially required `Accept: application/xml` header (see BOE technical documentation, 28 May 2026); Funding & Tenders PIC returned 10,125,370 bytes (previous 3 MB probe cap); EUR-Lex returned HTTP 202/anti-bot challenge. We corrected the BORME request header, enlarged the specific F&T PIC bound and rerun CI. Each validation receipt is a snapshot; the next CI result supersedes earlier results only for actual checked endpoints.

Temporary PostgreSQL 16 CI tests verified Alembic migration, encryption of stored original bytes, database round-trip and packet hash verification. CI PostgreSQL is not the user's Windows workstation or a deployed, backed-up production database. The real document case captured exactly one primary ECA HTML source (134,430 bytes, SHA-256 `87ed5e4d442a96641caab04540e1937484122499c5a44de1ab3f09f5f049c650`) and classified EUR-Lex challenge as blocked; SHA-256 research packet `a466aab514897ed71f3cca11ed2c671cab1ab642d02d9ad1da62e50a9bb27fee` verified independently. No relationships or financial transfers were inferred.
