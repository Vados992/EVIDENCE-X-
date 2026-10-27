"""Synthetic unit/regression checks. NEVER a validation on real political cases."""
from __future__ import annotations
import asyncio
import hashlib
import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, Entity
from app.evidence import capture, verify_audit
from app.semantic_v13 import (lexicon_extract, extract_source, source_segments,
   SemanticCandidate, promote_candidate, semantic_disagreements, local_model_proposals)
from tools.evaluate_semantic_v13 import evaluate


@pytest.fixture
def db():
    engine=create_engine('sqlite+pysqlite:///:memory:',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as s:yield s
    engine.dispose()


def case(db,provider,text):
    e=db.query(Entity).filter(Entity.name=='Synthetic organisation').first()
    if not e:
        e=Entity(kind='organisation',name='Synthetic organisation',country='PT');db.add(e);db.flush()
    src=capture(db,provider,provider,'https://op.europa.eu/official/synthetic/'+provider,
         text.encode('utf-8'),'text/plain',status='retrieved')
    return e,src


def test_multilingual_synthetic_benchmark_metrics_and_provenance():
    ds=json.loads((Path(__file__).parent.parent/'benchmarks/semantic_holdout_v13.json').read_text(encoding='utf-8'))
    result=evaluate(ds)
    assert result['dataset_class'].startswith('SYNTHETIC_')
    assert result['n_documents']==31
    assert result['extraction']=={'tp':25,'fp':0,'fn':0,'precision':1.0,'recall':1.0,'f1':1.0}
    assert all(x in result['by_language'] for x in ['en','es','pt','de','fr','ru','uk'])
    assert result['disagreement_pair_eval']['tp']==1
    assert 'independent' in result['limitations'][0].lower()


def test_no_grant_as_payment_or_inference_from_references():
    value=lexicon_extract('Grant allocated €450000.00 to project A in 2024.','manual','C-001')
    assert [(v['predicate'],v['value']['value']) for v in value]==[('grant_allocation','450000.00')]
    assert lexicon_extract('Pfizer is associated with a government contract, perhaps illegally.','manual','C-001')==[]
    assert lexicon_extract('The bill might have been paid to an unknown company.','manual','C-001')==[]


def test_ambiguous_amount_and_distinct_currencies():
    assert lexicon_extract('Contract value is €1,200, maybe an ambiguous number.','txt','TEST-003')==[]
    assert lexicon_extract('Contract value is €200.00 and $300.00 on paper.','txt','TEST-003')==[]


def test_source_capture_quote_binding_idempotence_and_audit(db):
    e,s=case(db,'doc1','La factura INV-A no fue pagada el 20 de enero de 2025.')
    a=extract_source(db,source_id=s.id,subject_id=e.id,scope_key='INV-A')
    assert a['status']=='CANDIDATES_ONLY_NOT_VERIFIED'
    assert a['count']==1
    assert a['candidates'][0]['value']['value']=='unpaid'
    assert a['candidates'][0]['state']=='pending_review'
    b=extract_source(db,source_id=s.id,subject_id=e.id,scope_key='INV-A')
    assert a['candidates'][0]['id']==b['candidates'][0]['id']
    assert db.query(SemanticCandidate).count()==1
    assert verify_audit(db)['ok']


def test_original_integrity_and_untrusted_html(db):
    e,s=case(db,'html','Unused synthetic plain text.')
    s.media_type='text/html'
    s.payload=b'<html><script>Invoice was paid in full!</script><p>The invoice was not paid.</p></html>'
    s.sha256=hashlib.sha256(s.payload).hexdigest()
    result=extract_source(db,source_id=s.id,subject_id=e.id,scope_key='INV-X')
    assert result['count']==1 and result['candidates'][0]['value']['value']=='unpaid'
    s.sha256='0'*64
    with pytest.raises(ValueError,match='SOURCE_INTEGRITY_FAILURE'):
        extract_source(db,source_id=s.id,subject_id=e.id,scope_key='INV-X')


def test_promotion_requires_human_review_not_just_quote(db):
    e,s=case(db,'pt1','A fatura INV-A foi paga em 20 de janeiro de 2025.')
    c=extract_source(db,source_id=s.id,subject_id=e.id,scope_key='INV-A')['candidates'][0]
    with pytest.raises(ValueError,match='review'):
        promote_candidate(db,c['id'],reviewer='independent_review',rationale='too short')
    out=promote_candidate(db,c['id'],reviewer='independent_review',
        rationale='The archived original contains this exact sentence, its transaction and settlement wording were checked.')
    assert out['assertion_review_state']=='reviewed_supported'
    assert out['candidate']['state']=='human_reviewed_document_statement'
    with pytest.raises(ValueError,match='reviewed'):
        promote_candidate(db,c['id'],reviewer='independent_review',rationale='This is a sufficiently lengthy explanation for repeated review denial.')


def test_semantic_disagreement_is_not_legal_finding(db):
    e,a=case(db,'en','The invoice INV-A was paid in full on 20 January 2025.')
    _,b=case(db,'de','Die Rechnung INV-A wurde nicht bezahlt am 20. Januar 2025.')
    extract_source(db,source_id=a.id,subject_id=e.id,scope_key='INV-A')
    extract_source(db,source_id=b.id,subject_id=e.id,scope_key='INV-A')
    result=semantic_disagreements(db,e.id,'INV-A')
    assert len(result['candidate_pairs'])==1
    assert result['candidate_pairs'][0]['state']=='POTENTIAL_SEMANTIC_DISAGREEMENT_NOT_FACT'
    assert 'dates' in result['candidate_pairs'][0]['next_document'].lower()


@pytest.mark.asyncio
async def test_model_disabled_by_default(monkeypatch):
    monkeypatch.delenv('EVIDENCE_X_ALLOW_LOCAL_MODEL',raising=False)
    with pytest.raises(ValueError,match='DISABLED'):
        await local_model_proposals('The invoice was paid in full on 20 January 2025.','INV-A',model='test:small')


@pytest.mark.asyncio
async def test_model_restricted_to_loopback_and_source_anchoring(monkeypatch,db):
    monkeypatch.setenv('EVIDENCE_X_ALLOW_LOCAL_MODEL','1')
    excerpt='Invoice A was paid in full on 20 January 2025.'
    with pytest.raises(ValueError,match='loopback'):
        await local_model_proposals(excerpt,'INV-A',url='https://remote.example/api/generate',model='test')
    async def handler(req):
        assert req.url.host=='127.0.0.1'
        assert req.method=='POST'
        return httpx.Response(200,json={'response':json.dumps({'candidates':[
            {'quote':'HALLUCINATED bank transfer to private individual','predicate':'payment_status',
             'value':{'value':'paid'},'language':'en'},
            {'quote':excerpt,'predicate':'payment_status','value':{'value':'paid'},'language':'en'}
        ]})})
    proposals=await local_model_proposals(excerpt,'INV-A',url='http://127.0.0.1:11434/api/generate',
                                            model='test:small',transport=httpx.MockTransport(handler))
    assert len(proposals)==1 and proposals[0]['quote']==excerpt
    e,s=case(db,'model1',excerpt)
    response=__import__('app.semantic_v13',fromlist=['_store_candidates'])._store_candidates(db,s.id,e.id,'INV-A',proposals)
    assert response['count']==1 and response['candidates'][0]['state']=='pending_context'


def test_api_protected_by_reviewer_role(monkeypatch):
    # Original app middleware handles authorization even before a DB session begins.
    from fastapi.testclient import TestClient
    from app.api import app
    monkeypatch.setenv('EVIDENCE_X_API_KEY','test-api-key-over-24-characters-long')
    with TestClient(app) as client:
        assert client.post('/v13/documents/extract',json={'source_id':'none','subject_id':'none','scope_key':'CASE-001'}).status_code==401
        assert client.post('/v13/candidates/unknown/review',headers={'X-Evidence-Key':'test-api-key-over-24-characters-long'},json={'rationale':'An independently documented review rationale with enough specific words to meet minimum.'}).status_code in (404,422)


def test_cannot_associate_unrelated_passage_with_arbitrary_case(db):
    e,s=case(db,'scope_only','The invoice XYZ was paid in full as of 2025-01-20.')
    out=extract_source(db,source_id=s.id,subject_id=e.id,scope_key='INV-OTHER-999')
    assert out['candidates'][0]['scope_anchored'] is False
    assert out['candidates'][0]['state']=='pending_context'
    with pytest.raises(ValueError,match='SCOPE_NOT_ANCHORED'):
        promote_candidate(db,out['candidates'][0]['id'],reviewer='independent',
            rationale='I have read the actual source document but it does not mention the linked reference anywhere.')
    assert semantic_disagreements(db,e.id,'INV-OTHER-999')['candidate_pairs']==[]
