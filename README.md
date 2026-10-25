# EVIDENCE-X v0.1 — Evidence-first investigation MVP

> **Status:** Runnable engineering MVP, **not** a validated investigative finding or production-grade multi-user service.
> Scope: corporate records (GLEIF), public procurement (TED), trusted EU document capture, researcher-supplied EU CSV subsets, sourced relationships, audit trail, dossier API.

## Quick start

Requires Python >=3.11. From this folder:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate ; macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -c "import secrets;print(secrets.token_urlsafe(40))"  # set as EVIDENCE_X_API_KEY in your environment
# Linux/macOS:
export EVIDENCE_X_API_KEY='<generated-value>'
# Windows PowerShell:
# $env:EVIDENCE_X_API_KEY='<generated-value>'
uvicorn app.api:app --host 127.0.0.1 --port 8018
```

Open http://127.0.0.1:8018 ; paste the generated API key into Secure Access. Swagger docs: http://127.0.0.1:8018/docs .

Or with Docker: copy `.env.example` to `.env`, set a 24+ character randomized key; then `docker compose up --build -d`.

**No test/demo relationships are seeded.** If the graph is empty, that accurately means that no evidence-backed relationships were entered.

## Tested API endpoints

- `GET /health` — process liveness only
- `GET /gleif/search?q=...` — name candidates only (no auto-merge)
- `POST /ingest/gleif/{exact_lei}` — fetch and retain original official record, upsert legal entity by LEI
- `POST /ingest/ted` `{ "query": "FT~\"vaccines\" AND PD>=20250101", "limit": 10 }` — stores official JSON search response
- `POST /ingest/document` `{ "url": "https://eur-lex.europa.eu/...", "external_id": "...", "provider": "court_document" }` — fetch and hash allowlisted official document
- `POST /ingest/csv?provider=eu_fts&reference_url=<official-url>&id_column=<column>` — CSV upload; always flagged **user supplied, unverified**
- `POST /entities` — create manual, explicitly unverified person/authority/entity for research
- `POST /edges` — researcher-entered link must point to captured source; default **reported**, not automatically validated
- `POST /claims`, `POST /claims/{id}/citations` — claim with supporting/contradictory/contextual source references
- `GET /graph`, `GET /paths?a=<id>&b=<id>`, `GET /dossiers/{id}` — source-linked, direction-aware graph exploration and dossier JSON
- `GET /sources/{id}/verify`, `GET /audit/verify` — object and audit integrity inspection

Every endpoint except `/`, `/docs`, `/openapi.json` and `/health` requires an `X-Evidence-Key` header. The dashboard holds the key **only in browser memory**.

### Automated ingest

Set only legally reviewed, exact LEIs in `EVIDENCE_X_GLEIF_LEIS` (comma-separated), and targeted TED queries as JSON in `EVIDENCE_X_TED_QUERIES`. Run `python -m app.worker` once, or `python -m app.worker --loop` (minimum one hour; default six hours). Docker compose includes an optional worker service.

## Official sources and limitations

| Source | Current behavior | Constraints |
|---|---|---|
| GLEIF | Live official LEI record/name search with traceable payload hashes | LEI covers legal entities, **not necessarily natural-person beneficial ownership**; candidate names never auto-merge |
| TED Search API v3 | Live EU procurement notice search and raw response capture | Notices are not proof of payments or personal enrichment; controlled expert queries; 50 results per run |
| EUR-Lex / InfoCuria / EC declarations | Official URLs fetched and stored as originals when accepted by host, format and server rules | PDFs/HTML **not** automatically interpreted or legally validated; robot challenges/redirects may prevent capture |
| CORDIS, Funding & Tenders, EU FTS | Researcher-provided CSV subsets with metadata and SHA-256 integrity | Uploads flagged unverified; official keys/full APIs and schema-specific normalization **not implemented** |
| National corporate registers | Manual official CSV subset or sourced claims | National APIs/registrations vary; no universal automated adapter |

Official docs:
- https://www.gleif.org/en/lei-data/gleif-api/
- https://docs.ted.europa.eu/api/latest/search.html
- https://docs.ted.europa.eu/ODS/latest/reuse/search-api.html
- https://cordis.europa.eu/about/dataextractions-api (API key/registered account required)
- https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/support/apis
- https://eur-lex.europa.eu/content/help/data-reuse/reuse-contents-eurlex-details.html
- https://curia.europa.eu/site/jcms/p1_1000063986/en/new-infocuria-case-law-database-and-search-tool

## Evidence integrity and legal safety

- Retains the raw received source bytes and SHA-256. Multiple changed versions of the same ID remain available.
- An append-only hash-linked **application audit chain** detects basic accidental/tampered changes. It is **not independently anchored, immutable, signed, or court-certified**; privileged DB operators can still change/erase both evidence and chain.
- Sources contain metadata about provenance, not guarantees of truth. Documents are not human-verified on capture. Explicit contradictory claims are retained.
- Paths use a bounded BFS; a multi-hop path never signifies causation, corruption, influence, guilt or financial benefit. A reverse traversal remains labelled as such.
- No scraping of personal accounts, deanonymization, private financial data, or family-member profiling without verified public-interest basis and lawful processing.
- External URLs restricted to a list of trusted EU/GLEIF hosts, HTTPS and no auto-redirects (mitigates SSRF). API auth required. Never expose port 8018 publicly without TLS, strong authentication, rate limiting, incident handling, and DPA/GDPR review.
- SQLite suitable for local MVP only. PostgreSQL supported via `DATABASE_URL` with a compatible driver but not yet integration-tested; no migrations, SSO/RBAC, object storage, consent/retention automation, DPIA, or production monitoring.

## Deployment and testing status

Local tests use deterministic fixtures and mocked upstream responses. They verify evidence hashing, source linking, path provenance, guardrails, auth and connector parsing. **No live upstream calls were performed in the build environment because outbound networking is unavailable.** Live ingestion must be verified from an internet-enabled workstation.

## Next steps

1. Verify real GLEIF/TED responses against published schemas, pagination, and rate limits.
2. Implement vetted official Funding & Tenders Project & Results adapter; CORDIS DET API with registered credentials; audited EU FTS dataset import.
3. Add registry-specific national adapters, change detection, legal-name history, and probabilistic entity resolution **only as review queues**.
4. PostgreSQL migrations, signed/object-locked evidence storage, full provenance snapshots, role-based access, GDPR/DPIA, evidence export PDF with cryptographic manifest.
5. Human review workflow, counterevidence challenges, high-quality graph UI, reproducible release builds and third-party security review.

**Investigation targeting:** Treat all politicians/organisations identically under a documented standard. No assertion is presumed true because it appears in a social post or because a graph path exists.
