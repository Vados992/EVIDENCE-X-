"""Version 0.2 endpoints. Auth/DB dependencies injected by parent api to avoid cycles."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import Literal

from . import official_v2 as upstream
from .connectors import UpstreamError
from .archive import build_packet
from .forensics import (add_financial, claim_assessment, decide_match,
                        dossier_pdf, financial_paths, forensic_dossier, suggest_matches, review_financial_record)

router = APIRouter(prefix='/v2', tags=['EVIDENCE-X v0.2'])


class SearchTerm(BaseModel):
    term: str = Field(min_length=2, max_length=150)


class FinancialIn(BaseModel):
    from_id: str
    to_id: str
    amount: str
    currency: str = Field(min_length=3, max_length=3)
    instrument: Literal['grant_award','procurement_award','contract_value',
                        'budget_allocation','actual_payment','declared_interest']
    source_id: str
    reference: str = Field(min_length=1, max_length=150)
    source_locator: str = Field(min_length=1, max_length=250)
    effective_date: str | None = None


class FinancialDecision(BaseModel):
    decision: Literal['reviewed','disputed','rejected']
    rationale: str = Field(min_length=25, max_length=1500)


class MatchDecision(BaseModel):
    decision: Literal['same_legal_entity','different_entity']
    source_id: str | None = None
    explanation: str = Field(min_length=15, max_length=1200)


def plug_db(db):
    """Bind application session dependency without circular module imports."""
    from .api import session
    router.dependency_overrides_provider = None

    @router.get('/registry/fr/search')
    async def fr_search(q: str = Query(min_length=2, max_length=150), _=Depends(session)):
        try:
            return await upstream.france_search(q)
        except (ValueError, UpstreamError) as exc:
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/registry/fr/{siren}')
    async def fr_import(siren: str, db: Session = Depends(session)):
        try:
            out = await upstream.france_company(db, siren)
            db.commit()
            return out
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/registry/uk/{number}')
    async def uk_import(number: str, db: Session = Depends(session)):
        try:
            out = await upstream.uk_company(db, number)
            db.commit()
            return out
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/funding/search')
    async def search_funding(body: SearchTerm, db: Session = Depends(session)):
        try:
            out = await upstream.funding_tenders_search(db, body.term)
            db.commit()
            return out
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/funding/organisation/{pic}')
    async def funding_organisation(pic: str, db: Session = Depends(session)):
        try:
            out = await upstream.funding_tenders_pic(db, pic)
            db.commit()
            return out
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/cordis/search')
    async def cordis(body: SearchTerm, db: Session = Depends(session)):
        try:
            out = await upstream.cordis_search(db, body.term)
            db.commit()
            return out
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/interests/search')
    async def interests(body: SearchTerm, db: Session = Depends(session)):
        try:
            out = await upstream.declarations_search(db, body.term)
            db.commit()
            return out
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/courts/eurlex/{celex}')
    async def eurlex(celex: str, db: Session = Depends(session)):
        try:
            out = await upstream.eurlex_case(db, celex)
            db.commit()
            return out
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc, ValueError) else 502, str(exc))

    @router.post('/identity/{entity_id}/suggestions')
    def suggestions(entity_id: str, db: Session = Depends(session)):
        try:
            result = suggest_matches(db, entity_id)
            db.commit()
            return {'candidates': result}
        except ValueError as exc:
            db.rollback()
            raise HTTPException(422, str(exc))

    @router.post('/identity/review/{match_id}')
    def review(match_id: str, decision: MatchDecision, db: Session = Depends(session)):
        try:
            out = decide_match(db, match_id, decision.decision, decision.source_id, decision.explanation)
            db.commit()
            return out
        except ValueError as exc:
            db.rollback()
            raise HTTPException(422, str(exc))

    @router.post('/financial-records')
    def create_financial(rec: FinancialIn, db: Session = Depends(session)):
        try:
            obj = add_financial(db, rec.from_id, rec.to_id, rec.amount, rec.currency,
                                rec.instrument, rec.source_id, rec.reference,
                                rec.source_locator, rec.effective_date)
            db.commit()
            return {'id': obj.id, 'instrument': obj.instrument, 'review_state': obj.review_state,
                    'warning': 'Records reflect cited disclosures, not automatically verified transfers.'}
        except ValueError as exc:
            db.rollback()
            raise HTTPException(422, str(exc))

    @router.post('/financial-records/{record_id}/review')
    def review_financial(record_id: str, decision: FinancialDecision, db: Session = Depends(session)):
        try:
            out = review_financial_record(db, record_id, decision.decision, decision.rationale)
            db.commit()
            return out
        except ValueError as exc:
            db.rollback()
            raise HTTPException(422, str(exc))

    @router.get('/financial-paths')
    def paths_financial(a: str, b: str, max_depth: int = Query(4, ge=1, le=6),
                        db: Session = Depends(session)):
        try:
            return {'paths': financial_paths(db, a, b, max_depth=max_depth)}
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.get('/claims/{claim_id}/assessment')
    def claim_status(claim_id: str, db: Session = Depends(session)):
        try:
            return claim_assessment(db, claim_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.get('/dossiers/{entity_id}.json')
    def evidence_manifest(entity_id: str, db: Session = Depends(session)):
        try:
            return forensic_dossier(db, entity_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.get('/dossiers/{entity_id}.pdf')
    def evidence_pdf(entity_id: str, db: Session = Depends(session)):
        try:
            document = forensic_dossier(db, entity_id)
            pdf = dossier_pdf(document)
            return Response(pdf, media_type='application/pdf', headers={
                'Content-Disposition': 'attachment; filename="evidence-x-dossier.pdf"',
                'X-Evidence-Snapshot-SHA256': document['snapshot_sha256']})
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @router.get('/dossiers/{entity_id}.zip')
    def evidence_packet(entity_id: str, db: Session = Depends(session)):
        try:
            data = build_packet(db, entity_id)
            return Response(data, media_type='application/zip', headers={
                'Content-Disposition': 'attachment; filename="evidence-x-research-packet.zip"',
                'Cache-Control': 'no-store'})
        except ValueError as exc:
            raise HTTPException(422, str(exc))
