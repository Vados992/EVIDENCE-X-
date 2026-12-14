from __future__ import annotations
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.db import Base
from app.discovery_v17 import DiscoveryCampaignV17, DiscoveryHitV17, DiscoveryRunV17, create_campaign, parse_feed, run_campaign, run_due_campaigns, seed_vaccine_campaigns
from app.evidence import capture
from app.db import now
@pytest.fixture
def db():
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session: yield session
    engine.dispose()
def test_campaign_validation_and_vaccine_bootstrap_idempotent(db):
    with pytest.raises(ValueError): create_campaign(db,name="Bad",provider="unknown",query="vaccine")
    result=seed_vaccine_campaigns(db);assert len(result["created"])==10
    again=seed_vaccine_campaigns(db);assert len(again["created"])==0 and len(again["existing"])==10
    assert db.query(DiscoveryCampaignV17).count()==10
def test_campaign_rejects_non_allowlisted_urls(db):
    with pytest.raises(ValueError,match="allowlist"):
        create_campaign(db,name="Unsafe feed",provider="official_feed",target_url="https://example.com/feed.xml")
    with pytest.raises(ValueError):
        create_campaign(db,name="Too frequent",provider="ted",query="vaccine supply",interval_hours=1)
def test_parse_feed_accepts_official_links_and_drops_external_links():
    raw=b"""<?xml version="1.0"?><rss version="2.0"><channel>
    <item><title>Official report</title><link>https://www.eca.europa.eu/report.pdf</link><pubDate>2026-12-01</pubDate></item>
    <item><title>External tracker</title><link>https://example.com/report</link></item></channel></rss>"""
    items=parse_feed(raw,"https://www.eca.europa.eu/rss.xml")
    assert len(items)==1 and items[0]["title"]=="Official report"
@pytest.mark.asyncio
async def test_direct_document_campaign_preserves_original(monkeypatch,db):
    campaign=create_campaign(db,name="Official audit",provider="direct_document",target_url="https://www.eca.europa.eu/report.pdf")
    captured=capture(db,"official_direct_document","fixture",campaign.target_url,b"%PDF-1.4 fixture","application/pdf")
    async def fake_document(db,url,external_id,provider): return {"source_id":captured.id,"sha256":captured.sha256}
    monkeypatch.setattr("app.discovery_v17.official_document",fake_document)
    result=await run_campaign(db,campaign.id)
    assert result["status"]=="completed" and result["captured"]==1
    hit=db.scalar(select(DiscoveryHitV17).where(DiscoveryHitV17.campaign_id==campaign.id))
    assert hit is not None and hit.source_id==captured.id and hit.state=="official_document_captured"
    assert db.query(DiscoveryRunV17).count()==1


@pytest.mark.asyncio
async def test_ted_search_results_are_leads_not_primary_documents(monkeypatch, db):
    campaign = create_campaign(db, name="TED search", provider="ted", query="COVID-19 vaccine")
    source = capture(db, "ted", "query-snapshot", "https://api.ted.europa.eu/v3/notices/search",
                     b'{"notices":[]}', "application/json")
    async def fake_ted(db, query, limit):
        return {"source_id": source.id, "notices": [
            {"publication-number": "2021/S 001-000001", "notice-title": "Vaccine procurement notice"}]}
    monkeypatch.setattr("app.discovery_v17.ted_search", fake_ted)
    result = await run_campaign(db, campaign.id)
    assert result["status"] == "completed"
    assert source.source_status == "reference_only"
    hit = db.scalar(select(DiscoveryHitV17).where(DiscoveryHitV17.campaign_id == campaign.id))
    assert hit.state == "search_result_lead_not_original_notice"
    assert hit.canonical_url is None

@pytest.mark.asyncio
async def test_zero_search_results_are_not_reported_as_no_records(monkeypatch, db):
    campaign = create_campaign(db, name="TED empty search", provider="ted", query="COVID-19 vaccine")
    source = capture(db, "ted", "empty-query", "https://api.ted.europa.eu/v3/notices/search",
                     b'{"notices":[]}', "application/json")
    async def fake_ted(db, query, limit):
        return {"source_id": source.id, "notices": []}
    monkeypatch.setattr("app.discovery_v17.ted_search", fake_ted)
    result = await run_campaign(db, campaign.id)
    assert result["status"] == "completed"
    assert result["discovered"] == 0
    assert any(x["code"] == "ZERO_RESULTS_NOT_PROOF_OF_ABSENCE" for x in result["warnings"])


def test_vaccine_bootstrap_includes_verified_national_feed_urls(db):
    seed_vaccine_campaigns(db)
    rows=db.query(DiscoveryCampaignV17).filter(DiscoveryCampaignV17.provider=="official_feed").all()
    urls={x.target_url for x in rows}
    assert "https://www.bundestag.de/static/appdata/includes/rss/gesundheit.rss" in urls
    assert "https://www.senat.fr/themes/rss/therss20.rss" in urls
    assert all(x.query for x in rows)


@pytest.mark.asyncio
async def test_due_worker_runs_only_due_campaigns(monkeypatch, db):
    from datetime import timedelta
    campaign=create_campaign(db,name="Scheduled official report",provider="direct_document",
        target_url="https://www.eca.europa.eu/report.pdf")
    campaign.next_run_at=now()-timedelta(minutes=1)
    captured=capture(db,"official_direct_document","scheduled-fixture",campaign.target_url,
        b"%PDF-1.4 scheduled fixture","application/pdf")
    async def fake_document(db,url,external_id,provider):
        return {"source_id":captured.id,"sha256":captured.sha256}
    monkeypatch.setattr("app.discovery_v17.official_document",fake_document)
    first=await run_due_campaigns(db)
    assert len(first)==1 and first[0]["status"]=="completed"
    db.commit()
    second=await run_due_campaigns(db)
    assert second==[]
