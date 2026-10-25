# EVIDENCE-X v0.5 — EU structured sources

Status: **engineering implementation tested with synthetic fixtures**. Live provider correctness has **not** been validated in this release environment. A deployed installation must record actual observations before enabling unattended workflows. **No case-specific allegation is inferred.**

## Official documented upstream contracts

1. **CORDIS**. Official monthly Horizon Europe bulk projects export is a ZIP with machine-readable CSV. The adapter fetches a published snapshot and searches **exact grant IDs** in project and participant rows. It stores the complete original ZIP (subject to bounded size), SHA-256 and canonical project/participation records. Names are *not* auto-merged; programme inclusion is not a payment receipt. The versioned monthly source may lag the portal. The live 25 October 2026 CSV uses semicolon separators; both semicolon and comma snapshots are parsed and tested. CORDIS also provides a public EURIO SPARQL endpoint and an authenticated Data Extraction API (API key + EU Login required); neither is silently claimed to be used by this adapter.
2. **Funding & Tenders**. Documented public SEDIA search endpoint accepts a **POST with a `query` form field**. Adapter stores original JSON, flags unknown schemas rather than guessing, and exposes known result containers as `search_hit_unreviewed_not_award`. It does **not** convert search hits into financial transfers or legal ownership relationships. Mapping to project beneficiaries/awards requires separately validated and versioned provider schema.
3. **EU court documents**. CELLAR CELEX dissemination URL supports a machine-readable **XML tree notice**; adapter requires a matching CELEX string in secure XML and preserves bytes + SHA-256. It separately requests PDF, accepts only real `%PDF-` with `application/pdf`, and otherwise reports `metadata_only`. XML notice is not the court judgment. A PDF with a matching URL still requires independent document identity and legal review. Do not bypass providers' bot controls.

Official documentation: https://cordis.europa.eu/about/services ; https://cordis.europa.eu/about/dataextractions-api ; https://data.europa.eu/data/datasets/cordis-eu-research-projects-under-horizon-europe-2021-2027 ; https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/support/apis ; https://op.europa.eu/en/web/webtools/linked-data-and-sparql-test-linda ; https://eur-lex.europa.eu/content/help/data-reuse/reuse-contents-eurlex-details.html

## Implementation

- `app/structured_v5.py`: bounded HTTP connectors with official hosts, TLS, no untrusted redirects, content-type and shape checks, original bytes, controlled exact-ID import.
- `app/v5_api.py`: authenticated POST ingestion routes `/v5/official/cordis/grants/{id}`, `/v5/official/funding/search/{keyword}`, `/v5/official/courts/cellar/{celex}` and `/v5/official/courts/cellar-sparql/{celex}`. The second uses a read-only, CELEX-constrained official SPARQL query to find PDF dissemination items even where the direct CELLAR notice endpoint redirects or blocks.
- `tools/sync_structured_v5.py`: one-shot controlled sync using a designated migrated database; JSON report. Set three env arrays to limit targets.
- `app/worker.py`: existing periodic worker supports separate `EVIDENCE_X_V5_ENABLED=1` opt-in; limits 3 CORDIS IDs, 10 search terms, 10 CELEX IDs; minimum rechecks of 27/7/30 days respectively. CELLAR direct REST and official SPARQL are checked independently with separate statuses.
- No new SQL tables/migration. Uses existing `sources`, `canonical_records`, and `audit` schema (Alembic v0.3 baseline). Encryption settings are inherited from production configuration.

## Running with PostgreSQL

Create a **separate** staging database first and run `alembic upgrade head`. Set `DATABASE_URL`, `EVIDENCE_X_REQUIRE_ENCRYPTION=1` and `EVIDENCE_X_EVIDENCE_KEY`; preserve independent key backups. Do not run migration/testing against an original investigation dataset. Then for targeted capture:

```sh
export EVIDENCE_X_V5_CORDIS_GRANTS='["101000000"]'  # illustrative ID, not confirmed
export EVIDENCE_X_V5_FUNDING_TERMS='["vaccines"]'
export EVIDENCE_X_V5_CELEX_IDS='["62023TJ0036"]'
python -m tools.sync_structured_v5 --output validation/structured-v5.json
```

Only enable `EVIDENCE_X_V5_ENABLED=1` in an operational `worker` after checking per-provider results and lawful reuse requirements. Failure status `blocked` **does not mean that a record or link does not exist**. Do not publish alleged person/company relationships based on name matches, official opportunities, or a mere case metadata notice.

## Validation gates and known limits

- Unit tests: mock request, published format, hashes, idempotency, malformed responses, redirects and auth; CI records its exact result.
- **Live API**: must separately verify snapshot accessibility and schema for each release. The Funding & Tenders response structure varies across search indices; unknown root containers remain `unmapped_schema`. CORDIS CSV may evolve. Some CELLAR responses redirect and the case document may remain blocked or available only in HTML. These are explicit incomplete results, not findings.
- Source hash proves *what EVIDENCE-X captured*; independent source authenticity and judicial evidentiary admissibility require separate review.
- Original ZIPs and PDF documents may contain personal data. Ensure legal basis, retention controls, secure database and access review before ingesting.
