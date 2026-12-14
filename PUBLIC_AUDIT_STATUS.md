# EVIDENCE-X Public Audit Readiness

**Status: NOT READY — audit framework and documentation are being prepared.**

Copyright 2026 Vadym Tsinderhoz.

## Baseline

- Repository: `Vados992/EVIDENCE-X-`
- Default branch: `main`
- Baseline commit: `a33505685b23b7ad7c357438e7ca859b345301b0`
- Baseline version reported by project documentation: `v0.17`
- Branch inventory observed on 14 December 2026: 22 public branches.
- License file was absent on the baseline commit. Apache License 2.0 is proposed in this audit-preparation branch; it is not effective for the default branch until merged.

## Gate results

| Gate | Current evidence | Status |
|---|---|---|
| Secret scan of all commits, tags and branches | Initial Gitleaks Action run inspected in logs scanned only the latest commit (`--log-opts=-1`), so it is not accepted as a history audit. The workflow was corrected to run Gitleaks 8.24.3 with `--log-opts=--all` after a full-depth checkout; the corrected run must complete successfully on the final PR head. | IN PROGRESS |
| Git history review | Default-branch API returned 93 commits. Commit metadata repeatedly exposes the author's email address. Historical file contents have not been comprehensively scanned. | PARTIAL |
| Public branch review | 22 branch names enumerated. All branch trees and file contents have not been exhaustively inspected. | BLOCKED |
| Privacy and confidential-data review | Selected public documentation and source-ledger material inspected; no complete file-by-file or artifact review completed. | BLOCKED |
| License | Apache-2.0 license text is proposed in this branch. Third-party materials and data rights still require inventory. | PARTIAL |
| Developer/security documentation | SECURITY, CONTRIBUTING, CODE_OF_CONDUCT and release policy are proposed in this branch. | PARTIAL |
| Fixed version | Baseline commit SHA recorded. No release tag or signed release is asserted. | PARTIAL |
| Reproducible tests | CI workflow definitions inspected. No current CI run result for the baseline commit was returned by the connected status endpoint. Historical validation is dated 25 October 2026. | PARTIAL |
| Feature maturity | Historical documentation identifies limitations; a full module-by-module current-state verification is outstanding. | PARTIAL |

## Scanner implementation note

The first Gitleaks Action run was reviewed at log level. Although all branches were fetched, the action invoked Gitleaks with `--log-opts=-1` and scanned only one commit. That result is deliberately excluded from the history-audit evidence. The workflow was changed to invoke the pinned Gitleaks CLI directly with `--log-opts=--all`. The first full-ref scan examined 135 commits and reported three findings: two documented `YOUR_EVIDENCE_X_API_KEY` placeholders in README curl examples and one `SYNTHETIC-INVOICE-001` benchmark scope label. These are non-credential placeholders; exact fingerprints only are allowlisted in `.gitleaks.toml`. A clean rerun on the final PR head is still required to close this gate.

## Privacy finding

The default-branch commit metadata contains the author's email address `zubilomolotok15@gmail.com` across the observed history. This may be an intentional public commit identity, but it is personal contact information. The repository owner should decide whether to:
1. retain it as an intentional public identity;
2. use GitHub's noreply address for future commits; and
3. rewrite public Git history only if the exposure is unintended and after evaluating forks, clones, tags, signatures, and existing references.

A history rewrite does not guarantee removal from third-party clones, caches, forks, or previously downloaded archives. Do not rewrite history automatically.

## Required closure evidence

This status may be changed to READY only after all of the following are attached or recorded:

1. A full-history secret scan using a maintained scanner (for example Gitleaks), with all branches and tags fetched; findings triaged; confirmed credentials revoked; and a scan receipt retained.
2. A file-level privacy review of every public branch, tag, GitHub Release, Actions artifact and repository-hosted evidence file.
3. A documented disposition for the exposed author email and any other personal data.
4. License and third-party material inventory, including dependency and dataset/source terms.
5. CI run on the exact candidate commit with all required jobs passing; skipped or blocked checks explained.
6. A module-by-module capability matrix linked to tests or independent review evidence.
7. A release tag created only after the above gates pass.

## Important

This document is an honest audit register, not a certificate, penetration-test report, legal opinion, or declaration that the repository is safe. Do not advertise EVIDENCE-X as PUBLIC AUDIT READY until every gate is closed.
