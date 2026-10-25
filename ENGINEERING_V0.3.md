# EVIDENCE-X v0.3 — Engineering status & operator runbook

**Implemented and local-test-verified; not deployed to the public internet and not legally certified.**
Data-source schemas were researched against official documentation on 25 October 2026.
Live provider calls from the build environment FAILED with DNS `ConnectError`; this is
**not** evidence of a provider outage. Run `python tools/probe_sources.py` on an internet-connected host.
Never report empty results when provider connection fails.

## 1. Setup and operations

    cp .env.example .env
    python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"
    docker compose up --build -d

Protect `.env` as a secret. Configure POSTGRES_PASSWORD, EVIDENCE_X_API_KEY
(32+ random characters), EVIDENCE_X_EVIDENCE_KEY (Fernet), EVIDENCE_X_KEY_ROLES_JSON.
Compose exposes the API only on localhost port 8018; reverse proxy TLS + SSO/network
segmentation must be added separately for any multi-user deployment. The worker
reads the official public APIs at configured intervals. Production operator must
monitor rate limits and legal terms, configure independent offsite backups,
provision persistent encrypted volumes and manage disaster recovery.

PostgreSQL uses `alembic upgrade head` via an init container; SQLite is available
for development. We did not have a PostgreSQL server in the isolated builder and
therefore have NOT executed real PostgreSQL integration tests. The generated
Alembic baseline migration has been tested against a fresh SQLite instance.
For an existing v0.2 database, do not run the baseline migration against
existing tables: back up, verify its complete schema, apply additive v0.3
changes via a reviewed custom migration, then `alembic stamp head` **only after**
the actual schema matches. Do not delete or auto-recreate existing evidence.

`EVIDENCE_X_KEY_ROLES_JSON` maps SHA256(token) -> {actor,role}.
Roles: viewer / investigator / reviewer / admin. Legacy EVIDENCE_X_API_KEY is
an admin key; it must be confined to operators. Do not reuse that key in a browser
shared between analysts. The middleware checks roles on older API routes too.
All legacy source bytes are readable until migrated; to encrypt old SQLite or
PostgreSQL rows, make a database backup, stop app/worker, configure encryption key,
then run `python tools/encrypt_existing.py`. Set
`EVIDENCE_X_REJECT_LEGACY_PLAINTEXT=1` when done. Losing the key destroys access.
Fernet protects bytes stored in DB, not all metadata, RAM, DB audit logs or backups.

## 2. Data-source status and legal source limitations

- GLEIF: exact LEI (already in v0.1); corporate legal identity, not ownership proof.
- TED: published procurement notice; not evidence of paid financial transfer.
- Funding & Tenders SEDIA: public search and PIC organisation profiles; outputs are
  opportunities, projects and profiles, not bank payment receipts.
- CORDIS: official downloadable Horizon bulk data. v0.3 now imports a bounded,
  schema-validated subset of project and participation records and proposes links
  by shared official project identifiers. PDF disclosures remain separate.
  CORDIS Data Extraction REST API requires a registered API key; bulk ZIP is
  used separately and must respect download limits.
- Spain: BORME daily **index** API is an official open-data endpoint and is
  available at `POST /v3/registry/es/borme/{YYYY-MM-DD}` for read-from-upstream
  and capture-in-database. The index is NOT the legally authentic signed PDF,
  which must be obtained and verified independently.
- Portugal: official permanent certificates require a certificate access code
  and the portal provides no independently verified public bulk API in our survey.
  `POST /v3/registry/filings` supports controlled PDF/XML/JSON/text submission,
  explicitly marked `user_supplied_unverified`, even when the reference URL is official.
  A designated reviewer can record a **manual** official-registry check, but
  that does not cryptographically authenticate the uploaded file.
