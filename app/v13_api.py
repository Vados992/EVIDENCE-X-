"""Versioned Evidence Intelligence multilingual endpoints with human-in-the-loop."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import semantic_v13 as semantic
from .security_v3 import require_minimum

router=APIRouter(prefix='/v13',tags=['Evidence Intelligence: multilingual'])

class ExtractRequest(BaseModel):
    source_id:str
    subject_id:str
    scope_key:str=Field(min_length=3,max_length=150)
    start_page:int=Field(default=1,ge=1,le=10000)
    max_pages:int=Field(default=80,ge=1,le=80)

class ReviewRequest(BaseModel):
    rationale:str=Field(min_length=50,max_length=4000)

class ModelRequest(ExtractRequest):
    model:str=Field(min_length=1,max_length=100)


def register():
    from .api import session

    @router.post('/documents/extract')
    def extract(payload:ExtractRequest,db:Session=Depends(session)):
        try:
            result=semantic.extract_source(db,**payload.model_dump())
            db.commit()
            return result
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.get('/subjects/{subject_id}/scopes/{scope_key}/semantic-disagreements')
    def disagreements(subject_id:str,scope_key:str,db:Session=Depends(session)):
        try:return semantic.semantic_disagreements(db,subject_id,scope_key)
        except ValueError as exc:raise HTTPException(422,str(exc))

    @router.post('/candidates/{candidate_id}/review')
    def promote(candidate_id:str,payload:ReviewRequest,request:Request,
                db:Session=Depends(session)):
        actor=getattr(request.state,'principal',None)
        if not actor or not require_minimum(actor,'reviewer'):
            raise HTTPException(403,'Independent reviewer role required')
        try:
            result=semantic.promote_candidate(db,candidate_id,reviewer=actor.actor,
                                              rationale=payload.rationale)
            db.commit();return result
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))

    @router.post('/documents/local-model-extract')
    async def extract_local(payload:ModelRequest,db:Session=Depends(session)):
        # This never sends any original bytes to a third party.
        try:
            src=db.get(semantic.Source,payload.source_id)
            if not src:raise ValueError('Unknown source')
            parts=semantic.source_segments(src,start_page=payload.start_page,max_pages=payload.max_pages)
            if not db.get(semantic.Entity,payload.subject_id):raise ValueError('Unknown subject')
            proposals=[]
            for part in parts[:4]:
                for sentence in semantic._sentences(part):
                    if len(proposals)>=semantic.MAX_CANDIDATES:break
                    # Caller explicitly enabled loopback model in server configuration.
                    if len(sentence.text)<20:continue
                    extracted=await semantic.local_model_proposals(
                        sentence.text,payload.scope_key,model=payload.model)
                    for item in extracted:
                        item['source_locator']=sentence.locator
                    proposals.extend(extracted)
            result=semantic._store_candidates(db,payload.source_id,
                     payload.subject_id,payload.scope_key,proposals,
                     start_page=payload.start_page,max_pages=payload.max_pages)
            db.commit()
            return result
        except ValueError as exc:
            db.rollback();raise HTTPException(422,str(exc))
        except Exception as exc:
            db.rollback()
            # No provider body or extracted source content in error response.
            raise HTTPException(502,'Local model extraction unavailable: '+type(exc).__name__)
