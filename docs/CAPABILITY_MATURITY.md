# Capability Maturity Matrix

Copyright 2026 Vadym Tsinderhoz.

This matrix describes the evidence available in the repository as of the audit-preparation baseline. It is not a substitute for a fresh test run on the release candidate.

| Capability | Current maturity | Evidence / boundary |
|---|---|---|
| Original-source byte capture and SHA-256 inventory | PARTIALLY VERIFIED | Unit and historical PostgreSQL integration tests exist. A digest establishes byte consistency, not source authenticity or truth. |
| Encrypted evidence storage | PARTIALLY VERIFIED | Fernet encryption and PostgreSQL round-trip tests are present. Key custody, rotation, backup and recovery remain operator responsibilities. |
| ZIP research-packet integrity verification | PARTIALLY VERIFIED | Offline manifest and tamper-detection tests exist. Does not certify chain of custody or legal admissibility. |
| Local audit hash chain | PARTIALLY VERIFIED | Verification endpoint and tests exist. Database administrators can alter local storage; no external WORM anchor or trusted timestamp is claimed. |
| Official-source connectors | PARTIALLY VERIFIED | Selected endpoint probes were recorded in October 2026. Coverage, provider availability, schema stability and completeness vary by source. |
| Entity matching and relationship proposals | EXPERIMENTAL | Candidate generation is not proof of identity, beneficial ownership, control, or affiliation. Human review is required. |
| Financial-record paths | EXPERIMENTAL | Typed records distinguish awards, contract values, budgets and actual payments. A graph path does not trace the same money without transaction-level linkage. |
| Evidence Intelligence extraction and disagreement candidates | EXPERIMENTAL | Human-gated workflow and synthetic evaluation fixtures exist. Independent real-world accuracy is not established. |
| Scheduled v0.17 discovery worker | EXPERIMENTAL | Implementation and targeted tests exist. Production reliability, monitoring, scheduling under failure, and source coverage are not independently validated. |
| Multi-user access control / institutional identity | NOT PRODUCTION READY | No production SSO, comprehensive multi-user RBAC, or institutional access governance is claimed. |
| Trusted signing and external timestamping | NOT VALIDATED | No independently managed production signing-key service or RFC 3161 trusted timestamping deployment is established. |
| GDPR operational controls / DPIA / retention workflow | NOT VALIDATED | No completed production DPIA or complete data-subject-rights and retention control-plane assessment is included. |
| Production deployment, backup and disaster recovery | NOT PRODUCTION READY | A controlled self-hosting guide exists; production deployment and a witnessed restore exercise are not evidenced. |

## Rules for status changes

A status may be raised only when a specific test, independent review, or operational record supports the exact claim. Record the test identifier, commit SHA, environment, date, result, and limitations. A green unit test does not upgrade a broad capability to VERIFIED.
