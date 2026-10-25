"""Official-source adapters. Only identified records create entities or edges."""
import csv
import hashlib
import io
import json
import re
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session
from sqlalchemy import select

from .db import RegistryIdentifier

from .evidence import capture, encode, upsert_lei, validate_url, append_audit

GLEIF_URL = "https://api.gleif.org/api/v1"
TED_URL = "https://api.ted.europa.eu/v3/notices/search"
USER_AGENT = "EVIDENCE-X/0.2.1 (public-interest research; rate-limited client)"


class UpstreamError(Exception):
    pass


async def download_json(url: str, params=None, method="GET", body=None, transport=None):
    validate_url(url)
    async with httpx.AsyncClient(timeout=25, follow_redirects=False, headers={"User-Agent": USER_AGENT}, transport=transport) as client:
        try:
            if method == "POST":
                resp = await client.post(url, json=body)
            else:
                resp = await client.get(url, params=params)
            resp.raise_for_status()
            if len(resp.content) > 5_000_000:
                raise UpstreamError("Upstream response exceeds 5 MB")
            content = resp.json()
            if not isinstance(content, dict):
                raise UpstreamError("Unexpected JSON response")
            return content, resp.content, str(resp.request.url)
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError(f"Official source unavailable or invalid: {type(exc).__name__}: {str(exc)[:180]}") from exc


async def gleif_candidates(query: str, transport=None):
    if not 2 <= len(query.strip()) <= 150:
        raise ValueError("Search term must be 2–150 characters")
    result, _, _ = await download_json(f"{GLEIF_URL}/lei-records", params={"filter[fulltext]": query.strip(), "page[size]": "15"}, transport=transport)
    candidates = []
    for obj in result.get("data", []):
        a = obj.get("attributes", {})
        entity = a.get("entity", {})
        candidates.append({"lei": obj.get("id"), "legal_name": (entity.get("legalName") or {}).get("name"),
                           "country": (entity.get("legalAddress") or {}).get("country"),
                           "record_status": (a.get("registration") or {}).get("status")})
    return {"candidates": candidates, "warning": "Name search is discovery only. Names must never be silently merged."}


async def gleif_import(db: Session, lei: str, transport=None):
    if not re.fullmatch(r"[A-Z0-9]{20}", lei):
        raise ValueError("LEI must have 20 uppercase alphanumeric characters")
    url = f"{GLEIF_URL}/lei-records/{lei}"
    body, raw, effective = await download_json(url, transport=transport)
    obj = body.get("data")
    if not isinstance(obj, dict) or obj.get("id") != lei:
        raise UpstreamError("Identifier mismatch in GLEIF response")
    attributes = obj.get("attributes", {})
    ent = attributes.get("entity", {})
    name = (ent.get("legalName") or {}).get("name")
    if not name:
        raise UpstreamError("GLEIF record has no legal name")
    src = capture(db, "gleif", lei, effective, raw, "application/json")
    item = upsert_lei(db, lei, name, (ent.get("legalAddress") or {}).get("country"))
    # Crucial provenance: the source must be associated with the entity so it is
    # actually included in the dossier and in the exported independent ZIP.
    # An LEI is a legal-entity identifier, NOT proof of beneficial ownership.
    existing = db.scalars(select(RegistryIdentifier).where(
        RegistryIdentifier.namespace == 'LEI', RegistryIdentifier.value == lei)).first()
    if existing and existing.entity_id != item.id:
        raise UpstreamError('LEI identifier already belongs to a different entity')
    if not existing:
        identity = RegistryIdentifier(entity_id=item.id, namespace='LEI', value=lei,
            country=item.country or 'ZZ', source_id=src.id)
        db.add(identity)
        db.flush()
        append_audit(db, 'register_identifier', {'namespace': 'LEI', 'value': lei,
                     'entity': item.id, 'source_id': src.id})
    return {"entity_id": item.id, "name": item.name, "lei": lei, "source_id": src.id, "sha256": src.sha256,
            "warning": "Legal entity registration is not proof of beneficial ownership or misconduct."}


