"""Authenticated API for persistent scheduled source discovery."""
import json
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .discovery_v17 import DiscoveryHitV17, DiscoveryRunV17, create_campaign, list_campaigns, run_campaign, seed_vaccine_campaigns
router = APIRouter(prefix="/v17/discovery", tags=["Autonomous source discovery v0.17"])
class CampaignInput(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    provider: Literal["ted","funding_tenders","official_feed","direct_document"]
    query: str | None = Field(default=None, max_length=250)
    target_url: str | None = Field(default=None, max_length=2048)
    jurisdiction: str = Field(default="EU", min_length=2, max_length=24)
    interval_hours: int = Field(default=24, ge=6, le=720)
def register():
    from .api import session
    @router.get("/campaigns")
    def campaigns(db: Session = Depends(session)): return {"campaigns":list_campaigns(db)}
    @router.post("/campaigns")
    def add_campaign(payload: CampaignInput, db: Session = Depends(session)):
        try:
            row=create_campaign(db,**payload.model_dump());db.commit()
            return {"id":row.id,"state":"scheduled","provider":row.provider}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc)) from exc
    @router.post("/campaigns/bootstrap-vaccine-case")
    def bootstrap_vaccine_case(db: Session = Depends(session)):
        result=seed_vaccine_campaigns(db);db.commit();return result
    @router.post("/campaigns/{campaign_id}/run")
    async def execute_campaign(campaign_id: str, db: Session = Depends(session)):
        try:
            result=await run_campaign(db,campaign_id);db.commit();return result
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc)) from exc
    @router.get("/runs/{run_id}")
    def get_run(run_id: str, db: Session = Depends(session)):
        row=db.get(DiscoveryRunV17,run_id)
        if row is None: raise HTTPException(404,"Discovery run not found")
        return {"id":row.id,"campaign_id":row.campaign_id,"status":row.status,
            "discovered_count":row.discovered_count,"captured_count":row.captured_count,
            "skipped_count":row.skipped_count,"errors":json.loads(row.errors_json),
            "summary":json.loads(row.summary_json),"started_at":row.started_at.isoformat(),
            "completed_at":row.completed_at.isoformat() if row.completed_at else None}
    @router.get("/hits")
    def get_hits(campaign_id: str | None = None, limit: int = 100, db: Session = Depends(session)):
        if not 1 <= limit <= 500: raise HTTPException(422,"limit must be 1–500")
        stmt=select(DiscoveryHitV17).order_by(DiscoveryHitV17.created_at.desc()).limit(limit)
        if campaign_id: stmt=stmt.where(DiscoveryHitV17.campaign_id==campaign_id)
        rows=db.scalars(stmt).all()
        return {"hits":[{"id":x.id,"campaign_id":x.campaign_id,"run_id":x.run_id,
            "external_ref":x.external_ref,"title":x.title,"canonical_url":x.canonical_url,
            "published_at":x.published_at,"source_id":x.source_id,"state":x.state} for x in rows]}
