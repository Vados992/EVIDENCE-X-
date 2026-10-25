# EVIDENCE-X v0.4.1 — original-LEI-provenance regression and GLEIF E2E

**Purpose:** Close a subtle evidence export bug: the original GLEIF HTTP record was stored but not linked to the LEI entity, so dossier ZIP exports could omit the original evidence file. This revision stores a `RegistryIdentifier(namespace='LEI')` with its source ID and checks that the original bytes exist inside the independently verified packet. It does **not** infer ownership, conflicts of interest or financial misconduct.

## Local no-network tests

`python -m pytest -q` includes a new test that captures a **synthetic** GLEIF-shaped record, imports it twice, validates idempotence, checks original source inclusion in the ZIP, and verifies the audit hash-chain. Green unit tests do not verify live source compatibility or PostgreSQL deployment.

## Operational GitHub runner

`.github/workflows/gleif-e2e.yml` provisions a real disposable PostgreSQL 16 database, runs `alembic upgrade head`, generates a unique temporary Fernet key, and executes:

1. `python -m tools.operational_v4 --mode fixture --out validation-results/gleif-fixture.json --packet validation-results/gleif-fixture-packet.zip`
2. `python -m tools.operational_v4 --mode live --out validation-results/gleif-live.json --packet validation-results/gleif-live-packet.zip`

The live step queries **the current official GLEIF API**, reads a genuine LEI from its own search response, downloads that exact legal-entity record, preserves the raw bytes encrypted in PostgreSQL, verifies SHA-256, generates JSON/PDF/source-byte ZIP, and verifies the packet manifest. Source content is not treated as independently certified, nor as evidence of money transfers. If live access fails, JSON explicitly records `failed`; the workflow **does not claim the live check succeeded merely because the job is green**.

The ZIP archive in CI is a restricted research artifact. Do not publish personally identifying evidence in open logs; use the retention policy in the workflow. No permanent database is deployed on the user's Windows device.

## Documentation and limits

- Provider: https://www.gleif.org/en/lei-data/gleif-api/
- Baseline v0.4 official ECA document validation: see `validation/RESULTS_2026-10-25.md`.
- Independent legal review, document certification and eIDAS qualified time-stamping remain out of scope.
