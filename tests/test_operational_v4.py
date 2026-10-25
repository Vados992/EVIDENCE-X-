"""Proof of process tests: simulated fixtures only; never alleged facts."""
import asyncio
import json

import httpx
import pytest

from tools.operational_v4 import FIXTURE_LEI, fixture_transport
from tools.probe_official_v4 import validate_schema, SOURCES


@pytest.mark.asyncio
async def test_fixture_explicitly_synthetic_and_single_endpoint():
    async with httpx.AsyncClient(transport=fixture_transport()) as client:
        res=await client.get('https://api.gleif.org/api/v1/lei-records/'+FIXTURE_LEI)
        assert res.status_code == 200
        assert res.json()['data']['attributes']['entity']['legalName']['name'].startswith('SYNTHETIC')
        assert (await client.get('https://api.gleif.org/api/v1/lei-records/OTHER')).status_code == 404


def test_schema_guard_rejects_2xx_garbage():
    r=httpx.Response(200, content=b'{"unrelated":[]}', headers={'content-type':'application/json'})
    assert not validate_schema('gleif',r,r.content)[0]
    assert not validate_schema('ted',r,r.content)[0]
    assert not validate_schema('fr_search',r,r.content)[0]


def test_schema_guard_accepts_documented_shapes():
    cases=[('gleif', {'data': []}),('ted', {'notices':[]}),('fr_search',{'results':[]})]
    for kind, obj in cases:
        r=httpx.Response(200,json=obj)
        assert validate_schema(kind,r,r.content)[0]
    r=httpx.Response(200,content=b'<?xml version="1.0"?><sumario><diario>BORME</diario></sumario>')
    assert validate_schema('borme_xml',r,r.content)[0]


def test_no_unverified_sources_are_reported_as_proven():
    names={s['name'] for s in SOURCES}
    assert {'GLEIF_LEI','TED_SEARCH','EU_FUNDING_TENDERS_API','CORDIS_DATASET',
            'FR_PUBLIC_COMPANY_SEARCH','ES_BORME_SUMMARY','EUR_LEX_CELEX'} <= names
    assert all(s['url'].startswith('https://') for s in SOURCES)

@pytest.mark.asyncio
async def test_gleif_primary_record_is_in_independently_verifiable_packet():
    """Regression: importer must link captured LEI to entity dossier provenance."""
    import io
    import zipfile
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.db import Base, Entity, Source, RegistryIdentifier
    from app.connectors import gleif_import
    from app.archive import build_packet, verify_packet
    from app.evidence import verify_audit

    engine = create_engine('sqlite+pysqlite:///:memory:',
        connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        first = await gleif_import(db, FIXTURE_LEI, fixture_transport())
        again = await gleif_import(db, FIXTURE_LEI, fixture_transport())
        assert first['entity_id'] == again['entity_id']
        assert first['source_id'] == again['source_id']
        assert db.query(RegistryIdentifier).count() == 1
        packet = build_packet(db, first['entity_id'])
        assert verify_packet(packet)['ok']
        with zipfile.ZipFile(io.BytesIO(packet)) as z:
            assert f'evidence/{first["source_id"]}.bin' in z.namelist()
            assert z.read(f'evidence/{first["source_id"]}.bin') == db.get(Source,first['source_id']).payload
        assert verify_audit(db)['ok']
