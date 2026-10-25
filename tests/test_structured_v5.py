"""Synthetic fixture tests; never interpret these as real-API verification."""
import io
import json
import zipfile

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, Source
from app.evidence import verify_audit
from app.reconcile_v3 import RegistryRecord
from app.structured_v5 import cordis_grant, funding_search_structured, cellar_judgment
from app.connectors import UpstreamError


@pytest.fixture
def db():
    engine = create_engine('sqlite+pysqlite:///:memory:', poolclass=StaticPool,
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def mock(handler):
    return httpx.MockTransport(handler)


def archive():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('project.csv', 'id;"title";"acronym"\n101;"Synthetic control";"CONTROL"\n102;"Synthetic cell therapy";"CELL"\n')
        bundle.writestr('organization.csv', 'projectID;"name";"pic";"country"\n102;"Synthetic Lab";"999991722";"PT"\n101;"Other Lab";"999991733";"ES"\n')
    return stream.getvalue()


@pytest.mark.asyncio
async def test_cordis_imports_only_exact_project(db):
    t = mock(lambda req: httpx.Response(200, content=archive(), headers={'Content-Type':'application/zip'}))
    result = await cordis_grant(db, '102', t)
    assert result['status']=='exact_grant_records_found'
    assert len(result['matches']) == 2
    assert {x.kind for x in db.query(RegistryRecord).all()} == {'project','organisation_participation'}
    assert len(result['records']) == 2
    assert verify_audit(db)['ok']
    again = await cordis_grant(db, '102', t)
    assert len(again['records']) == 2
    assert db.query(RegistryRecord).count() == 2
    assert db.query(Source).count() == 1


@pytest.mark.asyncio
async def test_cordis_no_match_does_not_fabricate_records(db):
    t = mock(lambda req: httpx.Response(200, content=archive()))
    out = await cordis_grant(db, '404', t)
    assert out['status'] == 'grant_not_found_in_this_snapshot'
    assert not out['records'] and db.query(RegistryRecord).count() == 0


@pytest.mark.asyncio
async def test_cordis_blocks_non_zip_and_invalid_grant(db):
    with pytest.raises(ValueError):
        await cordis_grant(db, 'bad')
    with pytest.raises(UpstreamError):
        await cordis_grant(db, '102', mock(lambda r: httpx.Response(200,content=b'<html>no</html>')))
    assert db.query(Source).count() == 0


@pytest.mark.asyncio
async def test_funding_tenders_preserves_unknown_schema_and_no_award_claims(db):
    def handler(req):
        assert req.method == 'POST'
        assert req.url.host == 'api.tech.ec.europa.eu'
        assert b'query=' in req.content
        return httpx.Response(200, json={'results': [{'id':'H-001', 'title':'Synthetic funding opportunity'}]})
    out = await funding_search_structured(db,'cell therapy', mock(handler))
    assert out['status']=='mapped_search_container'
    assert out['sample'][0]['classification']=='search_hit_unreviewed_not_award'
    assert db.query(RegistryRecord).count() == 0
    assert db.query(Source).count() == 1


@pytest.mark.asyncio
async def test_funding_unrecognized_schema_keeps_original_and_flags(db):
    out = await funding_search_structured(db, 'pharma', mock(lambda r:httpx.Response(200,json={'metadata': {'x':1}})))
    assert out['status']=='unmapped_schema' and out['result_count']==0
    assert db.query(Source).count()==1


@pytest.mark.asyncio
async def test_cellar_valid_notice_and_verified_pdf(db):
    def handler(req):
        if 'notice=tree' in req.headers.get('accept',''):
            return httpx.Response(200, content=b'<notice><id>62023TJ0036</id></notice>',
                                  headers={'Content-Type':'application/xml'})
        return httpx.Response(200, content=b'%PDF-1.7\nSynthetic test PDF only',
                              headers={'Content-Type':'application/pdf'})
    out=await cellar_judgment(db,'62023TJ0036',transport=mock(handler))
    assert out['status']=='metadata_and_pdf_unreviewed'
    assert out['document'] is not None
    assert db.query(Source).count()==2
    assert verify_audit(db)['ok']


@pytest.mark.asyncio
async def test_cellar_metadata_is_not_misreported_as_judgment(db):
    def handler(req):
        if 'notice=tree' in req.headers.get('accept',''):
            return httpx.Response(200, content=b'<notice>62023TJ0036</notice>')
        return httpx.Response(202, content=b'<html>verification required</html>')
    out=await cellar_judgment(db,'62023TJ0036',transport=mock(handler))
    assert out['status']=='metadata_only' and out['document'] is None
    assert db.query(Source).count()==1
    assert 'Unexpected official HTTP 202' in out['document_unavailable_reason']


@pytest.mark.asyncio
async def test_cellar_rejects_untrusted_redirect_and_html_challenge(db):
    with pytest.raises(UpstreamError):
        await cellar_judgment(db, '62023TJ0036', transport=mock(lambda r:httpx.Response(302,
                          headers={'Location':'https://evil.example/false.pdf'})))
    assert db.query(Source).count()==0
    with pytest.raises(UpstreamError):
        await cellar_judgment(db, '62023TJ0036', transport=mock(lambda r:httpx.Response(200,
                          content=b'<html>Captcha</html>')))
    assert db.query(Source).count()==0


def test_v5_write_routes_use_existing_auth_firewall(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import app
    monkeypatch.setenv('EVIDENCE_X_API_KEY', 'fixture_admin_key_longer_than_32_chars_abcdef')
    with TestClient(app) as client:
        assert client.post('/v5/official/cordis/grants/102').status_code == 401
        assert client.post('/v5/official/courts/cellar/bad',
                           headers={'X-Evidence-Key':'fixture_admin_key_longer_than_32_chars_abcdef'}).status_code == 422
        assert client.post('/v5/official/funding/search/a',
                           headers={'X-Evidence-Key':'fixture_admin_key_longer_than_32_chars_abcdef'}).status_code == 422


@pytest.mark.asyncio
async def test_public_probe_reports_per_provider_without_claims():
    from tools.probe_structured_v5 import probe
    def handler(req):
        if req.url.host == 'api.tech.ec.europa.eu':
            return httpx.Response(200,json={'results':[]})
        return httpx.Response(200,content=b'<notice>62023TJ0036</notice>',headers={'Content-Type':'application/xml'})
    out=await probe(transport=mock(handler),include_cordis=False)
    assert out['observations'][0]['state']=='mapped_container'
    assert out['observations'][1]['state']=='metadata_xml_only_not_judgment'
    assert out['observations'][2]['state']=='blocked_or_incompatible'  # mock XML is not SPARQL JSON
    assert out['observations'][3]['state']=='skipped_opt_in_required'


@pytest.mark.asyncio
async def test_cellar_sparql_exact_celex_and_document_candidates(db):
    from app.structured_v5 import cellar_sparql_case
    url='http://publications.europa.eu/resource/cellar/83e4752e-f2e5-11e8-9982-01aa75ed71a1.0006.03/DOC_1'
    results={'head':{'vars':['item','format','langCode']},'results':{'bindings':[{'item':{'type':'uri','value':url},
              'format':{'type':'literal','value':'application/pdf'},'langCode':{'type':'literal','value':'ENG'}}]}}
    def handler(req):
        if 'sparql' in req.url.path:
            assert '62023TJ0036' in str(req.url)
            return httpx.Response(200,json=results)
        assert req.url.scheme=='https'
        return httpx.Response(200,content=b'%PDF-1.7\nSynthetic mock pdf',headers={'Content-Type':'application/pdf'})
    out=await cellar_sparql_case(db,'62023TJ0036',transport=mock(handler))
    assert out['pdf_candidates']==1 and out['document'] is not None
    assert out['status']=='metadata_and_pdf_unreviewed'
    assert db.query(Source).count()==2


@pytest.mark.asyncio
async def test_cellar_sparql_drops_external_url_candidates(db):
    from app.structured_v5 import cellar_sparql_case
    data={'results':{'bindings':[{'item':{'value':'https://evil.example/contract.pdf'},
                                'format':{'value':'application/pdf'}}]}}
    out=await cellar_sparql_case(db,'62023TJ0036',transport=mock(lambda req:httpx.Response(200,json=data)))
    assert out['pdf_candidates']==0 and out['document'] is None
    assert db.query(Source).count()==1
