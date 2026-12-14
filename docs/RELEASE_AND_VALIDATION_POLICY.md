# Release and Validation Policy

Copyright 2026 Vadym Tsinderhoz.

## Version identity

The current review baseline is the `main` branch commit:

```text
a33505685b23b7ad7c357438e7ca859b345301b0
```

This is a source-control baseline, not a signed release, security certification, or production approval. Do not create a release tag until the security, privacy, licensing, and test gates in [PUBLIC_AUDIT_STATUS.md](../PUBLIC_AUDIT_STATUS.md) have passed.

Every release candidate must record:
- exact commit SHA;
- Python and PostgreSQL versions;
- dependency lock or fully resolved dependency inventory;
- CI run URL and job results;
- test counts and skipped tests;
- provider probes and unavailable sources;
- known limitations and migration/rollback notes.

## Validation labels

| Label | Meaning |
|---|---|
| VERIFIED | The exact behavior passed a named, reproducible test or independent review. |
| PARTIALLY VERIFIED | Only the explicitly described subset passed. |
| EXPERIMENTAL | Implemented but not sufficiently validated for dependable use. |
| NOT VALIDATED | No adequate verification evidence is recorded. |
| BLOCKED | Verification could not be completed because a dependency, provider, or environment was unavailable. |
| NOT PRODUCTION READY | Required operational, privacy, security, or governance controls are incomplete. |

A test passing does not prove a broader property than the test actually covers. In particular, hashing verifies byte consistency against a known digest; it does not prove source authenticity, truth, publication time, legal admissibility, or chain-of-custody acceptance.

## Reproducible checks

The baseline CI currently defines:
- Python compile check;
- pytest suite;
- Docker Compose configuration validation;
- SQLite migration check;
- PostgreSQL 16 integration test;
- read-only external provider probes;
- a live primary-document capture attempt.

Provider unavailability must be recorded as BLOCKED or PARTIALLY VERIFIED, never as a successful capture. See [validation/RESULTS_2026-10-25.md](../validation/RESULTS_2026-10-25.md) for the dated historical result; it is not evidence that the December 2026 baseline passed the same jobs.

## Feature maturity

Feature maturity must be recorded per module in the README or a maintained capability matrix. The implementation status must not be inferred from a version number, merged pull request, passing unit test, or green CI badge alone.
