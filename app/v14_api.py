"""Read-only EIE v0.14 time-scoped quality gate. Inherits global API RBAC."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from .eie_quality_v14 import strict_disagreements
router=APIRouter(prefix='/v14',tags=['EIE contradiction quality gate'])

def register():
    from .api import session
    @router.get('/subjects/{subject_id}/scopes/{scope_key}/disagreements')
    def strict_contradictions(subject_id:str,scope_key:str,db:Session=Depends(session)):
        try:return strict_disagreements(db,subject_id,scope_key)
        except ValueError as exc:raise HTTPException(422,str(exc))
