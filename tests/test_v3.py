import base64
import hashlib
import io
import json
import os
import zipfile

import httpx
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import attest_v3, national_v3, reconcile_v3
from app.api import app, session as api_session
from app.archive import build_packet
from app.db import Base, Entity, Source
from app.evidence import capture, verify_audit
from app.security_v3 import identify, EncryptedEvidence, require_minimum

KEY='local_only_test_token_random_1234567890'

@pytest.fixture
def db():
    engine=create_engine('sqlite+pysqlite:///:memory:',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def official_source(db, ident='sample'):
    return capture(db,'eu_document',ident,'https://eur-lex.europa.eu/eli/reg/test',b'Example official data fixture','text/plain')


def test_rbac_hashed_roles_and_legacy(monkeypatch):
    monkeypatch.setenv('EVIDENCE_X_API_KEY',KEY)
    viewer='test-viewer-random-passphrase-very-long'
    reviewer='test-reviewer-random-passphrase-very-long'
    config={hashlib.sha256(viewer.encode()).hexdigest():{'actor':'analyst-b','role':'viewer'},
            hashlib.sha256(reviewer.encode()).hexdigest():{'actor':'analyst-c','role':'reviewer'}}
    monkeypatch.setenv('EVIDENCE_X_KEY_ROLES_JSON',json.dumps(config))
    assert identify(KEY).role=='admin'
    assert identify(viewer).actor=='analyst-b'
    assert not require_minimum(identify(viewer),'investigator')
    assert require_minimum(identify(reviewer),'reviewer')
    assert identify('wrong') is None
    monkeypatch.delenv('EVIDENCE_X_KEY_ROLES_JSON')


def test_encrypted_source_bytes_in_raw_database(db, monkeypatch):
    monkeypatch.setenv('EVIDENCE_X_EVIDENCE_KEY',Fernet.generate_key().decode())
    monkeypatch.setenv('EVIDENCE_X_REQUIRE_ENCRYPTION','1')
    obj=official_source(db)
    db.flush()
    raw=db.execute(text('SELECT payload FROM sources WHERE id=:id'),{'id':obj.id}).scalar_one()
    assert raw.startswith(b'EVXENC1:')
    assert b'Example official' not in raw
    db.expire_all()
    assert db.get(Source,obj.id).payload==b'Example official data fixture'
    monkeypatch.setenv('EVIDENCE_X_EVIDENCE_KEY',Fernet.generate_key().decode())
    db.expire_all()
    with pytest.raises(ValueError,match='authenticate encrypted evidence'):
        db.get(Source,obj.id).payload


def test_portugal_nipc_and_german_register_validation():
    # Known arithmetic test vectors computed from the published Mod11 scheme.
    core=[5,0,0,0,0,0,0,0]
    control=11-sum(a*b for a,b in zip(core,range(9,1,-1)))%11
    valid=''.join(map(str,core))+str(0 if control>=10 else control)
    assert national_v3.validate_identifier('PT',valid)==valid
    with pytest.raises(ValueError): national_v3.validate_identifier('PT',valid[:-1]+str((int(valid[-1])+1)%10))
    assert national_v3.validate_identifier('DE','HRB 12345')=='HRB 12345'
    with pytest.raises(ValueError): national_v3.validate_identifier('DE','random company')


@pytest.mark.asyncio
async def test_borme_xml_archive_and_wrong_response(db):
    payload=b'<?xml version="1.0"?><sumario><diario>BORME</diario></sumario>'
    transport=httpx.MockTransport(lambda req:httpx.Response(200,content=payload))
    out=await national_v3.borme_index(db,'2026-10-23',transport)
    assert out['state']=='official_index_captured_not_signed_filing'
    assert db.get(Source,out['source_id']).sha256==out['sha256']
    bad=httpx.MockTransport(lambda req:httpx.Response(200,content=b'not XML'))
    with pytest.raises(Exception,match='not valid XML'):
        await national_v3.borme_index(db,'2026-10-22',bad)


def test_portugal_controlled_upload_never_auto_authenticates(db):
    core=[5,0,0,0,0,0,0,0]; control=11-sum(a*b for a,b in zip(core,range(9,1,-1)))%11
    nipc=''.join(map(str,core))+str(0 if control>=10 else control)
    out=national_v3.filing_submit(db,'PT',nipc,'Acme Lda','https://registo.justica.gov.pt/Empresas/Consultar-Certidao-Permanente',
                  b'%PDF-1.4 fixture','application/pdf')
    assert db.get(Source,out['source_id']).source_status=='user_supplied_unverified'
    reviewed=national_v3.review_filing(db,out['id'],True,
                  'Independent manual registry comparison on official portal, source and dates confirmed.')
    assert reviewed['status']=='registry_checked_manual_review'
    assert db.get(Source,out['source_id']).source_status=='user_supplied_unverified'
    with pytest.raises(ValueError):
        national_v3.filing_submit(db,'DE','HRB 999','Acme GmbH','https://unrelated.example.com/',
                  b'data','application/pdf')


def test_record_exact_candidates_and_independent_review(db):
    s=official_source(db)
    p=reconcile_v3.import_record(db,'project','P-100',s.id,{'PIC':'999991722'},'Acme SA','FR')
    c=reconcile_v3.import_record(db,'contract','C-101',s.id,{'PIC':'999991722'},'Acme S.A.','FR')
    matches=reconcile_v3.suggest_links(db,p['record_id'])
    assert len(matches)==1
    assert matches[0]['basis']=='exact_identifier'
    assert matches[0]['state']=='candidate'
    approved=reconcile_v3.decide_link(db,matches[0]['link_id'],'same_organisation',s.id,
                     'Identical PIC appears in two independently located source sections.')
    assert approved['state']=='reviewed_same_organisation'
    assert verify_audit(db)['ok']


def test_name_only_needs_manual_review_and_does_not_link_countries(db):
    s=official_source(db)
    a=reconcile_v3.import_record(db,'contract','A',s.id,{},'Foo North GmbH','DE')
    reconcile_v3.import_record(db,'award','B',s.id,{},'Foo North GmbH','PT')
    assert reconcile_v3.suggest_links(db,a['record_id'])==[]


def test_attestation_pinned_key_and_tamper_rejection(db,monkeypatch):
    e=Entity(name='Fictional Organisation',kind='organisation')
    db.add(e);db.flush()
    signed_private=Ed25519PrivateKey.generate()
    private_bytes=signed_private.private_bytes(serialization.Encoding.Raw,
                 serialization.PrivateFormat.Raw,serialization.NoEncryption())
    pub=signed_private.public_key().public_bytes(serialization.Encoding.Raw,
                                                  serialization.PublicFormat.Raw)
    monkeypatch.setenv('EVIDENCE_X_SIGNING_PRIVATE_KEY',base64.b64encode(private_bytes).decode())
    monkeypatch.setenv('EVIDENCE_X_SIGNING_KEY_ID','test-signing-2026')
    monkeypatch.setenv('EVIDENCE_X_TRUSTED_SIGNERS_JSON',json.dumps({'test-signing-2026':base64.b64encode(pub).decode()}))
    bundle=build_packet(db,e.id)
    signed=attest_v3.sign_packet(bundle)
    assert attest_v3.verify_signature(bundle,signed)['signature_valid']
    zipped=attest_v3.assemble_attested_packet(bundle,signed)
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        assert z.read('research-packet.zip')==bundle
    with pytest.raises(ValueError,match='not pinned'):
        attest_v3.verify_signature(bundle,signed,{})
    evil=json.loads(json.dumps(signed));evil['assertion']['signer_label']='Forged'
    from cryptography.exceptions import InvalidSignature
    with pytest.raises(InvalidSignature):
        attest_v3.verify_signature(bundle,evil)


def test_graph_ui_and_rbac_in_testclient(db,monkeypatch):
    monkeypatch.setenv('EVIDENCE_X_API_KEY',KEY)
    viewer='reader-separate-key-lots-of-bytes'
    monkeypatch.setenv('EVIDENCE_X_KEY_ROLES_JSON',json.dumps({hashlib.sha256(viewer.encode()).hexdigest():
                       {'actor':'reader-1','role':'viewer'}}))
    def fake_db(): yield db
    app.dependency_overrides[api_session]=fake_db
    try:
        with TestClient(app) as client:
            assert client.get('/v3/graph/combined').status_code==401
            assert client.get('/v3/graph/combined',headers={'X-Evidence-Key':viewer}).status_code==200
            assert client.post('/v3/records',headers={'X-Evidence-Key':viewer},json={
                'kind':'project','external_id':'T','source_id':'none','identifiers':{'PIC':'999991722'}}).status_code==403
            assert client.get('/v3/system/capabilities',headers={'X-Evidence-Key':viewer}).status_code==200
            assert 'graph-controls' in client.get('/').text
    finally:
        app.dependency_overrides.clear()

def test_cordis_participation_and_project_share_project_not_implied_money(db):
    s=official_source(db,'cordis-contract-fixture')
    rows=[{'file':'projects.csv','row':2,'record':{'id':'123450','title':'Public Health Research'}},
          {'file':'participants.csv','row':11,'record':{'projectID':'123450','name':'Independent Bio Laboratory','PIC':'999991722','ecContribution':'10000'}}]
    inserted=reconcile_v3.import_cordis_matches(db,s.id,rows)
    assert len(inserted)==2
    candidate=reconcile_v3.suggest_links(db,inserted[0]['record_id'])
    assert len(candidate)==1
    assert candidate[0]['basis']=='project_participation_reference'
    from app.db import FinancialRecord
    assert db.query(FinancialRecord).count()==0
