# EVIDENCE-X control case v0.7 — EQUALITY, 101080142 (audit experiment)

**Scope:** neutral proof-of-process exercise. This is **not** an investigation accusing any organisation of wrongdoing. The intent is to determine which links can actually be supported by primary-source bytes and which cannot.

## Controlled identity

- CORDIS Horizon Europe **EQUALITY**, grant agreement **101080142** (`https://cordis.europa.eu/project/id/101080142`).
- One participant: **AIRBUS DEFENCE AND SPACE GMBH**, DE; CORDIS currently reports a **net EU contribution of €202,000**. The contribution is **not** evidence that €202,000 was paid into a bank account. The project's overall EU contribution is €6,043,935. These figures are cited from the public CORDIS fact sheet, not hardcoded as database financial transactions.
- GLEIF: **LEI 529900OFZBZWJFOYDZ63**; company shown as registered under **HRB 107648, Amtsgericht München**, subject to live official GLEIF read and review. GLEIF is a primary *LEI registration* source but **not** the authenticated German Handelsregister company extract.

## Data collection

`python -m tools.control_case_v7 --output validation/control-case-v7`

Requirements: PostgreSQL staged database with Alembic `upgrade head`, environment variable `DATABASE_URL`, `EVIDENCE_X_EVIDENCE_KEY` (Fernet key) and `EVIDENCE_X_REQUIRE_ENCRYPTION=1`. The script refuses unencrypted live runs or a SQLite DSN.

The live workflow `.github/workflows/control-case-v7.yml` creates a **temporary PostgreSQL 16** instance, runs synthetic unit tests, reads the actual GLEIF LEI endpoint and the official CORDIS monthly structured ZIP, and attempts to preserve the CORDIS public project fact sheet. All original bytes that pass format/identity checks are captured encrypted with SHA-256 and audited; documentary ZIP contains PDF, JSON, primary-source bytes and a manifest. The repository **does not** commit original data and **never** stores live keys. GitHub Actions downloadable artifact expires after 14 days.

## Exactly what the evidence can and cannot establish

| Gate | Evidence required | Expected output |
| --- | --- | --- |
| Company identity in GLEIF | Exact official LEI ID, registered legal name and DE jurisdiction | `SOURCE_IDENTIFIED_UNREVIEWED` after byte capture |
| Project participation | Exact `projectID=101080142`, exact legal name, country DE, and source member+row | `SOURCE_IDENTIFIED_UNREVIEWED` after byte capture |
| CORDIS PIC–GLEIF LEI equivalence | Identical documented national registration identifier or reviewed official crosswalk | `REQUIRES_CROSS_REGISTRY_IDENTIFIER_OR_HUMAN_REVIEW` |
| EU subsidy | Official grant contribution field | `PUBLISHED_CONTRIBUTION_NOT_DISBURSEMENT` when present |
| *Disbursement* to organisation | Matched commitment/payment accounting entries for exact participant, subject to external validation | `NO_PRIMARY_PAYMENT_RECORD` without qualifying source |
| Subsequent money transfers | Authenticated account-level transfer IDs for each hop and legal access to sensitive records | `NO_DOCUMENTED_PAYMENT_CONTINUITY` |
| Ultimate beneficial owner | Separately authenticated and current ownership records | `NOT_REVIEWED` |

**FTS semantic warning.** European Commission FTS FAQ states (Q6, Q7, Q22): *commitment consumed amount* describes payments made **at project level**, while *beneficiary estimated consumed* is only an **estimate of a beneficiary's share** and may differ from actual receipts. The publicly available FTS amounts alone must not be used as independent confirmation of a specific company's bank payment. https://ec.europa.eu/budget/financial-transparency-system/faq.html

**Grant ≠ procurement:** This exercise examines a Horizon Europe grant, not a TED procurement contract. Full procurement award + vendor payment verification is a separate workstream; do not substitute one category for another.

## Integrity and legal constraints

- Real live receipts report actual successes and upstream failures; synthetic unit tests are separate.
- An API HTTP 200 or local SHA-256 hash is not independent source authentication or proof that an upstream claim is true.
- Do not infer family relationships, bribery, political misconduct, final beneficiaries, or confirmed bank payments from these records.
- No publication of allegations without human source authentication, GDPR compliance assessment and legal review.
- Governmental disclosure, court-ordered data and independent trusted timestamps are separate requirements for a legally presented dossier.
- The live CI runner is ephemeral; it is **not** a deployed Windows service.

## Review references

- [CORDIS Project EQUALITY 101080142](https://cordis.europa.eu/project/id/101080142)
- [GLEIF official LEI API record](https://api.gleif.org/api/v1/lei-records/529900OFZBZWJFOYDZ63)
- [GLEIF official API documentation](https://www.gleif.org/en/lei-data/gleif-api)
- [CORDIS open dataset](https://data.europa.eu/data/datasets/cordis-eu-research-projects-under-horizon-europe-2021-2027)
- [European Commission FTS FAQ](https://ec.europa.eu/budget/financial-transparency-system/faq.html)
