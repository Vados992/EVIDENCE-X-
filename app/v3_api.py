"""Secure investigation extension API: registries, record reconciliation, attestations."""
import io
import os
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import Literal

from . import national_v3, reconcile_v3, attest_v3
from .archive import build_packet
from .connectors import UpstreamError
from .security_v3 import require_minimum

router=APIRouter(prefix='/v3', tags=['Evidence-X v0.3'])

class RecordInput(BaseModel):
    kind: Literal['project','contract','award','organisation_participation']
    external_id: str=Field(min_length=1,max_length=150)
    source_id: str
    identifiers: dict[str,str] = Field(default_factory=dict)
    legal_name: str | None = Field(default=None,max_length=500)
    country: str | None = Field(default=None,min_length=2,max_length=2)
    project_ref: str | None = Field(default=None,max_length=150)

class LinkReview(BaseModel):
    decision: Literal['same_organisation','separate','related_records']
    source_id: str
    rationale: str=Field(min_length=30,max_length=2500)

class FilingReview(BaseModel):
    source_checked: bool
    rationale: str=Field(min_length=40,max_length=2500)


def register():
    from .api import session

    @router.post('/registry/es/borme/{day}')
    async def borme(day: str, db: Session=Depends(session)):
        try:
            result=await national_v3.borme_index(db,day)
            db.commit();return result
        except (ValueError,UpstreamError) as exc:
            db.rollback()
            raise HTTPException(422 if isinstance(exc,ValueError) else 502,str(exc))

    @router.post('/registry/filings')
    async def filing(country: str=Form(...),registry_id: str=Form(...),legal_name: str=Form(...),
                     reference_url: str=Form(...),file: UploadFile=File(...),db: Session=Depends(session)):
        try:
            data=await file.read(8_000_001)
            result=national_v3.filing_submit(db,country,registry_id,legal_name,reference_url,
                                             data,file.content_type or '')
            db.commit();return result
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/registry/filings/{filing_id}/review')
    def filing_review(filing_id: str, data: FilingReview, request: Request, db: Session=Depends(session)):
        if not require_minimum(request.state.principal,'reviewer'):
            raise HTTPException(403,'Independent reviewer role required')
        try:
            out=national_v3.review_filing(db,filing_id,data.source_checked,data.rationale)
            db.commit();return out
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/records')
    def records(data: RecordInput,db: Session=Depends(session)):
        try:
            out=reconcile_v3.import_record(db,**data.model_dump())
            db.commit();return out
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/records/{record_id}/suggest-links')
    def links(record_id: str,db: Session=Depends(session)):
        try:
            result=reconcile_v3.suggest_links(db,record_id)
            db.commit();return {'candidates':result}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/record-links/{link_id}/review')
    def link_review(link_id: str,data: LinkReview,request: Request,db: Session=Depends(session)):
        if not require_minimum(request.state.principal,'reviewer'):
            raise HTTPException(403,'Independent reviewer role required')
        try:
            out=reconcile_v3.decide_link(db,link_id,data.decision,data.source_id,data.rationale)
            db.commit();return out
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/dossiers/{entity_id}/attested.zip')
    async def attested(entity_id: str,request: Request,db: Session=Depends(session)):
        if not require_minimum(request.state.principal,'reviewer'):
            raise HTTPException(403,'Reviewer role required to create signed packages')
        try:
            raw=build_packet(db,entity_id)
            signed=attest_v3.sign_packet(raw)
            timestamp=None
            tsa=os.getenv('EVIDENCE_X_TSA_URL')
            if tsa:
                import hashlib
                timestamp=await attest_v3.rfc3161_receipt(hashlib.sha256(raw).hexdigest(),
                    tsa_url=tsa,trust_chain=os.getenv('EVIDENCE_X_TSA_TRUST_CHAIN',''))
            output=attest_v3.assemble_attested_packet(raw,signed,timestamp)
            return Response(output,media_type='application/zip',headers={
                'Content-Disposition':'attachment; filename="evidence-x-attested-research.zip"',
                'Cache-Control':'no-store'})
        except ValueError as exc:
            raise HTTPException(422,str(exc))

    @router.get('/graph/combined')
    def combined_graph(db: Session=Depends(session)):
        from sqlalchemy import select
        from .db import Entity, Edge, FinancialRecord, Source
        from .reconcile_v3 import RegistryRecord, RecordLink
        entity_rows=db.scalars(select(Entity).limit(400)).all()
        records=db.scalars(select(RegistryRecord).limit(300)).all()
        edges=db.scalars(select(Edge).limit(800)).all()
        finances=db.scalars(select(FinancialRecord).limit(600)).all()
        links=db.scalars(select(RecordLink).limit(600)).all()
        nodes=[{'id': e.id, 'name':e.name,'kind':e.kind,'country':e.country} for e in entity_rows]
        nodes += [{'id':'rec:'+r.id, 'name': r.legal_name or r.external_id,
                   'kind': r.kind, 'country':r.country,'source_id':r.source_id} for r in records]
        pairs=[{'id':e.id,'source':e.from_id,'target':e.to_id,'relation':e.relation,
                'state':e.state,'evidence':e.source_id,'type':'relation'} for e in edges]
        pairs += [{'id':r.id,'source':r.from_id,'target':r.to_id,'relation':r.instrument,
                   'state':r.review_state,'evidence':r.source_id,
                   'type':'financial','amount':str(r.amount),'currency':r.currency} for r in finances]
        pairs += [{'id':l.id,'source':'rec:'+l.left_id,'target':'rec:'+l.right_id,
                   'relation':'candidate_reconciliation','state':l.state,
                   'evidence':l.evidence_source_id,'type':'candidate'} for l in links]
        for r in records:
            if r.entity_id:
                pairs.append({'source':'rec:'+r.id,'target':r.entity_id,
                              'relation':'entity_reference','state':'reported',
                              'evidence':r.source_id,'type':'record_link'})
        return {'nodes':nodes,'edges':pairs,'disclaimer':
                'Connections are attributed claims; candidates and awards do NOT prove transfers, ownership or misconduct.'}

    @router.get('/system/capabilities')
    def capabilities():
        return {'release':'0.3.0','sources':{'ES':'BORME official daily index automated',
            'PT':'official permanent certificate controlled upload/manual review',
            'DE':'official Handelsregister controlled upload/manual review',
            'FR':'official SIREN exact lookup', 'GB':'Companies House API with key'},
            'signatures':{'ed25519': bool(os.getenv('EVIDENCE_X_SIGNING_PRIVATE_KEY')),
                           'qualified_eidas':False},
            'verification':'No live upstream responses verified in local offline environment',
            'scope':'Source-cited research only; not guilt determination or evidence admissibility guarantee'}
