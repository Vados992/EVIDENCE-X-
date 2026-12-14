"""EVIDENCE-X v0.17: persistent, scheduled discovery of official-source records."""
from __future__ import annotations
import hashlib, json
from datetime import timedelta, timezone
from typing import Any
from urllib.parse import urljoin, urlsplit
from defusedxml import ElementTree as SafeET
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from .connectors import official_document, ted_search
from .db import Base, Source, now, uid
from .evidence import ALLOWED_DOCUMENT_HOSTS, append_audit, capture, validate_url
from .official_v2 import fetch_official, funding_tenders_search

PROVIDERS = {"ted", "funding_tenders", "official_feed", "direct_document"}
MAX_FEED_BYTES = 3_000_000
MAX_FEED_ITEMS = 30

class DiscoveryCampaignV17(Base):
    __tablename__ = "discovery_campaigns_v17"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    query: Mapped[str | None] = mapped_column(Text)
    target_url: Mapped[str | None] = mapped_column(Text)
    jurisdiction: Mapped[str] = mapped_column(String(24), nullable=False, default="EU")
    interval_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[Any] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    last_run_at: Mapped[Any | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[Any] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (Index("discovery_campaign_due_v17", "enabled", "next_run_at"),)

class DiscoveryRunV17(Base):
    __tablename__ = "discovery_runs_v17"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("discovery_campaigns_v17.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="running")
    discovered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    captured_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    started_at: Mapped[Any] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    completed_at: Mapped[Any | None] = mapped_column(DateTime(timezone=True))

class DiscoveryHitV17(Base):
    __tablename__ = "discovery_hits_v17"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("discovery_campaigns_v17.id"), nullable=False)
    run_id: Mapped[str] = mapped_column(ForeignKey("discovery_runs_v17.id"), nullable=False)
    external_ref: Mapped[str] = mapped_column(String(500), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    canonical_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[str | None] = mapped_column(String(80))
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.id"))
    state: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[Any] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (UniqueConstraint("campaign_id", "external_ref", name="uq_discovery_hit_campaign_ref_v17"),
                      Index("discovery_hit_run_v17", "run_id"))

def create_campaign(db: Session, *, name: str, provider: str, query: str | None = None,
                    target_url: str | None = None, jurisdiction: str = "EU",
                    interval_hours: int = 24) -> DiscoveryCampaignV17:
    if provider not in PROVIDERS:
        raise ValueError("Unsupported discovery provider")
    if not 2 <= len(name.strip()) <= 200 or not 2 <= len(jurisdiction.strip()) <= 24:
        raise ValueError("Invalid campaign name or jurisdiction")
    if not 6 <= interval_hours <= 720:
        raise ValueError("Polling interval must be between 6 and 720 hours")
    if provider in {"ted", "funding_tenders"}:
        if not isinstance(query, str) or not 4 <= len(query.strip()) <= 250:
            raise ValueError("Search providers require a 4–250 character query")
        if target_url:
            raise ValueError("Search campaigns cannot include target_url")
    elif provider == "official_feed":
        if not target_url:
            raise ValueError("Official feed campaigns require target_url")
        if query and not 3 <= len(query.strip()) <= 250:
            raise ValueError("Feed keyword filter must contain 3–250 characters")
        validate_url(target_url)
        if urlsplit(target_url).hostname not in ALLOWED_DOCUMENT_HOSTS:
            raise ValueError("Target host is outside the vetted official-source allowlist")
    else:
        if query or not target_url:
            raise ValueError("Direct-document campaigns require target_url and no query")
        validate_url(target_url)
        if urlsplit(target_url).hostname not in ALLOWED_DOCUMENT_HOSTS:
            raise ValueError("Target host is outside the vetted official-source allowlist")
    row = DiscoveryCampaignV17(name=name.strip(), provider=provider, query=query.strip() if query else None,
        target_url=target_url, jurisdiction=jurisdiction.strip().upper(), interval_hours=interval_hours,
        enabled=True, next_run_at=now())
    db.add(row); db.flush()
    append_audit(db, "create_discovery_campaign_v17", {"campaign_id": row.id, "provider": provider,
        "jurisdiction": row.jurisdiction, "query_sha256": hashlib.sha256((query or "").encode()).hexdigest(),
        "target_url": target_url})
    return row

def seed_vaccine_campaigns(db: Session) -> dict:
    seeds = [
        ("TED EU COVID-19 vaccine procurement", "ted", "COVID-19 vaccine", None, "EU"),
        ("TED vaccine purchase agreements", "ted", "vaccine purchase agreement", None, "EU"),
        ("TED pandemic vaccine supply", "ted", "pandemic vaccine supply", None, "EU"),
        ("TED vaccine delivery contracts", "ted", "COVID vaccine delivery", None, "EU"),
        ("EU Funding vaccine procurement", "funding_tenders", "COVID-19 vaccine procurement", None, "EU"),
        ("EU Funding vaccine development", "funding_tenders", "COVID-19 vaccine development", None, "EU"),
        ("German Bundestag health feed", "official_feed", "COVID|Corona|Impfstoff|Impfung|Pandemie",
         "https://www.bundestag.de/static/appdata/includes/rss/gesundheit.rss", "DE"),
        ("French Senate health feed", "official_feed", "COVID|vaccin|vaccination|pandémie|coronavirus",
         "https://www.senat.fr/themes/rss/therss20.rss", "FR"),
        ("French Senate EU feed", "official_feed", "COVID|vaccin|vaccination|pandémie|coronavirus",
         "https://www.senat.fr/themes/rss/therss8.rss", "FR"),
        ("French Senate reports feed", "official_feed", "COVID|vaccin|vaccination|pandémie|coronavirus",
         "https://www.senat.fr/rss/rapports.rss", "FR"),
    ]
    created, existing = [], []
    for name, provider, query, target_url, jurisdiction in seeds:
        condition = (DiscoveryCampaignV17.provider == provider,
                     DiscoveryCampaignV17.jurisdiction == jurisdiction)
        if provider in {"ted", "funding_tenders"}:
            condition += (DiscoveryCampaignV17.query == query,)
        else:
            condition += (DiscoveryCampaignV17.target_url == target_url,)
        row = db.scalar(select(DiscoveryCampaignV17).where(*condition))
        if row:
            existing.append(row.id)
        else:
            row = create_campaign(db, name=name, provider=provider, query=query,
                target_url=target_url, jurisdiction=jurisdiction, interval_hours=24)
            created.append(row.id)
    return {"created": created, "existing": existing,
            "note": "Search/feed hits are discovery leads. Feeds cover current publications, not complete historical archives."}

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()

def parse_feed(raw: bytes, feed_url: str) -> list[dict[str, str | None]]:
    if not raw or len(raw) > MAX_FEED_BYTES:
        raise ValueError("Feed is empty or exceeds the 3 MB limit")
    try: root = SafeET.fromstring(raw)
    except Exception as exc: raise ValueError("Feed is not safe, well-formed RSS/Atom XML") from exc
    entries = []
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}: continue
        fields: dict[str, str] = {}; link = None
        for child in list(node):
            key = _local(child.tag)
            if key == "link":
                href, rel = child.attrib.get("href"), child.attrib.get("rel", "alternate")
                if href and rel in ("alternate", ""): link = href
                elif child.text and child.text.strip(): link = child.text.strip()
            elif child.text and child.text.strip() and key in {"title","pubdate","published","updated","id","guid","description","summary"}:
                fields[key] = child.text.strip()
        if not link: continue
        absolute = urljoin(feed_url, link)
        try: validate_url(absolute)
        except ValueError: continue
        entries.append({"url": absolute, "title": fields.get("title", absolute)[:500],
            "summary": fields.get("description") or fields.get("summary") or "",
            "published_at": fields.get("pubdate") or fields.get("published") or fields.get("updated"),
            "external_ref": fields.get("id") or fields.get("guid") or absolute})
        if len(entries) >= MAX_FEED_ITEMS: break
    return entries

def _mark_reference_source(db: Session, source_id: str) -> None:
    source = db.get(Source, source_id)
    if source is not None and source.source_status != "reference_only":
        source.source_status = "reference_only"
        append_audit(db, "classify_search_snapshot_reference_only_v17", {
            "source_id": source_id,
            "reason": "Search response is a discovery lead, not the underlying original document.",
        })


def _insert_hit(db: Session, campaign: DiscoveryCampaignV17, run: DiscoveryRunV17, *,
                external_ref: str, title: str, canonical_url: str | None,
                published_at: str | None, source_id: str | None, state: str) -> bool:
    ref = external_ref[:500]
    old = db.scalar(select(DiscoveryHitV17).where(
        DiscoveryHitV17.campaign_id == campaign.id, DiscoveryHitV17.external_ref == ref))
    if old:
        old.run_id, old.title, old.canonical_url = run.id, title[:500], canonical_url
        old.published_at, old.source_id, old.state = published_at, source_id, state
        return False
    db.add(DiscoveryHitV17(campaign_id=campaign.id, run_id=run.id, external_ref=ref,
        title=title[:500], canonical_url=canonical_url, published_at=published_at,
        source_id=source_id, state=state))
    return True

async def _run_feed(db: Session, campaign: DiscoveryCampaignV17, run: DiscoveryRunV17) -> dict:
    raw, effective, media = await fetch_official(campaign.target_url, limit=MAX_FEED_BYTES)
    feed_source = capture(db, "official_feed", f"{campaign.id}:{hashlib.sha256(raw).hexdigest()}",
        effective, raw, media or "application/xml", status="reference_only")
    all_items = parse_feed(raw, effective)
    terms = [term.strip().casefold() for term in (campaign.query or "").split("|") if term.strip()]
    items = [item for item in all_items if not terms or any(
        term in (str(item.get("title") or "") + " " + str(item.get("summary") or "")).casefold()
        for term in terms)]
    filtered_out = len(all_items) - len(items)
    captured, skipped, errors = 0, filtered_out, []
    for item in items:
        try:
            result = await official_document(db, item["url"],
                "feed:" + hashlib.sha256(item["url"].encode()).hexdigest()[:40],
                provider="official_feed_document")
            is_new = _insert_hit(db, campaign, run, external_ref=item["external_ref"],
                title=item["title"], canonical_url=item["url"], published_at=item["published_at"],
                source_id=result["source_id"], state="official_document_captured")
            captured += 1
            if not is_new: skipped += 1
        except Exception as exc:
            skipped += 1
            errors.append({"item": hashlib.sha256(item["url"].encode()).hexdigest()[:16],
                           "error_type": type(exc).__name__})
    return {"discovered": len(items), "captured": captured, "skipped": skipped,
            "filtered_out": filtered_out, "feed_source_id": feed_source.id, "errors": errors}

async def run_campaign(db: Session, campaign_id: str) -> dict:
    campaign = db.scalar(select(DiscoveryCampaignV17).where(
        DiscoveryCampaignV17.id == campaign_id).with_for_update())
    if campaign is None: raise ValueError("Unknown discovery campaign")
    run = DiscoveryRunV17(campaign_id=campaign.id, status="running")
    db.add(run); db.flush()
    errors: list[dict[str, str]] = []; warnings: list[dict[str, str]] = []
    discovered = captured = skipped = 0
    try:
        if campaign.provider == "ted":
            result = await ted_search(db, campaign.query or "", limit=50)
            source_id = result["source_id"]
            _mark_reference_source(db, source_id)
            for item in result.get("notices", []):
                if not isinstance(item, dict): continue
                ref = str(item.get("publication-number") or item.get("publicationNumber") or item.get("notice-id") or "")
                if not ref: continue
                title_value = item.get("notice-title") or item.get("title") or "TED procurement notice"
                title = title_value if isinstance(title_value, str) else json.dumps(title_value, ensure_ascii=False)
                is_new = _insert_hit(db, campaign, run, external_ref="ted:" + ref, title=title,
                    canonical_url=None, published_at=str(item.get("publication-date") or "") or None,
                    source_id=source_id, state="search_result_lead_not_original_notice")
                discovered += 1
                if not is_new: skipped += 1
            warnings.append({"code":"SEARCH_RESPONSE_IS_LEAD",
                "message":"TED search JSON is preserved; notice originals have not been downloaded."})
        elif campaign.provider == "funding_tenders":
            result = await funding_tenders_search(db, campaign.query or "")
            source_id = result["source_id"]
            _mark_reference_source(db, source_id)
            ref = "fts:" + hashlib.sha256((campaign.query or "").encode()).hexdigest()
            is_new = _insert_hit(db, campaign, run, external_ref=ref,
                title="Funding & Tenders search: " + (campaign.query or ""), canonical_url=None,
                published_at=None, source_id=source_id, state="search_response_lead_not_award_or_payment")
            discovered, skipped = 1, 0 if is_new else 1
            warnings.append({"code":"SEARCH_RESPONSE_IS_LEAD",
                "message":"Funding search response is not proof of award or payment."})
        elif campaign.provider == "official_feed":
            result = await _run_feed(db, campaign, run)
            discovered, captured, skipped = result["discovered"], result["captured"], result["skipped"]
            errors.extend(result["errors"])
        elif campaign.provider == "direct_document":
            result = await official_document(db, campaign.target_url or "",
                "direct:" + hashlib.sha256((campaign.target_url or "").encode()).hexdigest()[:40],
                provider="official_direct_document")
            _insert_hit(db, campaign, run, external_ref=result["source_id"], title=campaign.name,
                canonical_url=campaign.target_url, published_at=None, source_id=result["source_id"],
                state="official_document_captured")
            discovered = captured = 1
        else: raise ValueError("Unsupported provider")
        run.status = "partial" if errors and captured else ("blocked" if errors and not captured else "completed")
    except Exception as exc:
        db.rollback()
        campaign = db.get(DiscoveryCampaignV17, campaign_id)
        run = DiscoveryRunV17(campaign_id=campaign_id, status="failed",
            errors_json=json.dumps([{"error_type":type(exc).__name__}], separators=(",",":")),
            summary_json="{}")
        db.add(run); db.flush()
        campaign.last_run_at = now()
        campaign.next_run_at = now() + timedelta(hours=campaign.interval_hours)
        append_audit(db, "discovery_campaign_failed_v17", {"campaign_id":campaign_id,
            "run_id":run.id, "error_type":type(exc).__name__})
        db.commit()
        return {"run_id":run.id,"status":"failed","error_type":type(exc).__name__}
    campaign.last_run_at = now()
    campaign.next_run_at = now() + timedelta(hours=campaign.interval_hours)
    run.discovered_count, run.captured_count, run.skipped_count = discovered, captured, skipped
    run.errors_json = json.dumps(errors, ensure_ascii=False, separators=(",",":"))
    run.summary_json = json.dumps({"provider":campaign.provider,"jurisdiction":campaign.jurisdiction,
        "warnings":warnings}, ensure_ascii=False, separators=(",",":"))
    run.completed_at = now()
    append_audit(db, "discovery_campaign_completed_v17", {"campaign_id":campaign.id,
        "run_id":run.id,"status":run.status,"discovered":discovered,"captured":captured,"skipped":skipped})
    db.flush()
    if discovered == 0:
        warnings.append({"code":"ZERO_RESULTS_NOT_PROOF_OF_ABSENCE",
            "message":"No items were returned by this run; this does not establish that no relevant records exist."})
        run.summary_json = json.dumps({"provider":campaign.provider,"jurisdiction":campaign.jurisdiction,
            "warnings":warnings}, ensure_ascii=False, separators=(",",":"))
    return {"run_id":run.id,"status":run.status,"discovered":discovered,"captured":captured,
        "skipped":skipped,"warnings":warnings,"errors":errors}

async def run_due_campaigns(db: Session, *, limit: int = 10) -> list[dict]:
    if not 1 <= limit <= 50: raise ValueError("Worker batch limit must be 1–50")
    current = now()
    rows = db.scalars(select(DiscoveryCampaignV17).where(
        DiscoveryCampaignV17.enabled.is_(True),
        DiscoveryCampaignV17.next_run_at <= current
    ).order_by(DiscoveryCampaignV17.next_run_at).limit(limit).with_for_update(skip_locked=True)).all()
    due = [row.id for row in rows]
    results = []
    for campaign_id in due:
        results.append(await run_campaign(db, campaign_id))
        db.commit()
    return results

def list_campaigns(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(DiscoveryCampaignV17).order_by(DiscoveryCampaignV17.created_at.desc())).all()
    return [{"id":x.id,"name":x.name,"provider":x.provider,"query":x.query,"target_url":x.target_url,
        "jurisdiction":x.jurisdiction,"interval_hours":x.interval_hours,"enabled":x.enabled,
        "next_run_at":x.next_run_at.isoformat(),"last_run_at":x.last_run_at.isoformat() if x.last_run_at else None}
        for x in rows]
