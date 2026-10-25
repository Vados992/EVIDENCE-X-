# Pilot case: EU vaccine procurement — public-record verification plan

**Status:** Investigative workflow template only. **No corruption finding. No automatic assumption of a connection between Orgenesis and Pfizer.** Do not create an edge from co-appearance in this case study.

## Official, date-identified anchor documents

1. European Court of Auditors, *Special Report 19/2022 — EU COVID-19 vaccine procurement*, especially paras 48–50.
   Official public text: https://op.europa.eu/webpub/eca/special-reports/covid19-vaccines-19-2022/en/index.html
   The ECA states that in March 2021 the Commission President conducted preliminary negotiations with Pfizer/BioNTech; for this contract the usual joint negotiating team was not involved at that phase. The auditors did not receive the requested details of those preliminary negotiations.
2. General Court (Grand Chamber), **T-36/23**, judgment **14 May 2025**, ECLI:EU:T:2025:483, CELEX:62023TJ0036.
   Official full text: https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62023TJ0036
   This was a dispute over access to documents and the Commission's explanations for non-possession of messages. It did **not** establish bribery, illegal payments, or the guilt of an individual.

## Step-by-step review protocol

A. Download the exact primary texts using `/ingest/document`; capture SHA-256 and retrieval date. An HTTP redirect, rate limit, robot rule or unexpected MIME type must be recorded as a failed retrieval rather than bypassed.
B. Independently read official texts; attach excerpts to separate factual claims with paragraph locators. Retain both supportive and contradictory passages. Label as `under_review` until qualified review is available.
C. Obtain public corporate identifiers for Pfizer/BioNTech and any **independently relevant** other legal entity; query GLEIF and verify each exact LEI before import. Names alone must not generate ownership/family connections.
D. Search procurement notices with precisely defined dates and query filters. Distinguish EU contracts disclosed via TED from pandemic procurement handled under other instruments; **absence from TED proves nothing** about the existence or non-existence of other contracts.
E. For EU funding investigate CORDIS project and organisational identifiers; for EU budget grants and payments investigate the appropriate EU FTS datasets. Do not conflate grant commitments, tenders, disbursements or company sales.
F. Check declarations of interests and public company filings as primary documents, with publication date and historical valid time. Do not profile non-public family members or infer wrongdoing from kinship.
G. Draw an edge only when a specific source directly attests to the precise relationship and relevant period. Mark `reported` until a reviewer validates. Missing records, uncertainty, alternative explanations, and conflicts must remain in the dossier.
H. For each allegation issue an outcome of `supported_by_specific_records`, `contradicted_by_specific_records`, `inconclusive`, or `not_in_scope`; do not invent a numeric corruption risk score.

**Legal review:** GDPR lawful basis, data minimisation, defamation, publication balancing, and the distinction between administrative transparency findings and criminal convictions are required before publishing a named-person dossier.
