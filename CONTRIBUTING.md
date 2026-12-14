# Contributing to EVIDENCE-X

Copyright 2026 Vadym Tsinderhoz.

## Before opening an issue

- Search existing issues and discussions.
- Do not include personal data, confidential documents, credentials, or non-public evidence.
- Describe the expected behavior, actual behavior, environment, and reproducible steps.
- For security vulnerabilities, follow [SECURITY.md](SECURITY.md), not a public issue.

## Pull requests

1. Fork the repository and create a focused branch.
2. Explain the problem and the proposed change.
3. Add or update tests for behavior changes.
4. Update documentation and the changelog where relevant.
5. Run the local checks below.
6. Disclose new dependencies, external services, data collection, network access, and migration effects.
7. Mark incomplete or experimental work explicitly.

## Local verification

Use Python 3.12 and follow [docs/SELF_HOSTING.md](docs/SELF_HOSTING.md) for the supported Compose test environment.

```bash
python -m pip install -r requirements.txt
python -m compileall -q app tools
python -m pytest -q
docker compose config --quiet
```

The PostgreSQL integration and external-provider jobs run in GitHub Actions. A local SQLite pass is not a substitute for PostgreSQL integration. Live provider probes may be blocked or unavailable; report the actual result and do not convert an unavailable source into a successful verification.

## Evidence and research integrity

- Preserve original source identifiers, retrieval dates, URLs, hashes, and review state.
- Never describe a search lead, fuzzy match, graph path, model output, or hash as proof of truth, payment, ownership, causation, wrongdoing, or legal liability.
- Do not remove contradictory evidence or silently upgrade an unreviewed claim.
- Keep source capture, extraction, inference, and human review separate.
- Use synthetic fixtures for tests. Do not commit real personal data or confidential case material.

## Contribution terms

By intentionally submitting a contribution for inclusion, you agree that it is submitted under Apache License 2.0, unless a separate written agreement says otherwise. You retain copyright in your contribution. Do not submit material you do not have the right to license.

The project owner may request provenance, authorship, dependency-license, and test evidence before accepting a contribution.
