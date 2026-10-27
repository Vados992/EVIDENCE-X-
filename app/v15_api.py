"""Authenticated, bounded, source-preserving research-cycle endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from .eie_cycle_v15 import get_receipt, run_cycle

router=APIRouter(prefix='/v15/research',tags=['Evidence Intelligence v0.15'])


class CycleInput(BaseModel):
    subject_id:str=Field(min_length=1,max_length=80)
    scope_key:str=Field(min_length=3,max_length=150)
    source_ids:list[str]=Field(min_length=1,max_length=20)
    hypothesis_kind:str=Field(max_length=40)
    question:str=Field(min_length=20,max_length=2000)
    target_id:str|None=None
    max_pages:int=Field(default=25,ge=1,le=40)


def register():
    from .api import session
    @router.post('/cycles')
    def create_cycle(payload:CycleInput,db:Session=Depends(session)):
        try:
            result=run_cycle(db,**payload.model_dump())
            db.commit()
            return result
        except ValueError as exc:
            db.rollback()
            raise HTTPException(422,str(exc)) from exc

    @router.get('/cycles/{receipt_id}')
    def read_cycle(receipt_id:str,db:Session=Depends(session)):
        try:return get_receipt(db,receipt_id)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