- Germany: Handelsregister/Unternehmensregister available via official web portals,
  but the research did not confirm unrestricted public registry API. Official
  extracts can be submitted for the same manual-review workflow. Never bypass
  login, anti-bot or access restrictions. Registration court/ID verification is
  required; a bare HRB number alone is NOT globally unique.

## 3. Identifier reconciliation and provenance

`POST /v3/records` adds a source-linked project/contract/award/participant record.
`POST /v3/records/{id}/suggest-links` queues: (1) exact national/company identifier,
(2) matching CORDIS project-ref across projects and participation disclosures,
(3) fuzzy name-only suggestions for review. Distinct records are never destructively
merged. `/v3/record-links/{id}/review` requires reviewer role and cites source.
Published research on a matched grant and contract is NOT a bank-money trail;
actual payments require authentic transaction records plus common transaction IDs.

`GET /v3/graph/combined` combines documented entity relationships, typed financial
records, and record candidates. Open browser http://127.0.0.1:8018 and select
**Load interactive research graph**; zoom, pan, filter and click items to inspect IDs.
The graph uses locally bundled SVG/JavaScript, no external CDN.

## 4. Attestation and timestamps

`POST /v3/dossiers/{entity_id}/attested.zip` requires reviewer rights and a
configured private Ed25519 signing key. It produces a nested canonical research
packet, detached signature assertion and optionally an RFC3161 TSA response.
Generate signing secret on a controlled operator device, store outside GitHub,
set base64 key in `EVIDENCE_X_SIGNING_PRIVATE_KEY`. Independently pin the public
key ID -> public key in `EVIDENCE_X_TRUSTED_SIGNERS_JSON`. NEVER accept the public
key bundled alongside a signature as evidence of identity.

For time-stamping set `EVIDENCE_X_TSA_URL` to a known HTTPS TSA,
`EVIDENCE_X_TSA_ALLOWED_HOSTS` to its exact host and
`EVIDENCE_X_TSA_TRUST_CHAIN` to independent PEM trust anchors. The implementation
creates an RFC3161 request via OpenSSL and verifies nonce/imprint/certificate
chain via OpenSSL; if any check fails, signing fails closed. TSA participation
and qualification have not been tested on real production provider, and verified
cryptographic TSA response is NOT equivalent to a qualified eIDAS timestamp.
Operator must use the EU Trusted Lists / DSS and counsel to determine qualification.

Offline packet verification (never trust embedded signer key):

    EVIDENCE_X_TRUSTED_SIGNERS_JSON='{...}' python tools/verify_attested.py attested.zip

## 5. Security/admissibility caveats

- Research evidence is not a criminal verdict; people and companies may contest
  sources. Name matches are candidate leads, not legal identity determinations.
- PDF/ZIP integrity checks do not authenticate the original publisher or show that
  an uploaded document is authentic. Preserve original byte streams and date.
- Ed25519 is a conventional detached signature; cannot be described as a
  *qualified electronic signature*. Independent signer identity and key custody
  remain essential. RFC3161 timestamping is optional, not deployed by default.
- Store only lawful, necessary information. GDPR legal basis, DPIA, data minimisation,
  retention limits, correction process and data-subject access are deployment tasks.
- PostgreSQL migration review, TLS gateway, SSO, secret manager, backups, penetration
  testing, origin integrity, access audit reviews and production monitoring
  must be completed before institutional use.
- Sensitive relations (family, beneficial ownership, alleged conflicts) should be
  human-confirmed and proportionate, not algorithmically presumed.

## 6. Source documentation

https://www.boe.es/datosabiertos/api/api.php?lang=es
https://registo.justica.gov.pt/Empresas/Consultar-Certidao-Permanente
https://www.handelsregister.de/
https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/support/apis
https://cordis.europa.eu/about/dataextractions-api
https://cordis.europa.eu/projects
https://docs.ted.europa.eu/api/latest/search.html
https://ec.europa.eu/digital-building-blocks/sites/spaces/DIGITAL/pages/467109107/Digital+Signature+Service+-+DSS
