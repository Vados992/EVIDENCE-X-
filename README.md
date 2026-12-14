# EVIDENCE-X v0.17 — autonomous official-source discovery and evidence research

**Current release is merged into `main`.** The consolidated implementation includes the v0.15 human-gated research cycle, v0.16 bounded full-document review, v0.17 scheduled official-source discovery, restored versioned API routes, PostgreSQL readiness checks, and Docker Compose services.

EVIDENCE-X collects public records, preserves original bytes and provenance, detects candidate relationships and contradictions, and prepares review queues. It is not an autonomous adjudicator: search results are leads; hashes do not prove truth or authenticity; payment, causation, wrongdoing and legal liability require independently reviewed primary evidence.

## Run the full stack with Docker Compose

Requirements: Docker Engine/Desktop with the Compose plugin, and Python 3.11+ only for generating the Fernet key.

```bash
git clone https://github.com/Vados992/EVIDENCE-X-.git
cd EVIDENCE-X-
cp .env.example .env
```

Generate three independent secrets and one Fernet encryption key:

```bash
python -c "import secrets; print('EVIDENCE_X_API_KEY=' + secrets.token_urlsafe(48))"
python -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_urlsafe(36))"
python -c "from cryptography.fernet import Fernet; print('EVIDENCE_X_EVIDENCE_KEY=' + Fernet.generate_key().decode())"
```

Paste the generated values into `.env`; do not commit this file or share the encryption key. Then start the services:

```bash
docker compose up --build -d
docker compose ps
docker compose logs -f api discovery-worker
```

The stack runs PostgreSQL 16, applies Alembic migrations, starts the authenticated API on `127.0.0.1:8018`, and starts both the existing source-sync worker and the v0.17 discovery worker. The API port is bound to localhost, not exposed publicly by default.

Check readiness (replace the placeholder with the API key from `.env`):

```bash
curl -H "X-Evidence-Key: YOUR_EVIDENCE_X_API_KEY" http://127.0.0.1:8018/health/ready
```

Create the ten starter discovery campaigns (six TED/SEDIA searches and four official German/French parliamentary feeds):

```bash
curl -X POST \
  -H "X-Evidence-Key: YOUR_EVIDENCE_X_API_KEY" \
  http://127.0.0.1:8018/v17/discovery/campaigns/bootstrap-vaccine-case
```

The discovery worker polls on its configured interval (`DISCOVERY_POLL_SECONDS=60`). Review campaigns and results at `GET /v17/discovery/campaigns` and `GET /v17/discovery/hits`. API access requires a valid key and role; the primary `EVIDENCE_X_API_KEY` is the administrator key.

Stop the stack with `docker compose down`. Persistent PostgreSQL data remains in the named volume; `docker compose down -v` deletes that volume and its stored evidence.

## Current operational boundaries

- CI validation is not a deployment on a public server. This repository does not contain your production secrets, a hosted database, a domain, or a configured cloud deployment target.
- Portugal's national feed is not preconfigured yet; verify the official endpoint before adding it. German/French feeds monitor current publications and do not replace historical archive searches.
- TED and Funding & Tenders search snapshots are discovery leads, not underlying contracts, invoices or proof of payment.
- OCR for image-only PDFs and exhaustive portal coverage are not claimed. A failed or empty search is not proof that no records exist.
- Keep the service on localhost or behind a properly configured TLS reverse proxy, firewall and access-control layer. Do not expose the development Compose port directly to the internet.
- Back up PostgreSQL and the Fernet key separately. Losing the key makes encrypted evidence unreadable.

---

## Evidence Intelligence v0.15 — bounded end-to-end research cycle

[Technical scope and limitations](EVIDENCE_INTELLIGENCE_V015.md). Authenticated POST `/v15/research/cycles` and local UI `/eie-cycle` orchestrate preserved-source integrity checks, multilingual source-candidate extraction, date-scoped potential disagreements, unverified hypotheses and missing-document requests. An archived research-cycle receipt is SHA-256 verifiable. Human approval remains mandatory: no automatic proof of corruption, ownership, payments or guilt. The only included quality dataset is synthetic; real independent accuracy is **not** established.

# EVIDENCE-X v0.12 — Evidence Intelligence Engine

