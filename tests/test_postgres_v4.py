"""REAL PostgreSQL persistence/crypto/migration and HTTP smoke test in CI.

Skipped in offline SQLite environments. GitHub Actions postgres job MUST set a DSN.
"""
import hashlib
import os
import uuid

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(not os.getenv('EVIDENCE_X_TEST_PG_DSN'),
                                 reason='Requires real migrated PostgreSQL service')


def test_postgresql_migration_encrypted_evidence_and_dossier_roundtrip():
    from app.archive import build_packet, verify_packet
    from app.db import Audit, Claim, ClaimSource, Entity, Source
    from app.evidence import append_audit, capture, verify_audit
    from app.forensics import dossier_pdf, forensic_dossier
    from cryptography.fernet import Fernet
    from alembic.migration import MigrationContext
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    assert os.getenv('EVIDENCE_X_REQUIRE_ENCRYPTION') == '1'
    assert Fernet(os.environ['EVIDENCE_X_EVIDENCE_KEY'])
    engine=create_engine(os.environ['EVIDENCE_X_TEST_PG_DSN'], pool_pre_ping=True)
    with engine.connect() as conn:
        revision=MigrationContext.configure(conn).get_current_revision()
        expected=ScriptDirectory.from_config(Config('alembic.ini')).get_current_head()
    assert revision == expected, (revision, expected)

    raw=(b'<html><head><title>SYNTHETIC CI FIXTURE</title></head><body>'
         b'Synthetic document, NOT a live or legal primary source.\n' + b'T'*512 + b'</body></html>')
    ext_id='ci-fixture-'+uuid.uuid4().hex
    with Session(engine) as db:
        e=Entity(kind='authority',name='Synthetic CI Institution '+ext_id)
        db.add(e); db.flush()
        src=capture(db,'test_fixture',ext_id,'https://op.europa.eu/webpub/eca/special-reports/covid19-vaccines-19-2022/en/index.html',
                    raw,'text/html',status='synthetic_test_fixture')
        claim=Claim(subject_id=e.id,text='SYNTHETIC test-only provenance item requiring human review',state='under_review')
        db.add(claim);db.flush()
        db.add(ClaimSource(claim_id=claim.id,source_id=src.id,stance='context',locator='CI-fixture'))
        db.commit()
        entity_id,source_id=e.id,src.id
    with engine.connect() as conn:
        ciphertext=conn.execute(text('SELECT payload FROM sources WHERE id=:sid'),{'sid':source_id}).scalar_one()
        assert bytes(ciphertext).startswith(b'EVXENC1:')
        assert raw not in bytes(ciphertext)
    with Session(engine) as db:
        source=db.get(Source,source_id)
        assert source.payload==raw
        assert hashlib.sha256(source.payload).hexdigest()==source.sha256
        assert verify_audit(db)['ok']
        dossier=forensic_dossier(db,entity_id)
        pdf=dossier_pdf(dossier)
        assert pdf.startswith(b'%PDF-')
        packet=build_packet(db,entity_id)
        assert verify_packet(packet)['ok']
    engine.dispose()


def test_http_readiness_returns_true_only_with_migrated_database(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import app
    monkeypatch.setenv('EVIDENCE_X_API_KEY','pg-test-admin-key-long-and-private-0001')
    with TestClient(app) as client:
        result=client.get('/health/ready',headers={'X-Evidence-Key':'pg-test-admin-key-long-and-private-0001'})
        assert result.status_code == 200, result.text
        data=result.json()
        assert data['database']=='postgresql'
        assert data['schema_migrated'] is True
        assert data['encryption_configured'] is True
        assert data['state']=='ready_for_controlled_testing_not_public_production'
