import hashlib
import json

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, Claim, ClaimSource, Edge, Entity, Source
from app.evidence import add_edge, append_audit, capture, dossier, find_paths, upsert_lei, validate_url, verify_audit
from app.connectors import import_csv


@pytest.fixture
def db():
    engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def fixture_source(db, identifier='R-01', body=b'Official test fixture only'):
    return capture(db, 'court_document', identifier,
                   f'https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{identifier}', body, 'text/plain')


def test_hash_capture_deduplicates_and_tracks_versions(db):
    a = fixture_source(db)
    b = fixture_source(db)
    c = fixture_source(db, body=b'New source document version')
    assert a.id == b.id
    assert a.id != c.id
    assert a.sha256 == hashlib.sha256(b'Official test fixture only').hexdigest()
    assert db.query(Source).count() == 2
    assert verify_audit(db)['ok']


def test_audit_detects_modification(db):
    fixture_source(db)
    assert verify_audit(db)['ok']
    last = db.query(__import__('app.db', fromlist=['Audit']).Audit).first()
    last.body_json = '{"tampered":true}'
    db.flush()
    assert verify_audit(db)['ok'] is False


def test_ssrf_allowlist_rejects_redirect_tricks():
    for url in [
        'http://eur-lex.europa.eu/a',
        'https://eur-lex.europa.eu.evil.example/a',
        'https://127.0.0.1/a',
        'https://admin@eur-lex.europa.eu/a',
        'https://eur-lex.europa.eu:8443/a',
        'https://example.com/a',
    ]:
        with pytest.raises(ValueError):
            validate_url(url)
    assert validate_url('https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62023TJ0036')
    assert validate_url('https://op.europa.eu/webpub/eca/special-reports/covid19-vaccines-19-2022/en/index.html')


def test_path_requires_explicit_sourced_edges(db):
    a = Entity(name='Test Public Body', kind='authority')
    b = Entity(name='Test Supplier', kind='organisation')
    c = Entity(name='Test Holding Company', kind='organisation')
    db.add_all([a, b, c]); db.flush()
    src = fixture_source(db)
    add_edge(db, a.id, b.id, 'contract_award_reported', src.id)
    assert find_paths(db, a.id, c.id) == []
    path = add_edge(db, b.id, c.id, 'shareholder_reported', src.id)
    paths = find_paths(db, a.id, c.id)
    assert len(paths) == 1
    assert [x['source_id'] for x in paths[0]['steps']] == [src.id, src.id]
    assert 'NOT evidence' in paths[0]['warning']
    assert find_paths(db, a.id, c.id, reviewed_only=True) == []
    path.state = 'rejected'; db.flush()
    assert find_paths(db, a.id, c.id) == []


def test_dossier_has_source_and_citations(db):
    ent = Entity(name='Hypothetical Legal Entity', kind='organisation')
    db.add(ent); db.flush()
    src = fixture_source(db)
    cl = Claim(text='An unverified claim requiring independent review', subject_id=ent.id)
    db.add(cl); db.flush()
    db.add(ClaimSource(claim_id=cl.id, source_id=src.id, stance='contradicts', locator='p.3'))
    obj = dossier(db, ent.id)
    assert obj['claims'][0]['citations'][0]['stance'] == 'contradicts'
    assert obj['sources'][0]['sha256'] == src.sha256
    assert obj['audit']['ok']


def test_exact_lei_only(db):
    with pytest.raises(ValueError):
        upsert_lei(db, 'INVALID', 'Test Entity')
    e = upsert_lei(db, '5493001KJTIIGC8Y1R12', 'Example Fixture Name')
    assert upsert_lei(db, '5493001KJTIIGC8Y1R12', 'Other Name').id == e.id
    assert db.query(Entity).count() == 1


def test_csv_is_unverified_even_if_url_looks_official(db):
    record = import_csv(db, b'ID,NAME\nABC,Example Row\n', 'eu_fts', 'https://data.europa.eu/datasets/example', 'ID')
    assert record['status'] == 'user_supplied_unverified'
    assert record['rows_preview'][0]['NAME'] == 'Example Row'
    assert db.get(Source, record['source_id']).source_status == 'user_supplied_unverified'
    with pytest.raises(ValueError):
        import_csv(db, b'ID,NAME\nABC,Test\n', 'eu_fts', 'https://data.europa.eu/', 'UNKNOWN')
