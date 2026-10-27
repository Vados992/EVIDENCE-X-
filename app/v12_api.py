"""Authenticated Evidence Intelligence Engine routes; all findings remain reviewable."""
from __future__ import annotations

import io
import json
from html import escape
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import intelligence_v12 as eie
from .security_v3 import require_minimum

router=APIRouter(prefix='/v12',tags=['Evidence Intelligence Engine'])

class AssertionInput(BaseModel):
    subject_id: str
    predicate: str
    scope_key: str = Field(min_length=3,max_length=150)
    value: dict[str,Any]
    source_id: str
    source_locator: str=Field(min_length=3,max_length=250)
    supporting_quote: str | None = Field(default=None,max_length=1000)
    valid_from: str | None = None
    valid_to: str | None = None
    country: str | None = None

class HypothesisInput(BaseModel):
    kind: str
    subject_id: str
    target_id: str | None = None
    reference: str=Field(min_length=3,max_length=150)
    question: str=Field(min_length=20,max_length=2000)

class LinkInput(BaseModel):
    requirement: str
    source_id: str
    locator: str=Field(min_length=3,max_length=250)
    supporting_quote: str|None=Field(default=None,max_length=1000)

class ReviewInput(BaseModel):
    decision: Literal['accept','reject']
    rationale: str=Field(min_length=40,max_length=4000)

class HypothesisReview(BaseModel):
    decision: Literal['close_unsubstantiated','escalate_to_legal_review']
    rationale: str=Field(min_length=60,max_length=4000)


def register():
    from .api import session

    def reviewer(request:Request):
        principal=getattr(request.state,'principal',None)
        if not principal or not require_minimum(principal,'reviewer'):
            raise HTTPException(403,'Independent reviewer role required')
        return principal.actor

    @router.post('/assertions')
    def assertion(payload:AssertionInput,db:Session=Depends(session)):
        try:
            x=eie.assert_record(db,**payload.model_dump());db.commit()
            return {'id':x.id,'review_state':x.review_state,
                'source_sha256':db.get(eie.Source,x.source_id).sha256,
                'quote_verified':x.quote_verified,'evidence_not_automatically_accepted':True}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/assertions/{assertion_id}/review')
    def review_assertion(assertion_id:str,payload:ReviewInput,request:Request,db:Session=Depends(session)):
        who=reviewer(request)
        try:
            r=eie.review_assertion(db,assertion_id,decision=payload.decision,reviewer=who,
                                   rationale=payload.rationale)
            db.commit();return {'id':r.id,'review_state':r.review_state,'reviewer':r.reviewer}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.get('/subjects/{entity_id}/contradictions')
    def contradictions(entity_id:str,db:Session=Depends(session)):
        try:return eie.candidate_contradictions(db,entity_id)
        except ValueError as exc:raise HTTPException(422,str(exc))

    @router.get('/subjects/{entity_id}/identity-candidates')
    def identity(entity_id:str,db:Session=Depends(session)):
        try:return eie.comparable_id_suggestions(db,entity_id)
        except ValueError as exc:raise HTTPException(422,str(exc))

    @router.get('/subjects/{entity_id}/intelligence')
    def scan(entity_id:str,db:Session=Depends(session)):
        try:return eie.intelligence_scan(db,entity_id)
        except ValueError as exc:raise HTTPException(422,str(exc))

    @router.post('/hypotheses')
    def create_hypothesis(payload:HypothesisInput,db:Session=Depends(session)):
        try:
            h=eie.create_hypothesis(db,**payload.model_dump());db.commit()
            return {'id':h.id,'state':h.state,'next':'GET /v12/hypotheses/'+h.id}
        except ValueError as exc:db.rollback();raise HTTPException(422,str(exc))

    @router.get('/hypotheses/{hypothesis_id}')
    def report(hypothesis_id:str,db:Session=Depends(session)):
        try:return eie.hypothesis_report(db,hypothesis_id)
        except ValueError as exc:raise HTTPException(404,str(exc))

    @router.post('/hypotheses/{hypothesis_id}/sources')
    def add(hypothesis_id:str,payload:LinkInput,db:Session=Depends(session)):
        try:
            x=eie.attach_evidence(db,hypothesis_id=hypothesis_id,**payload.model_dump())
            db.commit()
            return {'evidence_id':x.id,'review_state':x.review_state,
                    'quote_verified':x.quote_verified}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/evidence/{evidence_id}/review')
    def review_evidence(evidence_id:str,payload:ReviewInput,request:Request,db:Session=Depends(session)):
        who=reviewer(request)
        try:
            rec=eie.review_evidence(db,evidence_id,decision=payload.decision,
                reviewer=who,rationale=payload.rationale)
            db.commit();return {'id':rec.id,'review_state':rec.review_state}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/hypotheses/{hypothesis_id}/review')
    def review_hypothesis(hypothesis_id:str,payload:HypothesisReview,request:Request,db:Session=Depends(session)):
        who=reviewer(request)
        try:
            rec=eie.review_hypothesis(db,hypothesis_id,decision=payload.decision,
                reviewer=who,rationale=payload.rationale)
            db.commit();return {'id':rec.id,'state':rec.state}
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.get('/hypotheses/{hypothesis_id}/report.pdf')
    def pdf_report(hypothesis_id:str,db:Session=Depends(session)):
        try:result=eie.hypothesis_report(db,hypothesis_id)
        except ValueError as exc:raise HTTPException(404,str(exc))
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        buf=io.BytesIO();styles=getSampleStyleSheet()
        story=[Paragraph('EVIDENCE-X: Evidence Intelligence Research Plan',styles['Title']),
            Paragraph('HYPOTHESIS - NOT A VERIFIED FACT OR LEGAL CONCLUSION',styles['Heading2']),
            Paragraph(escape(result['question']),styles['Normal']),Spacer(1,14),
            Paragraph('Case reference: '+escape(result['reference']),styles['Normal']),
            Paragraph('Review state: '+escape(result['state']),styles['Normal']),Spacer(1,14)]
        for row in result['requirements']:
            story.extend([Paragraph(escape(row['requirement'])+ (' - reviewed' if row['fulfilled'] else ' - missing'),styles['Heading3']),
                          Paragraph(escape(row['next_document_to_request'] or 'Supporting file linked; review decision recorded'),styles['Normal']),Spacer(1,7)])
            for source in row['sources']:
                story.append(Paragraph(escape(source['source_id']+' | SHA-256 '+(source['source_sha256'] or '?')+' | '+source['review_state']+' | '+source['locator']),styles['Normal']))
        story.append(Spacer(1,14));story.append(Paragraph(escape(result['limitations']),styles['Normal']))
        SimpleDocTemplate(buf).build(story)
        return Response(buf.getvalue(),media_type='application/pdf',
          headers={'Content-Disposition':'attachment; filename="evidence-intelligence-research-plan.pdf"'})


# EIE interface is deliberately a local investigation tool: API calls still require RBAC.
