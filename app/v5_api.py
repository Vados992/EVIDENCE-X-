"""Authenticated, manually triggered structured official ingestion endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .connectors import UpstreamError
from .structured_v5 import cordis_grant, funding_search_structured, cellar_judgment, cellar_sparql_case

router = APIRouter(prefix='/v5/official', tags=['EVIDENCE-X structured sources'])


def register():
    from .api import session

    @router.post('/cordis/grants/{grant_id}')
    async def cordis_import(grant_id: str, db: Session = Depends(session)):
        try:
            result = await cordis_grant(db, grant_id)
            db.commit()
            return result
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(status_code=422 if isinstance(exc, ValueError) else 502, detail=str(exc))

    @router.post('/funding/search/{keyword}')
    async def funding_import(keyword: str, db: Session = Depends(session)):
        try:
            result = await funding_search_structured(db, keyword)
            db.commit()
            return result
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(status_code=422 if isinstance(exc, ValueError) else 502, detail=str(exc))

    @router.post('/courts/cellar/{celex}')
    async def court_import(celex: str, db: Session = Depends(session)):
        try:
            result = await cellar_judgment(db, celex)
            db.commit()
            return result
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(status_code=422 if isinstance(exc, ValueError) else 502, detail=str(exc))

    @router.post('/courts/cellar-sparql/{celex}')
    async def court_sparql_import(celex: str, db: Session = Depends(session)):
        try:
            result = await cellar_sparql_case(db, celex)
            db.commit()
            return result
        except (ValueError, UpstreamError) as exc:
            db.rollback()
            raise HTTPException(status_code=422 if isinstance(exc, ValueError) else 502, detail=str(exc))
