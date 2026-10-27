"""EVIDENCE-X v0.16: explicit whole-document source review endpoint.

Use the v0.15 human-gated report logic while processing every PDF page in
bounded windows; provenance and reviewer requirements remain unchanged.
"""
from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .eie_cycle_v15 import run_cycle
from .eie_pagination_v16 import extract_entire_source

router = APIRouter(prefix='/v16/research', tags=['Evidence Intelligence v0.16'])


class WholeCycleInput(BaseModel):
    subject_id: str = Field(min_length=1, max_length=80)
    scope_key: str = Field(min_length=3, max_length=150)
    source_ids: list[str] = Field(min_length=1, max_length=20)
    hypothesis_kind: str = Field(max_length=40)
    question: str = Field(min_length=20, max_length=2000)
    target_id: str | None = None
    window_pages: int = Field(default=10, ge=1, le=40)


def register():
    from .api import session

    @router.post('/full-document-cycles')
    def full_cycle(payload: WholeCycleInput, db: Session = Depends(session)):
        try:
            result = run_cycle(db, subject_id=payload.subject_id,
                scope_key=payload.scope_key, source_ids=payload.source_ids,
                hypothesis_kind=payload.hypothesis_kind, question=payload.question,
                target_id=payload.target_id,
                max_pages=payload.window_pages, extractor=extract_entire_source)
            db.commit()
            return result
        except ValueError as exc:
            db.rollback()
            raise HTTPException(status_code=422,detail=str(exc)) from exc