New source-grounded hypotheses, dated and scope-matched potential contradiction leads, cross-jurisdiction exact identifier proposals, documentary cash-gap analysis, independent reviewer decisions and PDF evidence plans. Local UI: `/eie`. See [EVIDENCE_INTELLIGENCE_V012.md](EVIDENCE_INTELLIGENCE_V012.md). **Not a guilt classifier, autonomous LLM investigation, or a legally certified platform.** Production source data and private keys must not be placed in this public repository.

---

# EVIDENCE-X v0.4 — operational validation extension

**v0.4 adds actual PostgreSQL-backed CI integration tests, official upstream compatibility probes, and a live primary-document case runner.** Verified run results: [25 October 2026 CI operational receipt](validation/RESULTS_2026-10-25.md) (real PostgreSQL PASS; live sources and document coverage PARTIAL). See [operator protocol](validation/OPERATIONS_V0.4.md). CI now exercises PostgreSQL persistence, encrypted evidence round-trips, schema readiness, and bounded live-source smoke tests. These checks do not establish exhaustive coverage or a production deployment.

# EVIDENCE-X v0.2.1 — Evidence-first investigative research MVP

**Stage: locally tested implementation, not an operational investigative finding or a legally certified evidence platform.** EVIDENCE-X is designed to collect public official records, distinguish sources from allegations, suggest non-destructive legal-entity matches, inspect typed financial relationships, and export independently hash-verifiable *research packets*. The platform must not be used to determine guilt, automatically accuse individuals, or infer a relationship merely from graph proximity.

## Run locally

Python 3.11+ is required.

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -c "import secrets;print(secrets.token_urlsafe(40))"
# Set EVIDENCE_X_API_KEY in your shell to the random value printed above.
uvicorn app.api:app --host 127.0.0.1 --port 8018
```

Open `http://127.0.0.1:8018` (web research UI) or `/docs` (API). Except health/docs/UI, routes require `X-Evidence-Key`. Avoid exposing the local service directly to the internet; it has **no multi-user RBAC, SSO, audit signing or GDPR production control plane**. Docker Compose is optional: copy `.env.example` to `.env`, set secure keys, run `docker compose up --build`.

For the development-only Python/SQLite path, `DATABASE_URL` defaults to SQLite. The full Docker Compose path above uses PostgreSQL 16 and applies Alembic migrations; CI includes PostgreSQL persistence, encryption, and readiness integration tests.

## Implemented sources

| Provider | Path | Auth / limits | Evidence outcome |
|---|---|---|---|
| GLEIF | `GET /gleif/search?q=...`, `POST /ingest/gleif/{LEI}` | Public endpoint | Official company identity by exact LEI. Not beneficial ownership. |
| TED | `POST /ingest/ted` | Public notice search | Captured notice data, not verified cash payments. |
| EU Funding & Tenders | `POST /v2/funding/search`, `POST /v2/funding/organisation/{PIC}` | Public SEDIA API, nine-digit PIC | Official raw JSON preserved; query responses are leads, not proof of grant/payment. |
| CORDIS Horizon monthly exports | `POST /v2/cordis/search` | Large public ZIP export | Search matching CSV/text/JSON/XML/XLSX archive members, preserve original ZIP. |
| France company register | `GET /v2/registry/fr/search?q=...`, `POST /v2/registry/fr/{SIREN}` | Open Recherche d’Entreprises API; observe rate limits | Exact SIREN match creates a company identifier, never a beneficial-owner link. |
| UK Companies House | `POST /v2/registry/uk/{company_number}` | Requires `COMPANIES_HOUSE_API_KEY` | Company profile by exact official registration number. |
| EUR-Lex EU case documents | `POST /v2/courts/eurlex/{CELEX}` | Official EUR-Lex HTML endpoint | Capture exact requested court document (no automated legal interpretation). |
| Commission declarations | `POST /v2/interests/search` | Official machine-readable ZIP (5 Oct 2026 release); may change | Source archive and textual record matches, including XLSX; **not independent asset/interest verification**. |
| Official documents | `POST /ingest/document` | HTTPS with strict approved-host list; manual document identifier | Raw bytes/sha256; source not independently authenticated beyond allowed host. |
| Official CSV subsets | `POST /ingest/csv` | Manually uploaded | Always labelled `user_supplied_unverified`. |

These endpoints have **mocked test coverage**. The development environment cannot reach external APIs, so live data retrieval, rate limiting, redirect behavior, complete vendor response schemas, and archive structure **still require real-world smoke tests**. A failed upstream response is reported as an error, not a false result. Some endpoints can be blocked or changed by their operator.

