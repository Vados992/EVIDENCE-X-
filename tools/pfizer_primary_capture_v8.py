"""EVIDENCE-X v0.8.0: permitted HTTPS capture of selected first-party documents.

Legal / scientific caveats:
- TLS verification and first-party host + content checks establish traceable provenance,
  NOT court-certified authenticity or judicial admissibility.
- Source capture does not validate every factual assertion within the document.
- These documents do NOT establish unlawful payments to named officials.
- HTTP 403, CAPTCHA, 429 and redirect to unknown hosts become BLOCKED entries,
  never substitute text or inferred originals.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import ssl
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

ALLOWED_HOSTS = {
    "www.sec.gov", "data.sec.gov", "www.justice.gov", "commission.europa.eu",
    "op.europa.eu", "curia.europa.eu", "www.ombudsman.europa.eu", "api.gleif.org",
}
MAX_BYTES = 9_500_000  # SEC 10-K ~5MB, bound individual source sizes
MAX_REDIRECTS = 3
USER_AGENT = "EvidenceX-Research/0.8 (public-interest-document-validation; admin: repo issue tracker)"
BAD_MARKERS = (b"verify you are human", b"verify that you are human", b"captcha", b"access denied",
               b"please enable javascript and cookies", b"checking your browser")

@dataclass(frozen=True)
class Spec:
    id: str
    category: str
    url: str
    media: str  # html | json | pdf
    markers: tuple[str, ...]
    notes: str

SOURCES = (
    Spec("sec_pfizer_2014_10k", "SEC", "https://www.sec.gov/Archives/edgar/data/78003/000007800315000014/pfe-12312014x10kshell.htm", "html", ("PFIZER INC", "2014"), "2014 Form 10-K. Issuer identity and historical reporting."),
    Spec("sec_pfizer_2025_10k", "SEC", "https://www.sec.gov/Archives/edgar/data/78003/000007800326000026/pfe-20251231.htm", "html", ("PFIZER INC", "2025"), "2025 Form 10-K. Filing is issuer-supplied, published by SEC."),
    Spec("sec_pfizer_2025_ex21", "SEC", "https://www.sec.gov/Archives/edgar/data/78003/000007800326000026/pfe-exh21x12312025x10k.htm", "html", ("PFIZER",), "2025 10-K Exhibit 21. Subsidiary list; not complete beneficial-ownership proof."),
    Spec("sec_pfizer_submissions", "SEC", "https://data.sec.gov/submissions/CIK0000078003.json", "json", ("78003", "Pfizer"), "SEC issuer filing metadata; not financial transfer evidence."),
    Spec("doj_wyeth_pfizer_2016", "DOJ", "https://www.justice.gov/archives/opa/pr/wyeth-and-pfizer-agree-pay-7846-million-resolve-lawsuit-alleging-wyeth-underpaid-drug-rebates", "html", ("Wyeth", "784.6"), "2016 civil claims settlement; alleged Wyeth conduct predates acquisition."),
    Spec("doj_pfizer_2018", "DOJ", "https://www.justice.gov/archives/opa/pr/drug-maker-pfizer-agrees-pay-2385-million-resolve-false-claims-act-liability-paying-kickbacks", "html", ("Pfizer", "23.85"), "2018 civil settlement; no determination of liability."),
    Spec("doj_biohaven_2025", "DOJ", "https://www.justice.gov/opa/pr/pfizer-agrees-pay-nearly-60m-resolve-false-claims-allegations-relating-improper-physician", "html", ("Biohaven", "Pfizer"), "2025 civil settlement concerning pre-acquisition period; no liability determination."),
    Spec("eu_commission_biontech_pfizer_apa", "EU Commission", "https://commission.europa.eu/system/files/2021-03/redacted_advance_purchase_agreement_biontech-pfizer_0.pdf", "pdf", (), "Redacted first EC advance purchase agreement, not proof of individual payments."),
    Spec("eu_auditors_19_2022", "ECA", "https://op.europa.eu/webpub/eca/special-reports/covid19-vaccines-19-2022/en/index.html", "html", ("EU COVID-19 vaccine procurement", "Pfizer"), "Independent European Court of Auditors report, not a criminal conviction."),
    Spec("eu_court_t36_23_press", "EU Court", "https://curia.europa.eu/site/upload/docs/application/pdf/2025-05/cp250060en.pdf", "pdf", (), "Court-issued press release summarizing judgment, NOT the judgment itself."),
    Spec("eu_ombudsman_2022_decision", "EU Ombudsman", "https://www.ombudsman.europa.eu/en/decision/en/158295", "html", ("1316/2021/MIG", "Commission"), "Institutional maladministration decision, not corruption judgment."),
    Spec("eu_ombudsman_2022_decision_pdf", "EU Ombudsman", "https://www.ombudsman.europa.eu/export-pdf/en/158295", "pdf", (), "Original PDF of Ombudsman 2022 decision, NOT court judgment."),
    Spec("gleif_pfizer_inc", "GLEIF", "https://api.gleif.org/api/v1/lei-records/765LHXWGK1KXCLTFYQ30", "json", ("765LHXWGK1KXCLTFYQ30", "PFIZER"), "Exact legal-entity identity; not ultimate beneficial ownership."),
    Spec("gleif_pfizer_portugal", "GLEIF", "https://api.gleif.org/api/v1/lei-records/549300ELHX0L8QFQA488", "json", ("549300ELHX0L8QFQA488", "PFIZER"), "Exact Portugal legal-entity identity; parent relationships separately require proof."),
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha(raw: bytes):
    return hashlib.sha256(raw).hexdigest()


def allowed_url(url):
    parts = urlparse(url)
    return (parts.scheme == "https" and parts.hostname in ALLOWED_HOSTS and
            not parts.username and not parts.password and parts.port in (None, 443))


def fetch(spec: Spec, session: requests.Session):
    """Retrieve without forwarding auth headers or following unapproved redirects."""
    url = spec.url
    for redirects in range(MAX_REDIRECTS + 1):
        if not allowed_url(url):
            raise ValueError("Non-approved TLS/host/redirect")
        with session.get(url, headers={"User-Agent": USER_AGENT,
                                        "Accept": "application/pdf" if spec.media == "pdf" else
                                                  "application/json" if spec.media == "json" else "text/html"},
                         allow_redirects=False, stream=True, timeout=(12, 40), verify=True) as resp:
            if resp.status_code in {301, 302, 303, 307, 308}:
                if redirects >= MAX_REDIRECTS:
                    raise ValueError("Excessive redirects")
                from urllib.parse import urljoin
                redirect = urljoin(url, resp.headers.get("Location", ""))
                if not allowed_url(redirect):
                    raise ValueError("External/untrusted redirect")
                url = redirect
                continue
            if resp.status_code != 200:
                raise ValueError("Official provider returned HTTP " + str(resp.status_code))
            buf = bytearray()
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                buf.extend(chunk)
                if len(buf) > MAX_BYTES:
                    raise ValueError("Official response exceeds per-source byte limit")
            raw = bytes(buf)
            if len(raw) < 150:
                raise ValueError("Too short for original evidence")
            low = raw[:max(10_000, min(150_000, len(raw)))].lower()
            if any(m in low for m in BAD_MARKERS):
                raise ValueError("Access gate or CAPTCHA, no document captured")
            content_type = resp.headers.get("Content-Type", "").split(";")[0].lower().strip()
            if spec.media == "pdf":
                if not raw.startswith(b"%PDF-") or content_type not in {"application/pdf", "application/octet-stream"}:
                    raise ValueError("Document is not an official PDF response")
                identity = "format_only; document identity requires manual review"
            elif spec.media == "json":
                if content_type not in {"application/json", "application/vnd.api+json", "text/json"}:
                    raise ValueError("Non-JSON media type")
                obj = json.loads(raw)
                if spec.id.startswith("gleif_"):
                    data = obj.get("data")
                    lei = spec.url.rsplit("/", 1)[-1]
                    if not isinstance(data, dict) or data.get("id") != lei:
                        raise ValueError("GLEIF LEI document identity mismatch")
                    name = ((data.get("attributes") or {}).get("entity") or {}).get("legalName") or {}
                    if "PFIZER" not in name.get("name", "").upper():
                        raise ValueError("GLEIF legal-name identity mismatch")
                if spec.id == "sec_pfizer_submissions":
                    try:
                        if int(str(obj.get("cik", ""))) != 78003:
                            raise ValueError("SEC issuer CIK mismatch")
                    except (TypeError, ValueError) as exc:
                        raise ValueError("SEC issuer CIK mismatch") from exc
                identity = "structured_id_validated"
            else:
                if content_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
                    raise ValueError("Unexpected non-HTML media type")
                low_all = raw.lower()
                if not all(marker.lower().encode("utf-8") in low_all for marker in spec.markers):
                    raise ValueError("Official HTML document identity markers absent")
                identity = "issuer_content_markers_validated"
            return raw, {"effective_url": url, "http_status": resp.status_code,
                         "content_type": content_type, "http_date": resp.headers.get("Date"),
                         "last_modified": resp.headers.get("Last-Modified"),
                         "etag": resp.headers.get("ETag"), "redirects": redirects,
                         "tls_verification": "requests.verify=True; system CA", "identity_check": identity}
    raise AssertionError("Unreachable")


def run_capture(directory: Path, session=None, specs=SOURCES):
    directory.mkdir(parents=True, exist_ok=True)
    session = session or requests.Session()
    observations = []
    contents = {}
    for spec in specs:
        ext = {"html": ".html", "pdf": ".pdf", "json": ".json"}[spec.media]
        path = f"originals/{spec.id}{ext}"
        try:
            raw, details = fetch(spec, session)
            contents[path] = raw
            result = {"id": spec.id, "category": spec.category, "requested_url": spec.url,
                      "status": "captured_unreviewed", "stored_path": path,
                      "sha256": sha(raw), "bytes": len(raw), "notes": spec.notes, **details}
        except (requests.RequestException, ValueError, json.JSONDecodeError) as exc:
            result = {"id": spec.id, "category": spec.category, "requested_url": spec.url,
                      "status": "not_captured", "reason": str(exc)[:250], "notes": spec.notes}
        observations.append(result)
        print(f"{spec.id}: {result['status']}",flush=True)
    report = {
        "schema": "evidence-x-pfizer-primaries-v0.8",
        "captured_utc": utc_now(),
        "case_id": "EVX-PFE-2014-2026-001",
        "source_status": "captured_unreviewed_not_authenticated_for_court",
        "host_allowlist": sorted(ALLOWED_HOSTS),
        "sources_expected": len(specs),
        "sources_captured": len(contents),
        "sources_blocked_or_unavailable": len(specs) - len(contents),
        "observations": observations,
        "limitations": [
            "TLS + first-party host + source identity markers + SHA-256 establish reproducible collection, not qualified eIDAS authenticity.",
            "A provider's webpage may change; preservation dates and raw bytes matter.",
            "SEC filings are issuer reports submitted to SEC, not independently audited corporate ownership certifications.",
            "EU court press release is NOT full judgment; no bank transfers are proven by these documents.",
            "No claims about unlawful payments to politicians or relatives can be derived from this capture alone.",
        ],
    }
    receipt = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True).encode()
    contents["capture-receipt.json"] = receipt
    bundle = directory / "pfizer-first-party-originals.zip"
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, raw in sorted(contents.items()):
            z.writestr(name, raw)
    (directory / "capture-receipt.json").write_bytes(receipt)
    print(f"CAPTURE_SUMMARY={json.dumps({'captured':len(contents)-1,'total':len(specs),'zip_sha256':sha(bundle.read_bytes())})}",flush=True)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="validation/pfizer-primary-live")
    args = parser.parse_args()
    run_capture(Path(args.output))

if __name__ == "__main__":
    main()