def _guard_ted(query: str):
    # Avoid malformed or abusive expert queries and excessive unrestricted searches.
    if not 4 <= len(query) <= 250 or any(ord(c) < 32 for c in query):
        raise ValueError("TED expert query must be 4–250 printable characters")
    if query.count('"') % 2:
        raise ValueError("Unbalanced quotes in TED query")
    return query


async def ted_search(db: Session, query: str, limit=20, transport=None):
    _guard_ted(query)
    limit = min(max(int(limit), 1), 50)
    fields = ["publication-number", "notice-title", "buyer-name", "publication-date", "notice-type"]
    payload = {"query": query, "fields": fields, "page": 1, "limit": limit, "scope": "ALL", "paginationMode": "PAGE_NUMBER"}
    data, raw, effective = await download_json(TED_URL, method="POST", body=payload, transport=transport)
    notices = data.get("notices")
    if not isinstance(notices, list):
        raise UpstreamError("TED response is missing notices array")
    # Store the original entire upstream response and query, not just a parsed snippet.
    src = capture(db, "ted", hashlib.sha256(encode(payload).encode()).hexdigest(), effective,
                  raw, "application/json")
    return {"source_id": src.id, "sha256": src.sha256, "total": data.get("totalNoticeCount"),
            "notices": notices[:limit], "warning": "Notices are procurement disclosures, not proof of payment, beneficial ownership, or wrongdoing."}


async def official_document(db: Session, url: str, external_id: str, provider="eu_document", transport=None):
    validate_url(url)
    if not external_id or len(external_id) > 150:
        raise ValueError("Document identifier is required and must be <= 150 chars")
    async with httpx.AsyncClient(timeout=30, follow_redirects=False, headers={"User-Agent": USER_AGENT}, transport=transport) as client:
        try:
            async with client.stream("GET", url) as r:
                r.raise_for_status()
                media = r.headers.get("content-type", "application/octet-stream").split(";")[0].lower()
                if media not in ("application/pdf", "application/json", "text/html", "text/plain", "application/xml", "text/xml"):
                    raise UpstreamError(f"Unsupported document format: {media}")
                buf = bytearray()
                async for part in r.aiter_bytes():
                    buf.extend(part)
                    if len(buf) > 8_000_000:
                        raise UpstreamError("Document exceeds 8 MB")
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Document fetch failed: {type(exc).__name__}: {str(exc)[:180]}") from exc
    src = capture(db, provider, external_id, url, bytes(buf), media)
    return {"source_id": src.id, "sha256": src.sha256, "size_bytes": len(buf), "media_type": media,
            "warning": "Downloaded bytes are preserved, but contents and interpretation require human validation."}


def import_csv(db: Session, raw: bytes, provider: str, reference_url: str, id_column: str, max_rows=500):
    """Import a bounded official-export subset supplied by a researcher; preserves raw bytes.

    Files supplied by users remain unverified, even if their purported origin is official.
    """
    validate_url(reference_url)
    if provider not in ("eu_fts", "cordis", "funding_tenders", "corporate_register", "other_official"):
        raise ValueError("Unsupported provider")
    if not raw or len(raw) > 8_000_000:
        raise ValueError("Empty or oversized CSV")
    if max_rows > 1000:
        raise ValueError("Maximum batch size is 1000 rows")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        if not reader.fieldnames or id_column not in reader.fieldnames:
            raise ValueError("CSV ID column not found")
        rows = []
        for i, row in enumerate(reader):
            if i >= max_rows:
                break
            rows.append(row)
    except UnicodeError as exc:
        raise ValueError("CSV must be UTF-8") from exc
    src = capture(db, provider, f"csv:{hashlib.sha256(raw).hexdigest()[:32]}", reference_url, raw, "text/csv", status="user_supplied_unverified")
    return {"source_id": src.id, "sha256": src.sha256, "rows_preview": rows,
            "status": "user_supplied_unverified", "warning": "The origin and authenticity of an uploaded file are NOT established by its URL."}