Official documentation:
- https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/support/apis
- https://www.cordis.europa.eu/projects
- https://recherche-entreprises.api.gouv.fr/docs/
- https://developer.company-information.service.gov.uk/
- https://eur-lex.europa.eu/collection/eu-law/eu-case-law.html
- https://commission.europa.eu/publications/declarations-interests-commissioners-machine-readable-format_en

## Review, graph, money records

- `POST /v2/identity/{entity_id}/suggestions`: fuzzy name similarity queues **potential** identity matches. Names alone cannot merge companies; `POST /v2/identity/review/{match_id}` records a reviewer decision + source + reasons. Both entities remain separate; review is not judicial identification.
- `POST /edges`, `GET /paths`, `GET /graph`: sourced relationship assertions and bounded path exploration, with edge direction/state retained. A path cannot prove causality, ownership, improper influence, or criminal liability.
- `POST /v2/financial-records`: exact cited original required, plus instrument type (`grant_award`, `procurement_award`, `contract_value`, `budget_allocation`, `actual_payment`, `declared_interest`), amount, currency, source locator, reference/date. `GET /v2/financial-paths?a=...&b=...` follows **directed** records and explicitly warns: a consecutive record sequence **does not trace the same money** unless genuine transaction linkage is independently established. Awards ≠ payments.
- `POST /claims`, `POST /claims/{claim_id}/citations`, `GET /v2/claims/{claim_id}/assessment`: supporting, contextual and contradicting material remains visible; the system never issues verdicts.

## Export, verification and audit

- `GET /v2/dossiers/{entity_id}.json` is the canonical dated evidence inventory containing verified local checksums, provenance, review status, contradictions and methodological limits.
- `GET /v2/dossiers/{entity_id}.pdf` is a human-readable interpretation of that JSON, not a court-certified report.
- `GET /v2/dossiers/{entity_id}.zip` creates an **independently verifiable research packet**: JSON, PDF, each captured original in `evidence/`, plus `packet-manifest.json` with per-file SHA-256 and canonical JSON snapshot hash. It fails closed on a corrupt source, and enforces size/item caps.
- Offline verification: `from app.archive import verify_packet; print(verify_packet(open('packet.zip','rb').read()))`. This checks tampering *within the archive*, **not whether a source published true claims, when it was published, or its legal admissibility**.
- `GET /audit/verify` checks the local hash-linked audit chain. The database remains mutable by administrators; external trusted timestamps, digital signatures, and immutable retention are **not yet implemented**.

## Automated selective polling

`python -m app.worker` runs one sync cycle; `python -m app.worker --loop` repeats with `SYNC_INTERVAL_SECONDS>=3600`. Configure exact LEIs / TED queries and other official sources with environment variables in `.env.example`. Large CORDIS/declaration ZIP sync is opt-in via `EVIDENCE_X_INCLUDE_BULK=1`; do not trigger bulk downloads hourly. The worker does not automatically build sensitive family relationships or infer beneficial owners.

## Tests

```bash
python -m compileall -q app
python -m pytest -q
```

Fixtures simulate official responses. **No claim of successful live provider connection, external authentication, final identity linkage, or bank payment tracing is made.** For an institutional deployment, complete permissioned bank/government partner adapters, DPIA/retention/privacy controls, national register expansion, human fact-checking, legal review, multi-user authentication, migrations, external audit anchoring, TLS, robust monitoring, secure storage and third-party penetration testing.

## v0.6 Documentary Beneficiary and Payment Validation

See [PROVENANCE_V0.6.md](PROVENANCE_V0.6.md). Adds source-located CORDIS participants, exactly scoped identifiers, reviewer-gated identity matching, independently attested payment continuity, guarded official-court PDF capture, and evidence-linked project JSON/PDF dossiers. Grants and awards are never relabeled as bank payments. Research validation does not determine legal liability.

## v0.13 — multilingual evidence intelligence

See [EVIDENCE_INTELLIGENCE_V013.md](EVIDENCE_INTELLIGENCE_V013.md). Source-anchored EN/ES/PT/DE/FR/RU/UK proposals, human review, semantic-disagreement leads, an optional *disabled-by-default loopback model*, synthetic regression metrics and real-original parsing smoke. Do not treat candidate statements as established facts. Independent real-world accuracy evaluation is not yet completed.
