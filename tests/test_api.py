import os
os.environ['EVIDENCE_X_API_KEY'] = 'local_only_test_token_random_1234567890'
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api import app, session
from app.db import Base


def test_http_auth_and_created_entities():
    engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    def replace_session():
        with Session() as s:
            yield s
    app.dependency_overrides[session] = replace_session
    try:
        with TestClient(app) as cli:
            assert cli.get('/health').status_code == 200
            # A separate test below verifies auth without dependency overrides.
            assert cli.get('/entities').status_code == 401  # v0.3 RBAC remains enforced despite session override
            assert cli.get('/entities', headers={'X-Evidence-Key':'local_only_test_token_random_1234567890'}).status_code == 200
            key = {'X-Evidence-Key':'local_only_test_token_random_1234567890'}
            r = cli.post('/entities', json={'name': 'Test Official Agency', 'kind': 'authority'}, headers=key)
            assert r.status_code == 200
            entity_id = r.json()['id']
            dossier = cli.get('/dossiers/'+entity_id, headers=key)
            assert dossier.status_code == 200
            assert dossier.json()['entity']['name'] == 'Test Official Agency'
    finally:
        app.dependency_overrides.clear()


def test_auth_required_without_overrides():
    with TestClient(app) as cli:
        assert cli.get('/entities').status_code == 401
        assert cli.get('/sources').status_code == 401
        assert cli.get('/graph').status_code == 401
        assert cli.get('/health').status_code == 200
