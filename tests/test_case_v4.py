import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base, Source
from app import national_v3, reconcile_v3
from tools.validate_case_live import run_case


@pytest.mark.asyncio
async def test_e2e_with_synthetic_mock_responses_never_reported_as_real(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path}/case.sqlite')
    Base.metadata.create_all(engine)
    html=(b'<!doctype html><html><body><h1>Special report</h1>'
          b'<p>vaccine procurement transparency review ' + b'a'*500 + b'</p></body></html>')
    def handler(req):
        if 'eur-lex' in req.url.host:
            return httpx.Response(403, content=b'robot protection')
        return httpx.Response(200, content=html, headers={'content-type':'text/html'})
    with Session(engine) as db:
        report, packet=await run_case(db,transport=httpx.MockTransport(handler))
        assert report['status']=='PARTIAL_SOURCE_COVERAGE'
        assert report['evidence_captured']==1
        assert report['packet_verified'] and report['audit_verified']
        assert packet.startswith(b'PK')
        assert db.query(Source).count()==1
        assert report['sources'][1]['status']=='blocked_no_evidence'
        assert b'robot protection' not in db.query(Source).first().payload
    engine.dispose()


@pytest.mark.asyncio
async def test_e2e_all_blocked_produces_no_case(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path}/blocked.sqlite')
    Base.metadata.create_all(engine)
    transport=httpx.MockTransport(lambda req: httpx.Response(429, content=b'rate-limited'))
    with Session(engine) as db:
        report, packet=await run_case(db,transport=transport)
        assert report['status']=='BLOCKED'
        assert packet is None
        assert db.query(Source).count()==0
    engine.dispose()
