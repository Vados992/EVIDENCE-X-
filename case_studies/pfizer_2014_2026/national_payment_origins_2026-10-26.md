# Pfizer / BioNTech — national original-source validation (26 Oct 2026)

Scope: supplemental public national audit/corporate/court sources for EVIDENCE-X 2014–2026.

**Live GitHub Actions:** https://github.com/Vados992/EVIDENCE-X-/actions/runs/40376557025

## Downloaded originals (4/7)

| Source | Size (bytes) | SHA-256 | Meaning |
| --- | ---: | --- | --- |
| Portugal Tribunal de Contas report 13/2023 (151 pages) | 5,209,190 | `2fbdd87c62b5867352053d929ad81750e70f3bc9520ad84750b9794e0ad0f5d8` | 38,037,199 Comirnaty doses ordered; €352.0 million vaccine *aggregate* net paid expenditure across makers as of March 2022, **not Pfizer-only paid amount** |
| Bundestag Drucksache 20/5883 (88 pages) | 1,837,610 | `e873832255630edcee58afd13d7d314c55dc9c28709630f693ce821da0e12c52` | 2021 €3,872m and 2022 €6,694m *all-manufacturer* national COVID vaccine procurement expenditure |
| Poland Ministry of Finance / KAS official notice (HTML) | 26,601 | `5b37888b61e7043db72a23fac1be0d75abfe527b473ea5ccb5549ca7111c0c32` | Officials' procurement decisions under investigation, not proof Pfizer guilt or settlement |
| Polish Ministry of Health court notice (HTML) | 29,113 | `94551fa9fb0af93961250e587eb8bd2438c12e3270511be777b11aa1137301df` | Describes first-instance nonfinal Pfizer Export claim judgment, not paid transfer |

Blocked:
- SEC 2025 Exhibit 21: HTTP **403**, issuer subsidiaries list remains officially discoverable via SEC index; raw bytes were **not** captured here.
- EUR-Lex full text of Case T-36/23 (PDF and HTML attempts): HTTP **202**, anti-bot interstitial. The official full judgment is published, but **no authentic judgment bytes were captured here**.

Original bytes were retained in GitHub Actions artifact `national-originals-verified-document-bundle` (30-day retention), with SHA-256 in `national-originals-capture-receipt`. The locally downloaded artifact was independently unpacked and **4/4 file hashes verified**. No document has been written into public source-control history.

### Payment evidence boundary

The Portuguese audit says invoices and related payment confirmations representing over 50% of total vaccine purchase expenditure were examined by auditors, but individual vouchers are not released in the PDF. The €352m total is across vaccine manufacturers. **Do not relabel it as Pfizer revenue, Pfizer bank receipts or any personal benefit**. The national payment chain remains `PFIZER_SPECIFIC_PAYMENT_NOT_DOCUMENTED`.

Access requests are drafted in the supporting research package for DGS/ACSS, the European Commission, Germany and Poland, but **none has been submitted**.

Tests: **5/5 new offline tests passed** and official capture CI jobs passed. Successful capture validates the stored bytes and source identity hints, not legal admissibility or source claims beyond the document's wording.

Code: `tools/national_originals_v11.py`; workflow: `.github/workflows/national-originals-v11.yml`.
