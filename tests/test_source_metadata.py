"""Bounded authenticated metadata listing must never decrypt evidence payloads."""
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import app, session
from app.db import Base, Source


@pytest.mark.asyncio
async def test_source_limit_order_auth_and_no_payload_loading(monkeypatch):
    key = 'fixture-source-metadata-key-1234567890'
    monkeypatch.setenv('EVIDENCE_X_API_KEY', key)
    monkeypatch.delenv('EVIDENCE_X_REQUIRE_ENCRYPTION', raising=False)
    monkeypatch.delenv('EVIDENCE_X_EVIDENCE_KEY', raising=False)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            for ident in ['c', 'a', 'b']:
                db.add(Source(id=ident, provider='synthetic', external_id=ident,
                    source_url='https://example.test/' + ident, media_type='text/plain',
                    sha256='a' * 64, payload=b'legacy synthetic bytes',
                    retrieved_at=datetime(2026, 1, 1, tzinfo=timezone.utc)))
            db.commit()
        # Loading Source.payload now raises. A metadata-only projection remains valid.
        monkeypatch.setenv('EVIDENCE_X_REJECT_LEGACY_PLAINTEXT', '1')

        def temporary_session():
            with Session(engine) as db:
                yield db

        previous = app.dependency_overrides.copy()
        app.dependency_overrides[session] = temporary_session
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                assert (await client.get('/sources?limit=1')).status_code == 401
                headers = {'x-evidence-key': key}
                response = await client.get('/sources?limit=2', headers=headers)
                assert response.status_code == 200
                assert [s['id'] for s in response.json()] == ['a', 'b']
                assert all('payload' not in row for row in response.json())
                assert len((await client.get('/sources', headers=headers)).json()) == 3
                for invalid in [0, 101, 'bad']:
                    assert (await client.get(f'/sources?limit={invalid}', headers=headers)).status_code == 422
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(previous)
    finally:
        engine.dispose()


def test_all_versioned_api_families_remain_registered():
    paths = app.openapi()['paths']
    for prefix in ['/v3/', '/v5/', '/v6/', '/v12/', '/v13/', '/v14/', '/v15/', '/v16/']:
        assert any(path.startswith(prefix) for path in paths), prefix
    assert '/eie' in paths
