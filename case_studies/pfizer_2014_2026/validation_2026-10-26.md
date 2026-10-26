# EVIDENCE-X — Pfizer desk-review replay, 26 October 2026

Case: `EVX-PFE-2014-2026-001`  
Time scope: 2014-01-01 through 2026-10-26  
Status: **LOCAL REPLAY SUCCESSFUL; EXTERNAL PRIMARY SOURCE AUTHENTICATION NOT COMPLETED**

## Execution and evidence distinction

An isolated local execution of the EVIDENCE-X components archived the previously prepared Pfizer source ledger (JSON) and report (PDF) as **user-supplied research files**. It did **not** fetch the underlying SEC, DOJ, EU court or other originals because outbound network access was unavailable. The 46 external hyperlinks are preserved as citation *metadata records*, not as 46 fetched documents. No source reference was silently promoted to authenticated evidence.

- 30 substantive research claims imported; all remain `under_review`, with assessment `no_verified_origin_support` in this isolated run.
- 46 citation metadata records indexed. Five had no specific claim citation and were attached to an explicitly administrative bibliography-index claim.
- 9 graph relations imported as `reported`, **not reviewed**. No legal identity matches or beneficial ownership were confirmed through primary registry evidence in this run.
- 0 independently archived original external source documents.
- 0 attested banking transfers; 0 reviewed payment-continuity links.
- Financial tracing outcome: `NO_DOCUMENTED_PAYMENT_CONTINUITY`. This is **not** a conclusion that no transfers occurred.

## Integrity results

- EVIDENCE-X audit hash chain: **PASS**.
- Research evidence packet and all file hashes: **PASS**.
- Independent tamper test (modified payload against unchanged manifest): **PASS** — detected mismatch.
- Encrypted local storage: **48/48** imported Source rows stored with EVIDENCE-X encryption marker; staging database has not been deployed on the user's workstation.
- Core regression checks run in the isolated local environment: **36 passed**.

Research ledger input SHA-256:
`70a26e204d27ab4448d0735954e71b0bb6db28d382e1d2b24a872421274f1186`

Standalone research PDF input SHA-256:
`31dd1d734cc3c540f2cee65d5fabc0923b84e3da670ee64e230857d342937ecb`

EVIDENCE-X replay packet SHA-256:
`06c58f46acf2f72f000513f5658dff1cb6b1a86d94cb09e606f11a8f86be930d`

JSON evidence snapshot SHA-256:
`c51c060e213461244e46a930af64fe102335d965315845bae23829e202c6559f`

**Reproducibility caution:** the PDF embedded in the earlier research package has a different hash from the latest standalone research PDF. The latter was used for this replay; no tampering conclusion is inferred from the difference.

## Scope and next review gates

This is verification of **ingestion and integrity**, not determination of the factual truth of all 30 historical claims. Obtain each original official document by a lawful channel, preserve unaltered bytes and retrieval metadata, authenticate issuer/document identity, establish company identifiers, and obtain real payment vouchers or bank records where legally accessible. Only then conduct independent legal and financial review or upgrade evidence status.

In particular, the material does **not** establish a Pfizer → Orgenesis ownership path or a Pfizer → official/relative personal payment chain.

The full machine-readable receipt and the generated dossier ZIP/PDF were made available in the conversation as separate artifacts; those files are not reproduced in this source-control commit.