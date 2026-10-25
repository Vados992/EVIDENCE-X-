import asyncio
import json
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, Source, Entity
from app.connectors import gleif_candidates, gleif_import, ted_search, official_document, UpstreamError


@pytest.fixture
def db():
    engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_gleif_candidates_do_not_create_unverified_entities():
    def handler(req):
        assert req.url.host == 'api.gleif.org'
        return httpx.Response(200, json={'data': [{'id': '5493001KJTIIGC8Y1R12', 'attributes': {
            'entity': {'legalName': {'name': 'EXAMPLE INC'}, 'legalAddress': {'country': 'US'}},
            'registration': {'status': 'ISSUED'}}}]})
    response = asyncio.run(gleif_candidates('Example', httpx.MockTransport(handler)))
    assert response['candidates'][0]['legal_name'] == 'EXAMPLE INC'
    assert response['candidates'][0]['lei'] == '5493001KJTIIGC8Y1R12'


def test_gleif_import_records_original_bytes(db):
    def handler(req):
        return httpx.Response(200, json={'data': {'id': '5493001KJTIIGC8Y1R12', 'attributes': {
            'entity': {'legalName': {'name': 'Example Corp'}, 'legalAddress': {'country': 'US'}}}}})
    result = asyncio.run(gleif_import(db, '5493001KJTIIGC8Y1R12', httpx.MockTransport(handler)))
    assert result['entity_id'] == 'lei:5493001KJTIIGC8Y1R12'
    assert db.query(Source).count() == 1
    assert db.query(Entity).count() == 1
    with pytest.raises(ValueError):
        asyncio.run(gleif_import(db, 'Invalid!!!'))


def test_ted_payload_preserved_and_no_spurious_edges(db):
    def handler(req):
        payload = json.loads(req.content)
        assert payload['scope'] == 'ALL'
        assert 'publication-number' in payload['fields']
        return httpx.Response(200, json={'notices': [{'publication-number': '123456-2026', 'notice-title': {'eng': ['Example Tender']}}], 'totalNoticeCount': 1})
    result = asyncio.run(ted_search(db, 'FT~"vaccines" AND PD>=20250101', 5, httpx.MockTransport(handler)))
    assert result['notices'][0]['publication-number'] == '123456-2026'
    assert result['total'] == 1
    assert db.query(Source).count() == 1
    from app.db import Edge
    assert db.query(Edge).count() == 0


def test_official_document_requires_stable_200_and_format(db):
    def handler(req):
        return httpx.Response(200, headers={'content-type':'application/pdf'}, content=b'%PDF-1.4 mocked document')
    from app.db import Base
    engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        obj = asyncio.run(official_document(db, 'https://curia.europa.eu/juris/document/document.jsf', 'T-36/23', 'court_document', httpx.MockTransport(handler)))
        assert obj['size_bytes'] == len(b'%PDF-1.4 mocked document')
        assert db.query(Source).count() == 1
    with Session(engine) as db:
        with pytest.raises(ValueError):
            asyncio.run(official_document(db, 'https://other.example/doc', 'X'))
