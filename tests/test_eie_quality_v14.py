"""Deterministic regression, SYNTHETIC ONLY. Not validation on live legal documents."""
from dataclasses import dataclass
import json
from app.eie_quality_v14 import compare_candidates, exact_dates

@dataclass
class C:
    id:str
    source_id:str
    subject_id:str
    scope_key:str
    predicate:str
    value_json:str
    quote:str
    scope_anchored:bool=True


def c(name,amount='paid',date='2025-05-05',currency=None,subject='comp-1',scope='INV-2025-100',anchored=True):
    v={'value':amount}
    if currency:v['currency']=currency
    q=f'Invoice {scope} was {amount} EUR 1200 on {date}.'
    return C(name,name,subject,scope,'payment_status',json.dumps(v),q,anchored)

def test_dates_are_explicit_and_unambiguous():
    assert exact_dates('Invoice of 12/05/2025 settled.')=={'2025-05-12'}
    assert exact_dates('Document signed 2025-05-05 and revised 2025-06-10.')=={'2025-05-05','2025-06-10'}
    assert exact_dates('Unknown date')==set()

def test_conflict_requires_exact_date_and_scope():
    a=c('one');b=c('two','unpaid')
    x=compare_candidates([a,b]);assert len(x['candidates'])==1
    assert x['candidates'][0]['review_state'].startswith('CANDIDATE_ONLY')
    b.quote=b.quote.replace('2025-05-05','2025-05-06')
    x=compare_candidates([a,b]);assert not x['candidates'] and len(x['not_comparable'])==1
    b.quote=b.quote.replace('2025-05-06','not dated')
    x=compare_candidates([a,b]);assert not x['candidates'] and len(x['requires_dated_documents'])==1

def test_currency_different_identity_or_bad_provenance_cannot_flag():
    a=c('a',amount='100.00',currency='EUR');b=c('b',amount='120.00',currency='USD')
    assert compare_candidates([a,b])['candidates']==[]
    b.value_json=json.dumps({'value':'120.00','currency':'EUR'})
    assert compare_candidates([a,b],source_ok=lambda item:item.id!='b')['candidates']==[]
    b.subject_id='another'
    assert compare_candidates([a,b])['candidates']==[]
    b.subject_id='comp-1';b.scope_anchored=False
    assert compare_candidates([a,b])['candidates']==[]

def test_same_source_and_same_value_not_disagreements():
    a=c('a');b=c('b');assert not compare_candidates([a,b])['candidates']
    b.value_json=json.dumps({'value':'unpaid'});b.source_id='a'
    assert not compare_candidates([a,b])['candidates']
