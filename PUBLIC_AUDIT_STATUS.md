# EVIDENCE-X Public Audit Readiness

**Status: NOT READY — technical secret scanning and CI checks pass; privacy, licensing and release-governance gates remain open.**

Copyright 2026 Vadym Tsinderhoz.

## Baseline and candidate

- Repository: `Vados992/EVIDENCE-X-`
- Default branch: `main`
- Baseline commit: `a33505685b23b7ad7c357438e7ca859b345301b0`
- Documented implementation version: `v0.17`
- Audit-preparation branch: `chore/public-audit-readiness`
- Candidate commit at the latest completed scan: `99013bb397cd0d4850ff2f7c46314274bc453840`
- Original public branches: 22. Including this audit branch, 23 remote branch refs were fetched and scanned.
- Git tag refs: 0. GitHub Releases: none returned by the repository release endpoint.
- Apache License 2.0 is proposed in this branch; it is not effective on `main` until the pull request is merged.

## Gate results

| Gate | Evidence | Status |
|---|---|---|
| Full-history secret scan | Gitleaks 8.24.3 scanned 143 commits reachable from all 23 fetched branch refs and tag refs. Final report is empty after narrowly allowlisting three confirmed non-secret placeholders. | PASS |
| Git history / author metadata | Default branch contains 93 commits. The full-ref scan found no credentials, but one personal author email is exposed in commit metadata alongside a GitHub noreply identity. | PARTIAL |
| Public branch inventory | 23 branch-tip trees enumerated; 2,182 UTF-8 text blobs scanned; no binary/non-UTF-8 blobs were skipped; no tag refs. | PASS for automated inventory |
| Contact-pattern scan | 33 email-pattern matches were traced to URL-userinfo test cases repeated across branches. 64 phone-pattern matches resolve to the numeric case identifier `EVX-PFE-2014-2026-001` at five unique file/line locations. No actual contact email or phone number was identified in the scanned branch-tip text files. | PASS for these patterns; broader privacy review remains open |
| Contextual privacy / confidential-content review | Pattern scanning does not reliably identify names, postal addresses, identity documents, confidential narratives, or sensitive content embedded in images/PDFs. | BLOCKED |
| GitHub Actions artifacts | 755 artifacts were listed at the time of inventory. One recent evidence packet was structurally inspected; the full artifact collection has not been reviewed. | BLOCKED |
| License and third-party rights | Apache License 2.0 text is proposed. Dependency, source-document, dataset and third-party material rights inventory is not complete. | PARTIAL |
| Developer/security documentation | LICENSE, SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md, release policy and capability maturity matrix are included in the draft PR. | READY IN PR; not yet on main |
| Fixed version | Baseline SHA is recorded. No release tag or signed release is created. | PARTIAL |
| Reproducible tests | Unit, PostgreSQL 16 integration, Compose configuration, external-provider probe harness, live-case harness and clean-install Compose smoke passed on candidate `99013bb`. The live case itself remains `PARTIAL_SOURCE_COVERAGE`: one official source captured, one court source blocked by an anti-bot interstitial. | PASS for CI; live coverage PARTIAL |
| Feature maturity | Capability matrix separates partial, experimental, unvalidated and not-production-ready modules. Independent real-world accuracy and production certification are not established. | PARTIAL |

## Secret scan receipt

- Workflow: [Gitleaks full-ref scan](https://github.com/Vados992/EVIDENCE-X-/actions/runs/49294243092)
- Scanner: Gitleaks 8.24.3, pinned container version.
- Command scans all fetched refs with `--log-opts=--all`.
- Result: 143 commits scanned; 0 findings in the final report.
- The three initial findings were confirmed placeholders: two `YOUR_EVIDENCE_X_API_KEY` strings in README examples and `SYNTHETIC-INVOICE-001` in a synthetic benchmark. Only these exact strings are allowlisted in `.gitleaks.toml`.
- The first Gitleaks Action implementation scanned only the latest commit; it was rejected as insufficient and replaced with the full-history invocation above.

## Privacy findings and limits

The Git history exposes one personal author email in commit metadata. A second metadata identity is a GitHub noreply address. The personal address is masked in this document but remains visible in existing public Git objects.

The owner must decide whether to retain this public identity or undertake a carefully planned history rewrite. A rewrite cannot guarantee removal from forks, clones, caches, downloaded archives, or third-party mirrors. Do not rewrite history automatically. Future commits should use a GitHub noreply address if the personal address is not intended to be public.

The branch-tip contact-pattern scan examined 2,182 text blobs across all 23 fetched refs. The email-pattern matches were URL-userinfo test strings, not contact addresses. The phone-pattern matches were numeric case identifiers, not phone numbers. This does not constitute a complete privacy review: the scanner does not understand context, identify all classes of personal data, or inspect the 755 Actions artifacts. One recent evidence packet was inspected; it contained an ECA Special Report 19/2022 source capture and a research dossier with explicit review limitations. The rest of the artifact collection remains unreviewed.

## Reproducible test receipts

- [Main CI on candidate commit](https://github.com/Vados992/EVIDENCE-X-/actions/runs/49294243188): unit, PostgreSQL integration, provider probe harness and live-case harness all completed successfully.
- [Pull-request CI on candidate commit](https://github.com/Vados992/EVIDENCE-X-/actions/runs/49294255479): unit, PostgreSQL integration, provider probe harness and live-case harness completed successfully.
- [Clean-install Docker Compose smoke](https://github.com/Vados992/EVIDENCE-X-/actions/runs/49294255488): fresh stack build, API/authentication, PostgreSQL, campaign bootstrap and Discovery Worker execution passed.
- A successful provider-probe job means the probe harness ran and recorded outcomes; it does not mean every external source was reachable or every dataset was complete.
- The live case receipt reports one original source captured and verified, while the EU General Court T-36/23 source remained blocked. The case is not fully validated.

## Required closure evidence

The project may be labelled PUBLIC AUDIT READY only after:

1. The repository owner decides how to handle the exposed author email and future commit identity.
2. A human contextual review covers every public branch, repository-hosted evidence file, PDF/image, and all 755 Actions artifacts (including their retention and access settings).
3. A license and third-party rights inventory is completed for code, dependencies, datasets and captured source materials.
4. The owner approves and merges the Apache-2.0 license and governance documentation.
5. The release candidate is tagged and, where possible, signed only after the above gates are closed.
6. The capability matrix is reviewed against independent evidence for each claimed feature; experimental and production-incomplete components remain labelled accordingly.

## Important

This is an audit register, not a penetration-test report, legal opinion, certification, or guarantee that the repository contains no undiscovered personal or confidential information. Do not advertise EVIDENCE-X as PUBLIC AUDIT READY until every closure item is evidenced.
