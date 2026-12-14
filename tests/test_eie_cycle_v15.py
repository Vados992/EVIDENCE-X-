"""Synthetic acceptance checks only, not real-world accuracy measurement."""
from __future__ import annotations
import hashlib
import json
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, Entity, Source
from app.evidence import capture, verify_audit
from app.eie_cycle_v15 import run_cycle, get_receipt, EvidenceCycleReceipt
from app.intelligence_v12 import InvestigationHypothesis


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv('EVIDENCE_X_EVIDENCE_KEY','')
    # Register optional parser/comparator ORM models before creating the test schema.
    # importorskip inside the test runs after this fixture, too late for create_all().
    import app.semantic_v13  # noqa: F401
    import app.eie_quality_v14  # noqa: F401
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Entity(id='subject-alpha',name='Synthetic Alpha',kind='organisation'))
        s.commit()
        yield s
    engine.dispose()


def source(db,ref,raw=b'The invoice INV-002 was paid on 2025-01-20.'):
    item=capture(db,'test_fixture',ref,
       'https://op.europa.eu/example/synthetic-test.html',raw,'text/plain',status='retrieved')
    db.flush();return item


def fake_extractor(db,*,source_id,subject_id,scope_key,max_pages):
    return {'source_id':source_id,'count':1,
            'candidates':[{'id':'synthetic-candidate-1'}],
            'whole_document_checked':True}


def fake_comparator(db,subject_id,scope_key,limit=40):
    return {'candidates':[], 'requires_dated_documents':[], 'not_comparable':[]}


def test_cycle_creates_unverified_hypothesis_and_document_request_queue(db):
    s=source(db,'doc1')
    kwargs={'subject_id':'subject-alpha','scope_key':'INV-002',
      'source_ids':[s.id],'hypothesis_kind':'payment_continuity',
      'question':'Which independently verified records establish the settlement chain for invoice INV-002?',
      'extractor':fake_extractor,'comparator':fake_comparator}
    result=run_cycle(db,**kwargs)
    db.commit()
    assert result['report']['counts']['candidate_count']==1
    assert result['report']['human_review_required'] is True
    assert result['report']['verdict']=='NO_AUTOMATED_FACTUAL_FINDING_OR_ACCUSATION'
    assert result['report']['hypothesis']['state']=='unverified_hypothesis'
    assert len(result['report']['document_requests'])>=4
    assert get_receipt(db,result['receipt_id'])['integrity']=='PASS_LOCAL_SHA256'
    assert verify_audit(db)['ok']
    again=run_cycle(db,**kwargs);db.commit()
    assert again['report']['hypothesis']['id']==result['report']['hypothesis']['id']
    assert db.query(InvestigationHypothesis).count()==1


def test_missing_and_corrupted_sources_are_not_auto_accepted(db):
    s=source(db,'doc2')
    s.sha256='0'*64; db.flush()
    result=run_cycle(db,subject_id='subject-alpha',scope_key='INV-002',
      source_ids=[s.id,'nonexistent-source'],hypothesis_kind='corporate_identity',
      question='What registration records establish the identity of this company?',
      extractor=lambda *a,**k: pytest.fail('corrupt source must not be read'),
      comparator=fake_comparator)
    assert result['report']['counts']['processed_sources']==0
    assert result['report']['counts']['blocked_sources']==2
    assert {x['state'] for x in result['report']['source_inventory']}=={'SOURCE_INTEGRITY_FAILURE','NOT_FOUND'}


def test_unverified_reference_only_and_failed_parser(db):
    bad=capture(db,'bibliography','url_only','https://op.europa.eu/example/reflink',b'just a link','text/plain',status='reference_only')
    good=source(db,'doc3')
    def fail(db,**kwargs):
        raise ValueError('Non-searchable PDF requires human transcription')
    result=run_cycle(db,subject_id='subject-alpha',scope_key='INV-002',
      source_ids=[bad.id,good.id],hypothesis_kind='procurement_execution',
      question='Which dated purchase records document whether goods were delivered?',
      extractor=fail,comparator=fake_comparator)
    assert [x['state'] for x in result['report']['source_inventory']]==['NON_PRIMARY_SOURCE_EXCLUDED','UNSUPPORTED_OR_UNREADABLE']


def test_receipt_mutation_is_detected(db):
    s=source(db,'doc4')
    result=run_cycle(db,subject_id='subject-alpha',scope_key='INV-002',source_ids=[s.id],
      hypothesis_kind='procurement_execution',
      question='Which original signed contract and invoice prove this procurement?',
      extractor=fake_extractor,comparator=fake_comparator)
    receipt=db.get(EvidenceCycleReceipt,result['receipt_id']);receipt.report_json+='x';db.flush()
    with pytest.raises(ValueError,match='CYCLE_RECEIPT_INTEGRITY_FAILURE'):
        get_receipt(db,result['receipt_id'])


def test_source_limits_duplicate_references(db):
    s=source(db,'doc5')
    with pytest.raises(ValueError,match='unique source'):
        run_cycle(db,subject_id='subject-alpha',scope_key='INV-002',source_ids=[s.id,s.id],
        hypothesis_kind='corporate_identity',question='Which official identifier proves the same legal entity?',
        extractor=fake_extractor,comparator=fake_comparator)


def test_e2e_with_real_v13_v14_parser_when_available(db):
    pytest.importorskip('app.semantic_v13')
    pytest.importorskip('app.eie_quality_v14')
    a=source(db,'pair-A',b'The invoice INV-002 was paid in full on 2025-01-20.')
    b=source(db,'pair-B',b'The invoice INV-002 was not paid as of 2025-01-20.')
    out=run_cycle(db,subject_id='subject-alpha',scope_key='INV-002',
      source_ids=[a.id,b.id],hypothesis_kind='payment_continuity',
      question='Which original treasury payments confirm the settled invoice INV-002?')
    assert out['report']['counts']['processed_sources']==2
    assert out['report']['verdict']=='NO_AUTOMATED_FACTUAL_FINDING_OR_ACCUSATION'
    assert out['report']['hypothesis']['coverage']['requirements_fulfilled']==0
    assert out['report']['document_requests']
