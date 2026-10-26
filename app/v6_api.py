"""Evidence-X v0.6 API: evidence-first beneficiary and financial-chain review."""
from __future__ import annotations

import io
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .connectors import UpstreamError
from .lineage_v6 import (register_participation, beneficiary_candidates, review_beneficiary,
                         propose_payment_link, review_payment_link, trace_documented_payments,
                         beneficiary_dossier)
from .courts_v6 import capture_court_document, verify_court_identity, resolve_official_court_celex
from .import_v6 import extract_cordis_beneficiaries
from .structured_v5 import cordis_grant
from .security_v3 import require_minimum

router=APIRouter(prefix='/v6',tags=['Documentary financial verification'])

class ParticipationIn(BaseModel):
    project_ref: str = Field(min_length=1,max_length=150)
    participant_name: str = Field(min_length=2,max_length=500)
    source_id: str
    source_locator: str = Field(min_length=1,max_length=250)
    identifiers: dict[str,str] = Field(default_factory=dict)
    country: str | None = None
    role: str = 'participant'
    funding_kind: str | None = None
    amount: str | None = None
    currency: str | None = None

class IdentityReview(BaseModel):
    decision: str
    entity_id: str | None = None
    rationale: str = Field(min_length=30,max_length=3000)

class ContinuityIn(BaseModel):
    incoming_record_id: str
    outgoing_record_id: str
    attestation_source_id: str
    attestation_locator: str
    shared_transaction_reference: str

class ContinuityReview(BaseModel):
    decision: str
    rationale: str = Field(min_length=40,max_length=3000)

class CourtIn(BaseModel):
    celex: str
    language: str = 'en'
    official_url: str


def register():
    from .api import session

    def reviewer(request: Request):
        principal=getattr(request.state,'principal',None)
        if not principal or not require_minimum(principal,'reviewer'):
            raise HTTPException(403,'Independent reviewer role required')
        return principal.actor

    @router.post('/cordis/{grant_id}/beneficiaries')
    async def ingest_official(grant_id: str, db: Session=Depends(session)):
        try:
            receipt=await cordis_grant(db,grant_id)
            imported=extract_cordis_beneficiaries(db,receipt['source_id'],grant_id)
            db.commit()
            return imported
        except (ValueError,UpstreamError) as exc:
            db.rollback();raise HTTPException(422 if isinstance(exc,ValueError) else 502,str(exc))

    @router.post('/participations')
    def add(data:ParticipationIn,db:Session=Depends(session)):
        try:
            rec=register_participation(db,**data.model_dump());db.commit()
            return {'participation_id':rec.id,'match_state':rec.match_state}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.get('/participations/{participation_id}/candidates')
    def candidates(participation_id:str,db:Session=Depends(session)):
        try:return {'candidates':beneficiary_candidates(db,participation_id)}
        except ValueError as exc:raise HTTPException(404,str(exc))

    @router.post('/participations/{participation_id}/review')
    def review(participation_id:str,data:IdentityReview,request:Request,db:Session=Depends(session)):
        actor=reviewer(request)
        try:
            rec=review_beneficiary(db,participation_id,data.entity_id,data.decision,data.rationale,actor)
            db.commit();return {'id':rec.id,'state':rec.match_state,'entity_id':rec.canonical_entity_id}
        except ValueError as exc:db.rollback();raise HTTPException(422,str(exc))

    @router.post('/financial/continuity')
    def propose(data:ContinuityIn,db:Session=Depends(session)):
        try:
            item=propose_payment_link(db,data.incoming_record_id,data.outgoing_record_id,
                 data.attestation_source_id,data.attestation_locator,data.shared_transaction_reference)
            db.commit();return {'id':item.id,'state':item.state,'note':'Not evidence of cash continuity until independently reviewed'}
        except ValueError as exc:db.rollback();raise HTTPException(422,str(exc))

    @router.post('/financial/continuity/{link_id}/review')
    def review_link(link_id:str,data:ContinuityReview,request:Request,db:Session=Depends(session)):
        actor=reviewer(request)
        try:
            item=review_payment_link(db,link_id,data.decision,data.rationale,actor)
            db.commit();return {'id':item.id,'state':item.state}
        except ValueError as exc:db.rollback();raise HTTPException(422,str(exc))

    @router.get('/financial/trace')
    def trace(start_id:str,end_id:str,max_steps:int=Query(5,ge=1,le=6),db:Session=Depends(session)):
        try:return trace_documented_payments(db,start_id,end_id,max_steps=max_steps)
        except ValueError as exc:raise HTTPException(422,str(exc))

    @router.get('/dossiers/projects/{project_ref}.json')
    def dossier(project_ref:str,db:Session=Depends(session)):
        try:return beneficiary_dossier(db,project_ref)
        except ValueError as exc:raise HTTPException(422,str(exc))

    @router.get('/dossiers/projects/{project_ref}.pdf')
    def dossier_pdf(project_ref:str,db:Session=Depends(session)):
        from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        try:report=beneficiary_dossier(db,project_ref)
        except ValueError as exc:raise HTTPException(422,str(exc))
        from xml.sax.saxutils import escape
        buf=io.BytesIO();doc=SimpleDocTemplate(buf)
        styles=getSampleStyleSheet()
        story=[Paragraph('EVIDENCE-X v0.6: Documentary Funding Dossier',styles['Title']),
               Paragraph('Project: '+escape(project_ref),styles['Normal']),
               Paragraph('UNREVIEWED SOURCE ASSERTIONS — NOT PROOF OF PAYMENT',styles['Heading2'])]
        for participant in report['participants']:
            detail=f"{participant['name']} | {participant['funding_kind'] or 'no amount'} | {participant['amount'] or 'n/a'} {participant['currency'] or ''} | source {participant['source_id']} | locator {participant['source_locator']} | identity {participant['match_state']}"
            story.append(Paragraph(escape(detail),styles['Normal']));story.append(Spacer(1,10))
        for source in report['sources']:
            story.append(Paragraph('SHA-256 '+escape(source['sha256'])+'; '+escape(source['origin']),styles['Normal']))
        story.append(Paragraph('No payments, culpability or legal admissibility established.',styles['Normal']))
        doc.build(story)
        return Response(buf.getvalue(),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="evidence-x-v6-dossier.pdf"'})

    @router.post('/courts/original')
    async def court(data:CourtIn,db:Session=Depends(session)):
        try:
            result=await capture_court_document(db,data.celex,data.language,data.official_url)
            db.commit();return result
        except (UpstreamError,ValueError) as exc:
            db.rollback();raise HTTPException(422 if isinstance(exc,ValueError) else 502,str(exc))

    @router.post('/courts/resolve/{celex}')
    async def court_by_celex(celex:str,language:str='en',db:Session=Depends(session)):
        try:
            result=await resolve_official_court_celex(db,celex,language)
            db.commit();return result
        except (UpstreamError,ValueError) as exc:
            db.rollback();raise HTTPException(422 if isinstance(exc,ValueError) else 502,str(exc))

    @router.post('/courts/{document_id}/review')
    def court_review(document_id:str,data:ContinuityReview,request:Request,db:Session=Depends(session)):
        actor=reviewer(request)
        try:
            result=verify_court_identity(db,document_id,data.decision,actor,data.rationale)
            db.commit();return result
        except ValueError as exc:db.rollback();raise HTTPException(422,str(exc))
