"""All named entities and documents are SYNTHETIC fixtures; never real findings."""
import json
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, Entity, Source
from app.evidence import capture, verify_audit
from app.intelligence_v12 import (
    assert_record, review_assertion, candidate_contradictions,
    create_hypothesis, hypothesis_report, attach_evidence, review_evidence,
    review_hypothesis, comparable_id_suggestions)
from app.reconcile_v3 import import_record
from app.security_v3 import CURRENT_ACTOR


SYNTH = 'SYNTHETIC laboratory only: invoice INV-EXAMPLE-0001 is EUR 150.00 and paid as of 2025-02-01.'

@pytest.fixture
def db():
    engine = create_engine('sqlite+pysqlite:///:memory:',connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


def fixture(db, suffix, text=SYNTH, status='retrieved'):
    ent=db.scalar(__import__('sqlalchemy').select(Entity).where(Entity.name=='Synthetic Agency'))
    if ent is None:
        ent=Entity(name='Synthetic Agency',kind='authority',country='PT');db.add(ent);db.flush()
    source=capture(db,'test_fixture_'+suffix,suffix,
         'https://op.europa.eu/research/synthetic/'+suffix, text.encode('utf-8'),'text/plain',status=status)
    return ent,source


def propose(db, e, s, value, **kwargs):
    token=CURRENT_ACTOR.set('investigator_A')
    try:
        return assert_record(db,subject_id=e.id,predicate='payment_amount',scope_key='INV-EXAMPLE-0001',
             value={'value':value,'currency':'EUR'},source_id=s.id,source_locator='page:1:line:5',
             supporting_quote=SYNTH if s.payload.decode()==SYNTH else s.payload.decode(),
             valid_from='2025-01-01',valid_to='2025-02-28',country='PT',**kwargs)
    finally: CURRENT_ACTOR.reset(token)


def test_conflicting_official_claims_are_candidates_not_verdicts(db):
    e,s1=fixture(db,'one'); _,s2=fixture(db,'two',SYNTH.replace('150.00','155.00'))
    a=propose(db,e,s1,'150.00');b=propose(db,e,s2,'155.00')
    db.flush()
    out=candidate_contradictions(db,e.id)
    assert len(out['candidates'])==1
    assert out['candidates'][0]['type']=='potential_document_disagreement'
    assert 'human' in out['candidates'][0]['conclusion']
    assert {a.id,b.id}==set(out['candidates'][0]['assertions'])
    assert verify_audit(db)['ok']


def test_no_false_contradictions_for_dates_or_currency(db):
    e,s1=fixture(db,'a');_,s2=fixture(db,'b',SYNTH.replace('150.00','200.00'))
    propose(db,e,s1,'150.00')
    x=propose(db,e,s2,'200.00');x.valid_from='2026-01-01';x.valid_to='2026-01-31'
    assert not candidate_contradictions(db,e.id)['candidates']
    x.valid_from=None
    assert len(candidate_contradictions(db,e.id)['missing_temporal_scope'])==1
    x.valid_from='2025-01-01';x.valid_to='2025-02-28'
    x.value_json=json.dumps({'currency':'USD','value':'200.00'},sort_keys=True)
    assert not candidate_contradictions(db,e.id)['candidates']


def test_review_requires_real_quote_independent_actor_and_hash(db):
    e,s=fixture(db,'reviewable');a=propose(db,e,s,'150.00')
    assert a.quote_verified
    with pytest.raises(ValueError,match='conflict'):
        review_assertion(db,a.id,decision='accept',reviewer='investigator_A',rationale='I reviewed the original synthetic record for exact agreement in this test.')
    assert review_assertion(db,a.id,decision='accept',reviewer='independent_reviewer',
             rationale='I checked the original page and the displayed amount for agreement.').review_state=='reviewed_supported'
    with pytest.raises(ValueError,match='already been reviewed'):
        review_assertion(db,a.id,decision='reject',reviewer='third_reviewer',rationale='Another lengthy review rationale to reject the document interpretation.')
    e,s2=fixture(db,'wrong_quote'); z=assert_record(db,subject_id=e.id,predicate='payment_status',scope_key='INV-EXAMPLE-0001',
        value={'value':'paid'},source_id=s2.id,source_locator='page:1:line:9',supporting_quote='Some other unsupported statement about non-payment.')
    assert not z.quote_verified
    with pytest.raises(ValueError,match='quote'):
        review_assertion(db,z.id,decision='accept',reviewer='another_reviewer',rationale='I have examined the relevant original source document and its citations.')
    s.payload=b'COMPROMISED'
    with pytest.raises(ValueError,match='SOURCE_INTEGRITY_FAILURE'):
        __import__('app.intelligence_v12',fromlist=['_verified_source'])._verified_source(db,s.id)


def test_synthetic_cannot_be_accepted(db):
    e,s=fixture(db,'fake',status='synthetic_test_fixture')
    a=propose(db,e,s,'150.00')
    with pytest.raises(ValueError,match='synthetic'):
        review_assertion(db,a.id,decision='accept',reviewer='reviewer_B',
                         rationale='I have inspected this synthetic fixture but it is not evidence.')


def test_hypothesis_requires_all_reviewed_document_categories(db):
    e,s=fixture(db,'docs')
    token=CURRENT_ACTOR.set('investigator_B')
    try:
        h=create_hypothesis(db,kind='payment_continuity',subject_id=e.id,
          reference='INV-EXAMPLE-0001',question='Do the supplied official primary documents establish an actual settled cash payment?')
        report=hypothesis_report(db,h.id)
        assert len(report['missing_documents'])==5
        doc=attach_evidence(db,hypothesis_id=h.id,requirement='paid_invoice',source_id=s.id,
            locator='page:1:line:1',supporting_quote=SYNTH)
    finally: CURRENT_ACTOR.reset(token)
    assert doc.quote_verified
    with pytest.raises(ValueError,match='conflict'):
        review_evidence(db,doc.id,decision='accept',reviewer='investigator_B',
                        rationale='I verified that this record contains the cited text in its source.')
    review_evidence(db,doc.id,decision='accept',reviewer='reviewer_B',
                    rationale='I checked the original source bytes and the exact quotation against the document.')
    rpt=hypothesis_report(db,h.id)
    assert rpt['coverage']['requirements_fulfilled']==1
    assert len(rpt['missing_documents'])==4
    with pytest.raises(ValueError,match='missing'):
        review_hypothesis(db,h.id,decision='escalate_to_legal_review',reviewer='reviewer_B',
          rationale='Only one requirement is supported and the hypothesis remains too incomplete for legal assessment.')
    assert h.state=='unverified_hypothesis'
    review_hypothesis(db,h.id,decision='close_unsubstantiated',reviewer='reviewer_B',
          rationale='Insufficient independent documents were provided to test this neutral payment continuity question.')
    assert h.state=='close_unsubstantiated'
    assert verify_audit(db)['ok']


def test_canonical_record_cross_border_identifier_lead_no_auto_merge(db):
    e,s=fixture(db,'corporate')
    e.kind='organisation';db.flush()
    # Same identifier in a separate official-looking *synthetic* registry record.
    from app.db import RegistryIdentifier
    db.add(RegistryIdentifier(entity_id=e.id,namespace='PIC',country='ZZ',value='999991722',source_id=s.id))
    source2=capture(db,'test_fixture_registry','company-2','https://op.europa.eu/country/registry-fixture',
         b'Original SYNTHETIC organisation data', 'text/plain')
    import_record(db,'organisation_participation','grant:synthetic:1',source2.id,
                  {'PIC':'999991722'},legal_name='Another synthetic name',country='DE')
    res=comparable_id_suggestions(db,e.id)
    assert res['exact_id_candidates']
    assert all(c['state']=='candidate_human_review_required' for c in res['exact_id_candidates'])
    assert res['exact_id_candidates'][0]['record_id']


def test_authenticated_api_and_independent_reviewer_role(db,monkeypatch):
    from app.api import app,session
    from app.security_v3 import ROLE_RANK
    engine=db.get_bind()
    # Our db fixture is already backed by static in-memory engine.
    def override():
        with Session(engine) as t:
            yield t
    monkeypatch.setenv('EVIDENCE_X_API_KEY','unit-test-admin-key-not-a-real-secret-0001')
    # reviewer key distinct from the investigator key
    import hashlib
    key='different-reviewer-key-secret-12345'
    monkeypatch.setenv('EVIDENCE_X_KEY_ROLES_JSON',json.dumps({hashlib.sha256(key.encode()).hexdigest():{'actor':'reviewer_B','role':'reviewer'}}))
    app.dependency_overrides[session]=override
    try:
        with TestClient(app) as client:
            assert client.get('/v12/subjects/none/contradictions').status_code==401
            assert client.get('/eie').status_code==200
            e,s=fixture(db,'http')
            req={'kind':'corporate_identity','subject_id':e.id,'reference':'SUBJECT-0001',
              'question':'Are these two corporate legal identities documented as the same entity?'}
            created=client.post('/v12/hypotheses',headers={'X-Evidence-Key':os.environ['EVIDENCE_X_API_KEY']},json=req)
            assert created.status_code==200,created.text
            hid=created.json()['id']
            rep=client.get('/v12/hypotheses/'+hid,headers={'X-Evidence-Key':key})
            assert rep.status_code==200 and len(rep.json()['missing_documents'])==3
            pdf=client.get('/v12/hypotheses/'+hid+'/report.pdf',headers={'X-Evidence-Key':key})
            assert pdf.status_code==200 and pdf.content.startswith(b'%PDF-')
            review=client.post('/v12/hypotheses/'+hid+'/review',headers={'X-Evidence-Key':key},json={
              'decision':'close_unsubstantiated',
              'rationale':'No original filing has been independently authenticated; this hypothesis is unsupported.'})
            assert review.status_code==200,review.text
    finally:
        app.dependency_overrides.clear()


def test_autonomous_scan_yields_documents_to_request_not_payments(db):
    from app.db import FinancialRecord
    from app.intelligence_v12 import intelligence_scan
    e,s=fixture(db,'grant_scan');other=Entity(name='Synthetic Supplier',kind='organisation',country='PT');db.add(other);db.flush()
    value=FinancialRecord(from_id=e.id,to_id=other.id,amount='90000.00',currency='EUR',
        instrument='procurement_award',source_id=s.id,source_locator='audit:page-17:table-3',
        reference='CONTRACT-0000123',review_state='reported')
    db.add(value);db.flush()
    scan=intelligence_scan(db,e.id)
    assert len(scan['suggested_hypotheses'])==1
    plan=scan['suggested_hypotheses'][0]
    assert plan['type']=='procurement_execution'
    assert 'payment_confirmation' in plan['missing_document_categories']
    assert plan['status']=='UNVERIFIED_RESEARCH_HYPOTHESIS_SUGGESTION'
    assert not db.query(__import__('app.intelligence_v12',fromlist=['InvestigationHypothesis']).InvestigationHypothesis).count()
    s.payload=b'CORRUPTED'
    scan=intelligence_scan(db,e.id)
    assert not scan['suggested_hypotheses']
    assert scan['source_problems'][0]['status']=='SOURCE_INTEGRITY_FAILURE'
