# v0.4 — Operational validation test harness (2026-10-25)

- PostgreSQL 16 real-service GitHub CI job for Alembic, authenticated encryption at rest, persisted claim/source round trip and verifiable research packets.
- Read-only official API response/schema probes with transparent error classification and CI JSON artifacts.
- Opt-in original-source primary-document capture workflow with explicit validation gates, hash preservation and reviewer-pending claim status.
- Distinct DB readiness endpoint `/health/ready` (not public production certification).
- Clear local-vs-remote limitations and executable operator protocol; no unverified legal, family or financial connections emitted.

# EVIDENCE-X change log

## v0.2.0 — 2026-10-25

- **Funding & Tenders (SEDIA):** API form-search and 9-digit PIC public profile ingestion, raw payload + hash retained.
- **CORDIS:** supported official monthly Horizon projects ZIP acquisition and filtered archive search, source bytes retained; opt-in bulk schedule.
- **National company registries:** French DINUM/SIREN open API (exact SIREN idempotent import); UK Companies House company-profile adapter (requires operator-supplied API key). Portugal/Spain/Germany remain controlled manual import until lawful access and stable APIs are established.
- **EU case-law:** direct EUR-Lex CELEX official document acquisition. InfoCuria broad search is not implemented; the official case-law metadata service/authorised access must be integrated separately.
- **Declarations:** official Commission machine-readable declarations ZIP acquisition, filtered CSV/XML/JSON archive search (not entity or beneficial-owner adjudication).
- **Resolution:** candidate matches go to a documented human review queue; accepted findings remain non-destructive; exact country-scoped national registry identifiers persist.
- **Finance:** typed sourced records distinguishing procurement awards, grant awards, contract values, budgets, actual payments and declared interests. Traversals are directed and explicitly cannot reconstruct identical cash units without transaction identifiers.
- **Claims:** contradictory evidence included and an explainable assessment derived from original source inventory, not unverifiable AI risk scores.
- **Dossiers:** JSON integrity manifest with its reproducible SHA-256, provenance, sources and review states; PDF research work product generated from same dataset. Audit is local application hash chain, not certified timestamp/signature.
- **Operations:** scheduled source-specific targets with bulk downloads disabled by default.
- **Tests:** deterministic mocked upstream and negative validation cases, no fabricated external API success.

### Open risks and unmet production requirements

1. External provider connectivity, redirects, rate limits, exact live response shapes and monthly ZIP layouts must be tested from an internet-connected host. Mocked tests are **not** live verification.
2. Dataset schemas vary; filtered archive matches are discovery results, not complete analysis or independently reviewed beneficiary/ownership declarations.
3. No broad national-registry network yet, no Portugal/Spain/Germany API connector, no licensed/authorised company UBO disclosure access, no bank transaction access.
4. No cryptographic RFC 3161 timestamping, trust-service digital signatures, append-only external WORM vault, formal chain-of-custody acceptance, legal opinion or judicial validation.
5. Local API key is not multi-user identity management; perform security review, PostgreSQL migration tests, RBAC, GDPR DPIA, access controls, monitoring and backup before external hosting.

## v0.2.1 — evidence packet and declaration formats

- Added `/v2/dossiers/{id}.zip` including original evidence, PDF, JSON, manifest and per-file SHA-256 hashes; offline `verify_packet` rejects tampered files.
- ZIP ingestion now scans `.xlsx` files in read-only mode with hard row/file limits, in addition to CSV/JSON/XML/TXT; no Excel formula execution.
- Updated documentation, compliance caveats and source-specific API endpoints.
- Added packet integrity, tampering and XLSX tests.
