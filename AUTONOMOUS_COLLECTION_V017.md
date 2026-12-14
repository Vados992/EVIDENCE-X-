# EVIDENCE-X v0.17 — scheduled official-source discovery

A persistent campaign scheduler for official public-source discovery. This is a bounded collector, not an unrestricted crawler or autonomous adjudicator.

Providers:
- TED: official public procurement search adapter. The raw query response is preserved. Individual notices are discovery leads, not mislabeled full originals.
- Funding & Tenders: official SEDIA search adapter. Raw response is preserved; search hits are not proof of award, invoice or payment.
- Official RSS/Atom: fetches a configured feed from the vetted HTTPS allowlist, preserves it as reference_only, parses up to 30 entries and downloads linked documents only from allowlisted hosts. Redirects are rejected.
- Direct official document: captures configured PDF/HTML/JSON/XML/text originals from allowlisted HTTPS hosts.

Start:
1. Configure .env from .env.example. Use PostgreSQL and a real Fernet key for a controlled installation.
2. Run docker compose up --build -d. The discovery-worker polls every 60 seconds and does nothing until campaigns exist.
3. Call POST /v17/discovery/campaigns/bootstrap-vaccine-case with an investigator/admin key to create six EU TED/SEDIA searches plus four filtered official feeds: German Bundestag health, French Senate health, EU and reports.
4. Add national official RSS/Atom feeds and direct documents through POST /v17/discovery/campaigns. Use jurisdiction labels PT, DE, FR or EU.
5. Inspect GET /v17/discovery/campaigns, /hits and /runs/{id}. Select captured primary originals for /v15 or /v16 review.


Seeded official feeds:
- Germany: Bundestag health RSS at https://www.bundestag.de/static/appdata/includes/rss/gesundheit.rss. Official feed catalogue: https://www.bundestag.de/services/rss/.
- France: Senate health RSS at https://www.senat.fr/themes/rss/therss20.rss, EU RSS at https://www.senat.fr/themes/rss/therss8.rss, and reports RSS at https://www.senat.fr/rss/rapports.rss. Official feed catalogue: https://www.senat.fr/flux-rss.html.
- Portugal: no feed is preconfigured in this increment; add a verified Tribunal de Contas or Assembleia da República source after confirming its current official endpoint.

Example request:
{
  "name": "Portuguese Court of Auditors feed",
  "provider": "official_feed",
  "target_url": "https://www.tribunaldecontas.pt/rss",
  "jurisdiction": "PT",
  "interval_hours": 24
}
The URL above is illustrative; verify the institution's current official feed URL before adding it.

Limits:
- Complete coverage of every EU/national portal is not claimed. Portugal and additional national feed endpoints must be verified before configuration. The seeded German/French feed URLs are sourced from the institutions' own RSS catalogues.
- TED and SEDIA search snapshots are discovery leads, not underlying contracts or payment documents. The Bundestag/Senate feeds are current-publication monitoring, not complete 2020–2023 historical archives.
- No anti-bot bypass, authentication circumvention, arbitrary crawling or non-public data collection.
- Image-only PDF pages retain the v0.16 low-text/OCR warning; this worker does not claim OCR.
- Search results, hashes and graph links do not establish motive, causation, payment, ownership, wrongdoing or legal liability.
- Public-source failures are logged as failed/blocked, not as absence of records.
