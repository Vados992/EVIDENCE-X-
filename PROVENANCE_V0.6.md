# EVIDENCE-X v0.6 — Documentary beneficiary and payment-chain validation

## Scope and explicit limits

This is an **evidence-first investigation component**, not an adjudication engine, a legal opinion, or an automated criminal accusation system. It can document reported award/participation data and *reviewed* evidence of consecutive payments. It cannot infer bank transfers, beneficial ownership, personal influence or illicit conduct from procurement notices or grant agreements.

Each participation is associated with an exact official-source SHA-256, a byte-preserving record, a dataset/row locator, project reference, and an explicit financial instrument. The source content is subject to independent authentication and human review. Database fields alone are not authoritative evidence.

## Data pipeline

1. **CORDIS** (official monthly Horizon Europe ZIP): download once through v5; use `app.import_v6.extract_cordis_beneficiaries` on retained bytes. Join `organization.csv.projectID` to the exact requested project identifier; extract `name`, `pic`, `country`, `role`, `ecContribution`. Interpret positive, well-formed `ecContribution` as **declared EC contribution** only, never paid money. Skip malformed fields explicitly and report missing/invalid values. Monthly snapshots may differ from live portal records.
2. **Funding & Tenders**: the SEDIA search adapter preserves JSON response and returns *search hits only*. Search hits are not promoted to grant awards, beneficiaries, contracts or payments. A researcher may record an explicitly sourced participation from an independently reviewed official object by using `POST /v6/participations` with document source ID and locator. Unknown schema remains unreconciled.
3. **Entity identifiers**: namespace + value + jurisdiction normalization. PIC/LEI globally scoped; national ID (SIREN, NIPC, VAT, etc.) must have an explicit ISO country. Name-only matching cannot establish identity. Existing RegistryIdentifier table provides source-anchored exact matching candidates, and a **reviewer** must approve final linkage. No silent entity merges or fabricated ownership relations.
4. **Money**: `grant_award`, `ec_contribution`, `contract_value`, `budget_allocation` are separate from `actual_payment`. Only existing `financial_records.instrument=actual_payment` with `review_state=reviewed` are eligible to appear in an actual cash-trace. To connect consecutive payment records, a source-located `payment_continuity_v6` attestation must exist **and be individually approved by a reviewer**. Currency and chronology are checked; cross-currency conversion is not inferred. No path means **insufficient documentary coverage**, not proof of absence. Even a reviewed chain does not prove identical money units or that all relevant transactions were captured.
5. **Court decisions**: approved official HTTPS hosts only (`eur-lex.europa.eu`, `curia.europa.eu`, `publications.europa.eu`, `op.europa.eu`); allow at most three redirects **within** that host set. HTTP challenge, 202/403, HTML and truncated/non-PDF are rejected; no anti-bot bypass. The exact PDF bytes and SHA-256 are preserved, initially `awaiting_human_verification`. An authorized reviewer must independently check the document's CELEX identity, completeness and legal meaning. PDF validation does not establish authenticity or legal admissibility by itself.
6. **Dossiers**: `/v6/dossiers/projects/{project_ref}.json|pdf` includes source IDs, hashes, locators and explicit review status, with warnings that reported contributions are not payments. Existing v0.3 verifiable evidence packet/signatures may be used for export; independent qualified timestamp service and legal opinion are still needed before claims of formal evidentiary admissibility.

## DB migration (never run automatically against unbacked-up investigations)

The Alembic revision `51e06b97a61a` adds three tables and one index without deleting existing rows:
- `funding_participations_v6`: source-anchored recipient references, explicit contribution type, identity review.
- `payment_continuity_v6`: separate independent documentary attestation for adjacent cash-transfer records.
- `court_documents_v6`: original PDF source ID and independent identity verification status.

In a **backed-up staging DB**, apply `DATABASE_URL='postgresql+psycopg://...' alembic upgrade head`. For PostgreSQL require `EVIDENCE_X_REQUIRE_ENCRYPTION=1` and a backed-up Fernet key. Never replay synthetic fixtures as public evidence; do not apply the test suite to production investigation data. The existing CI PostgreSQL job already creates a disposable PostgreSQL 16 database with migrations. v0.6 adds a migration smoke test and coverage of all new tables.

## API (RBAC, X-Evidence-Key required)

- `POST /v6/cordis/{grant_id}/beneficiaries` — exact grant snapshot and participant references (network).
- `POST /v6/participations` — record source-located, unreviewed asserted participation.
- `GET /v6/participations/{id}/candidates` — exact identifier candidates only.
- `POST /v6/participations/{id}/review` — reviewer only (`accept` or `reject`).
- `POST /v6/financial/continuity` — propose link only for documented actual payments.
- `POST /v6/financial/continuity/{id}/review` — reviewer only (`support` or `reject`).
- `GET /v6/financial/trace?start_id=...&end_id=...` — approved, unbroken payment path or no documentary coverage.
- `GET /v6/dossiers/projects/{project_ref}.json` and `.pdf` — inspect sources and limits.
- `POST /v6/courts/original` — authorized official HTTPS PDF retrieval (never bypass blocks).
- `POST /v6/courts/resolve/{celex}?language=en` — automatic official CELLAR SPARQL discovery, bounded PDF retrieval and explicit `metadata_only_no_official_pdf` when blocked.
- `POST /v6/courts/{document_id}/review` — independent document identity review.

## Reproduce tests

```bash
python -m pip install -r requirements.txt
python -m pytest -q tests/test_lineage_v6.py
DATABASE_URL=sqlite:///./staging_v06.db alembic upgrade head
DATABASE_URL=sqlite:///./staging_v06.db alembic current
```

Integration gates not yet met: full live F&T beneficiary schema mapping, live CELEX T-36/23 PDF capture if upstream permits, signed qualified timestamp, official bank-payment data where legally authorized, independent counsel's admissibility assessment, local Windows PostgreSQL deployment, production backups/restores. Do not label v0.6 production-ready until these have been tested and recorded.

To generate an independently inspectable internal research receipt from a **migrated, designated** database without scraping new data:

```bash
python -m tools.validate_v6_case --project-ref 101000001 --out validation/v6-case.json
# Optional: --start-id <entity> --end-id <entity> --celex 62023TJ0036
```

The output includes original source hashes and exact locators; it is a research report, **not a notarized affidavit or legal finding**.

v0.6 hardening: German HRB/HRA identifiers must include the registering court (district-wide number alone is not globally unique). A payment trace with altered source bytes is returned as `SOURCE_INTEGRITY_FAILURE` and must not be presented as a verified payment chain. Empty project research results report `NO_RECORDS`, not `PASS`.
