# Pfizer 2014–2026 — consolidated official-origin evidence capture (2026-10-26)

**Scope:** evidentiary source collection / integrity only, not an allegation or payment-tracing finding. The originating entities are US SEC (structured submissions), Pfizer investor relations, US DOJ (2025 Biohaven release), HHS-OIG (2016/2018 records), European Commission (published redacted Pfizer/BioNTech APA and information pages), EU Court (press release *not full judgment*), EU Ombudsman, European Court of Auditors and GLEIF.

- First-party source documents actually archived: **14 distinct byte streams**, after **2 byte-identical duplicates** were removed from two capture runs.
- Consolidated ZIP SHA-256: `55f8efc1a40564329f37b0cc1f7491fd69bf010cb3c234fb6ae21bddae49fe12`.
- ZIP `manifest.json`: for each original, SHA-256, byte size, source designation; `receipts/` contains unchanged, machine-readable GitHub runner receipts; `verify_manifest.py` verifies every saved byte independently. The archive was generated as a conversation artifact and **not committed to Git history**.
- Original collection runs: v0.8.1 [Actions workflow](https://github.com/Vados992/EVIDENCE-X-/actions/runs/40352918621); v0.9.1 [Actions workflow](https://github.com/Vados992/EVIDENCE-X-/actions/runs/40357157472).
- New capture implementation: merged [PR #13](https://github.com/Vados992/EVIDENCE-X-/pull/13) and [PR #14](https://github.com/Vados992/EVIDENCE-X-/pull/14).

## Substantive contents and exact scope

1. Pfizer 2025 **complete Form 10-K PDF on issuer-hosted s206.q4cdn.com**, **NOT bytes retrieved directly from SEC.gov**; first-party issuer copy.
2. Pfizer 2016 issuer-hosted **financial report/Exhibit 13**; **NOT the entire 2016 SEC 10-K**.
3. Official **HHS Office of Inspector General** civil settlement records, 2016 and 2018; neither is the originally targeted DOJ web response (government agency corroboration only).
4. SEC `CIK0000078003` structured issuer submissions JSON and prior 2025 DOJ settlement release.
5. Published redacted 2020 EU Pfizer/BioNTech advance purchase agreement PDF, European Commission public procurement information, ECA Special Report 19/2022, public EU vaccination payment guidelines.
6. Official EU Court **press release** re T-36/23, **not the full written judgment**, plus Ombudsman decision.
7. Pfizer US / Portuguese GLEIF LEI public records.

## Blocked or missing

- SEC.gov direct Form 10-K originals in tested requests (HTTP 403); the issuer-hosted full 2025 document is an alternative first-party source.
- DOJ.gov 2016 and 2018 original web pages failed content-identity validation in the automation; DOJ text is publicly indexed, while HHS-OIG original government records were successfully archived.
- Full EU General Court judgment T-36/23 was **not** captured; EUR-Lex returned HTTP 202, InfoCuria failed identity check. The court press release is not a substitute for the judicial act.
- Country-level member-state vaccine invoices, actual bank transfer confirmations, and vouchers of payment to Pfizer/BioNTech have **not** been obtained.
- The entire annual SEC 10-K collection 2014–2025 has **not** been archived.

**Financial inference boundary:** EU framework/purchase contract ≠ order ≠ delivery ≠ paid invoice ≠ beneficiary's bank receipt. The proper status remains `NO_DOCUMENTED_PAYMENT_CONTINUITY`; absence of records in this archive **does not prove no payments occurred**. Integrity hashes show only what was captured, not the truth, admissibility or liability of its contents.

## Controls

Official-origin allowlist, no CAPTCHA bypass or credential spoofing, bounded response size, per-source content type & identity assertions, preserved original bytes, per-file SHA-256, independent ZIP manifest verification. Human factual/legal review is still required.
