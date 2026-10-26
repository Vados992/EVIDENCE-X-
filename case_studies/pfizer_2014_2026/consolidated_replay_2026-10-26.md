# EVIDENCE-X Pfizer 2014–2026 — consolidated replay (26 Oct 2026)

**Case ID:** `EVX-PFE-2014-2026-001`  
**Scope:** archived documents and a previously produced 2014–2026 research ledger; executed locally against a fresh isolated EVIDENCE-X SQLite database (not the user's Windows installation).

## Measured ingestion

- 30 substantive research claims, each `under_review`; 46 bibliographic URL records (URL metadata is NOT original document bytes).
- 14 original-byte captures from previously prepared consolidated archive; all 14 passed byte-for-byte SHA-256 comparison to prior manifest and file-format parsing. **Capture integrity does not authenticate issuer claims or determine legal facts.**
- 62 encrypted EVIDENCE-X Source rows: 14 document copies + 46 URL metadata entries + 2 supplied secondary research documents.
- 9 research graph assertions remain `reported`, never upgraded to reviewed corporate ownership or unlawful payments.
- 3 exact URL-path/domain matches between the older 46-entry bibliography and the newly imported 14-document archive. Other originals may be relevant alternative sources but were not falsely claimed as the same URL.
- 3 source-reported legal identifier records: Pfizer Inc LEI `765LHXWGK1KXCLTFYQ30`, Pfizer Portugal LEI `549300ELHX0L8QFQA488`, Pfizer Inc SEC CIK `0000078003`. The registry documents do not themselves establish a corporate ownership chain.
- Financial ledger actual payments: **0**; verified payment continuity links: **0**. Status `NO_DOCUMENTED_PAYMENT_CONTINUITY` does NOT mean no actual money transfers ever occurred.

## Integrity and testing

- Native EVIDENCE-X packet integrity: **PASS**. SHA-256 `2e844c84317e4e90e6c1d13e0bbfed1787a61cc41517d4f1a7471d66e1631d0f`.
- Hash-chain audit: **PASS**.
- Tampering experiment: modifying a single evidence file without updating the manifest was rejected: **PASS**.
- 70 selected local regression tests passed; collecting the **entire** local suite failed because the local source tree lacks `tools.probe_official_v4` referenced by a test. Do not report a full CI pass.
- The encrypted staging DB was removed after dossier export and the random encryption key was not committed.

## Still missing

Full SEC 10-K/10-Q archive across the time period; original DOJ 2016/2018 web document bytes (HHS-OIG alternatives exist); full text of General Court judgment T-36/23 (a press release exists); national vaccine order/invoice/payment vouchers; reviewed beneficial ownership and independently verified Pfizer→Orgenesis or official-person payment paths.

**Decision:** TECHNICAL INGESTION AND INTEGRITY CHECK COMPLETED; SUBSTANTIVE DOCUMENT AUTHENTICATION AND LEGAL/FINANCIAL CLAIM VALIDATION INCOMPLETE.

The portable complete evidence ZIP and Russian PDF validation report are available as conversation files. Only this high-level receipt is committed to GitHub; no unsigned bank document or personal allegation has been invented or upgraded.
