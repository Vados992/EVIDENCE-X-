# EVIDENCE-X — Pfizer primary document capture v0.8

**Research cutoff:** 2026-10-26. Intended research scope: 2014–2026.

- Source selection: SEC 2014/2025 Forms 10-K and subsidiaries exhibit, SEC issuer submissions, DOJ 2016/2018/2025 announcements, European Commission's redacted 2020 APA with Pfizer/BioNTech, European Court of Auditors Special Report 19/2022, Court of Justice (CURIA) T-36/23 **press release** (not judgment), European Ombudsman 2022 institutional decision, GLEIF legal entity record for Pfizer Inc and Portugal entity.
- First-party HTTPS host allowlist, system certificate verification, strict bounded streaming, explicit redirect host validation, content-type/identity tests, CAPTCHA/blocked classification.
- Each downloaded unmodified source saved with SHA-256, source URL, effective URL, HTTP status, content type, HTTP date, ETag and retrieval timestamp.
- Each unavailable source marked `not_captured` with its reason. No synthetic document substituted.
- Independent verifier re-opens archived original bytes, checks manifest and filename inventory, SHA-256, document type, available identity markers and domain restrictions. This does **not** amount to independent court-certified authentication or legal admissibility.
- Institutional press releases, procurement agreements, SEC filings, and corporate registry records have different probative values. A granted budget, signed contract or court ruling on disclosure **is not** a bank transfer or corruption finding.
- Sensitive records and credentials should not be placed into a publicly accessible code repository; GitHub Actions artifacts are stored in **private** repository, with retention of 90 days. For archival persistence move validated originals to encrypted, access-controlled evidence vault with two independent backups.
- Human legal review and individually cited source-to-claim reconciliation are required before any `under_review` claim may be promoted. This release deliberately does not do that.

Run: `python -m tools.pfizer_primary_capture_v8 --output validation/pfizer-first-party-2026-10-26`, then `python -m tools.verify_pfizer_v8 <zip> --output <json>`. CI executes a read-only live version. Operator must inspect actual receipts: green CI means the collector and verifier ran, **not** all sources were captured.

**v0.8.1 hardening:** SEC CIK comparison normalizes leading zeros; European Ombudsman PDF is included as an alternate first-party document; independent verifier checks first two PDF pages for canonical case/contract markers using pypdf. Do not treat an institution-issued press release as a court judgment.

## EVIDENCE-X-native inventory replay

Use `python -m tools.import_pfizer_evidence_v8 --bundle <originals.zip> --db-url sqlite:////absolute/path/to/isolated_new_test.sqlite --output <dir>` with `EVIDENCE_X_EVIDENCE_KEY` and `EVIDENCE_X_REQUIRE_ENCRYPTION=1`. Never point this staging command at a live investigative DB. The importer requires an independently verified ZIP, registers all SQLAlchemy models, preserves original bytes in an encrypted staging database, attaches each original as **context only**, then exports and verifies an EVIDENCE-X-native ZIP. All claims remain `under_review`. The provided artifacts do not include the staging DB or a decryption key.
