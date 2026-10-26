"""Strictly synthetic tests of the control workflow; fixtures are NOT actual findings."""
import hashlib
import io
import json
import os
import zipfile

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, Claim, Source, Entity
from app.archive import verify_packet
from tools.control_case_v7 import (LEI, GRANT, TARGET, COUNTRY, run,
    checked_contribution, extract_cordis_raw_row, gleif_registration)


def synthetic_zip(duplicated=False, amount=True):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('project.csv','id;title;acronym\n101080142;Synthetic EQUALITY;EQUALITY\n')
        amount_column=';netEcContribution' if amount else ''
        amount_cell=';202000.00' if amount else ''
        line=f'{GRANT};{TARGET};999991722;{COUNTRY}{amount_cell}\n'
        z.writestr('organization.csv',
                   f'projectID;name;pic;country{amount_column}\n'+line*(2 if duplicated else 1))
    return out.getvalue()


def synthetic_lei_json():
    return {'data':{'id':LEI,'attributes':{'entity':{
      'legalName':{'name':TARGET},'legalAddress':{'country':'DE','city':'Taufkirchen'},
      'registeredAt':{'id':'RA000304'},'registeredAs':'HRB 107648','status':'ACTIVE'},
      'registration':{'status':'ISSUED'}}}}


def make_transports(dup=False):
    def lei(req):
        assert req.url.host=='api.gleif.org'
        return httpx.Response(200,json=synthetic_lei_json())
    def cordis(req):
        assert req.url.host=='cordis.europa.eu'
        return httpx.Response(200,content=synthetic_zip(dup),headers={'Content-Type':'application/zip'})
    def html(req):
        return httpx.Response(200,content=f'<html><body>EQUALITY project {GRANT} (synthetic)</body></html>'.encode(),
                              headers={'content-type':'text/html'})
    return [httpx.MockTransport(x) for x in (lei,cordis,html)]


@pytest.fixture
def db(monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv('EVIDENCE_X_EVIDENCE_KEY',Fernet.generate_key().decode())
    monkeypatch.setenv('EVIDENCE_X_REQUIRE_ENCRYPTION','1')
    engine=create_engine('sqlite+pysqlite:///:memory:',poolclass=StaticPool,
                        connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    with Session(engine) as s:yield s
    engine.dispose()


def test_amount_parsing_not_conflating_spending():
    assert checked_contribution({'netEcContribution':'202000.00'})=='202000.00'
    assert checked_contribution({'totalCost':'202000.00'}) is None
    assert checked_contribution({'netEcContribution':'20,000.00'}) is None
    assert checked_contribution({'netEcContribution':'-100.00'}) is None
    assert checked_contribution({'netEcContribution':'202000.00', 'netEUContribution':'150000'}) is None


def test_missing_or_ambiguous_exact_participant_fails_closed():
    assert extract_cordis_raw_row(synthetic_zip(True),GRANT,target=TARGET,country=COUNTRY)['status']=='ambiguous_duplicate_cordis_rows'
    assert extract_cordis_raw_row(synthetic_zip(),GRANT,target='OTHER COMPANY',country=COUNTRY)['status']=='absent'
    assert extract_cordis_raw_row(synthetic_zip(),GRANT,target=TARGET,country='FR')['status']=='absent'


def test_gleif_identifier_must_match():
    reg=gleif_registration(json.dumps(synthetic_lei_json()).encode(),LEI)
    assert reg['national_registration_as_reported_by_gleif']=='HRB 107648'
    assert reg['registry_authority_as_reported_by_gleif']=='RA000304'
    with pytest.raises(Exception): gleif_registration(json.dumps(synthetic_lei_json()).encode(),'DIFFERENTLEI')


@pytest.mark.asyncio
async def test_end_to_end_synthetic_provenance_without_fake_payment(db):
    lei,cordis,html=make_transports()
    receipt,packet=await run(db,gleif_transport=lei,cordis_transport=cordis,project_transport=html)
    assert receipt['status']=='DOCUMENTARY_CASE_INCOMPLETE_PAYMENT_AND_IDENTITY'
    assert receipt['gates']['corporate_registration']=='SOURCE_IDENTIFIED_UNREVIEWED'
    assert receipt['gates']['grant_participation']=='SOURCE_IDENTIFIED_UNREVIEWED'
    assert receipt['gates']['funding_award']=='PUBLISHED_CONTRIBUTION_NOT_DISBURSEMENT'
    assert receipt['gates']['actual_project_disbursement']=='NO_PRIMARY_PAYMENT_RECORD'
    assert receipt['gates']['recipient_legal_identity']=='REQUIRES_CROSS_REGISTRY_IDENTIFIER_OR_HUMAN_REVIEW'
    assert packet and verify_packet(packet)['ok']
    assert receipt['packet_sha256']==hashlib.sha256(packet).hexdigest()
    assert db.query(Source).count()==3
    with zipfile.ZipFile(io.BytesIO(packet)) as z:
        assert sum(x.startswith('evidence/') for x in z.namelist())==3
        assert b'SYNTHETIC' not in z.read('dossier.json').upper()  # text is inventory-only
        assert z.read('dossier.pdf').startswith(b'%PDF-')
    assert all(c.state=='under_review' for c in db.query(Claim))
    # Verify the source report describes an unsigned official-origin capture in tests only.
    assert all(x['source_id'] for x in receipt['source_checks'] if 'source_id' in x)


@pytest.mark.asyncio
async def test_corrupt_one_upstream_does_not_turn_missing_into_negative(db):
    lei,cordis,html=make_transports(dup=True)
    receipt,packet=await run(db,gleif_transport=lei,cordis_transport=cordis,project_transport=html)
    assert receipt['status']=='PARTIAL_PRIMARY_SOURCES'
    assert receipt['gates']['grant_participation']=='BLOCKED'
    assert receipt['gates']['actual_project_disbursement']=='NO_PRIMARY_PAYMENT_RECORD'
    assert packet and verify_packet(packet)['ok']


@pytest.mark.asyncio
async def test_all_upstream_blocked_has_no_dossier(db):
    transport=httpx.MockTransport(lambda r:httpx.Response(503))
    receipt,packet=await run(db,gleif_transport=transport,cordis_transport=transport,
                            project_transport=transport)
    assert receipt['status']=='BLOCKED_NO_PRIMARY_SOURCES'
    assert packet is None
    assert not db.query(Source).count()
    assert not db.query(Entity).count()
