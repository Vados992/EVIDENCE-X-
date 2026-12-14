# Security Policy

Copyright 2026 Vadym Tsinderhoz.

## Supported versions

Security fixes are currently accepted for the latest version on the `main` branch. No version is represented as production-certified.

## Reporting a vulnerability

Do not publish exploitable vulnerability details, credentials, personal data, or proof-of-concept payloads in public issues or pull requests.

Use GitHub's private vulnerability reporting feature for this repository, if enabled. If it is unavailable, contact the repository owner through the private contact channel shown on the GitHub profile. Include:
- affected commit, tag, or component;
- impact and prerequisites;
- minimal reproduction steps;
- suggested mitigation, if known.

Allow reasonable time for investigation and coordinated disclosure. Do not access, modify, or retain data that is not yours.

## Secret exposure

If a credential may have been exposed:
1. revoke or rotate it at the issuing service immediately;
2. inspect relevant access logs;
3. remove it from active files;
4. assess Git history, tags, branches, Actions logs and artifacts;
5. coordinate any history rewrite only after preserving an incident record.

Deleting a secret from the current file does not invalidate a previously exposed credential.

## Scope and limitations

A clean automated scan is not a security certification. Reporters should distinguish confirmed vulnerabilities from speculative concerns. Do not submit personal or confidential third-party data as test material.
