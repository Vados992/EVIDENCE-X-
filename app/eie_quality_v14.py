"""EVIDENCE-X v0.14: strict time-scoped disagreement review and missing-evidence plan.

Conservatively upgrades v0.13's candidate-pair matching: different document dates,
unknown temporal coverage or currencies must NEVER be called contradictions.
The outcome is a research QUEUE, not a verdict or an automatic change to evidence.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from itertools import combinations
from sqlalchemy import select
from sqlalchemy.orm import Session
from .db import Entity, Source
from . import semantic_v13 as semantic
SemanticCandidate = getattr(semantic, "SemanticCandidate", None)
source_segments = getattr(semantic, "source_segments", None)

ISO_DATE=re.compile(r'\b(20\d{2}-\d{2}-\d{2})\b')
EU_DATE=re.compile(r'\b(\d{1,2})[./](\d{1,2})[./](20\d{2})\b')
DOC_REQUESTS={
 'payment_status':[
    'Dated bank or treasury settlement confirmation, showing payer, payee, reference and value date',
    'Bank statement or payment ledger entry establishing whether an invoice was paid as of the same date',
    'Credit notes, refunds and amendments covering the disputed accounting date'],
 'contract_amount':[
    'Signed original and amendments showing the governing amount and effective date',
    'Invoice and purchase-order schedule for the matching currency, tax basis and time period'],
 'grant_allocation':[
    'Award decision and revisions with exact beneficiary, amount, currency and effective dates',
    'Financial implementation record; allocated budget does not prove cash settlement']}


def exact_dates(quote:str)->set[str]:
    """Only ISO and unambiguous European numeric date formats (no inferred chronology)."""
    found=set()
    for x in ISO_DATE.findall(quote):
        try:found.add(date.fromisoformat(x).isoformat())
        except ValueError:pass
    for day,month,year in EU_DATE.findall(quote):
        try:found.add(date(int(year),int(month),int(day)).isoformat())
        except ValueError:pass
    return found


def _source_ok(db:Session, rec:SemanticCandidate, cached:dict)->bool:
    page_no=1
    m=re.search(r'pdf:page:(\d+)',rec.locator or '')
    if m:page_no=int(m.group(1))
    cache_key=(rec.source_id,page_no)
    if cache_key not in cached:
        src=db.get(Source,rec.source_id)
        if not src or hashlib.sha256(src.payload).hexdigest()!=src.sha256:
            cached[cache_key]=False
        else:
            # Source-provided fragment must still occur in its preserved original text.
            try:
                text='\n'.join(x.text for x in source_segments(src,start_page=page_no,max_pages=1))
                cached[cache_key]=text
            except (ValueError,RuntimeError,TypeError):cached[cache_key]=False
    text=cached[cache_key]
    return isinstance(text,str) and rec.quote in text


def compare_candidates(rows, *, source_ok=lambda r: True, limit=80):
    """Pure comparator; quote/source integrity must be checked in source_ok callback."""
    conflicts,needs_date,incomparable=[],[],[]
    for left,right in combinations(rows,2):
        if len(conflicts)>=limit:break
        if left.source_id==right.source_id or left.subject_id!=right.subject_id or left.scope_key!=right.scope_key or left.predicate!=right.predicate:continue
        if not getattr(left,'scope_anchored',True) or not getattr(right,'scope_anchored',True):continue
        if not source_ok(left) or not source_ok(right):continue
        a=json.loads(left.value_json);b=json.loads(right.value_json)
        if a==b:continue
        if a.get('currency')!=b.get('currency'):
            incomparable.append({'candidate_ids':[left.id,right.id],'reason':'DIFFERENT_CURRENCY_NO_FX_INFERENCE'})
            continue
        dates_a=exact_dates(left.quote);dates_b=exact_dates(right.quote)
        if len(dates_a)!=1 or len(dates_b)!=1:
            needs_date.append({'candidate_ids':[left.id,right.id], 'reason':'MISSING_OR_AMBIGUOUS_EFFECTIVE_DATE',
              'next_document':'Dated settlement record or signed amendment establishing matching effective dates'})
            continue
        if dates_a!=dates_b:
            incomparable.append({'candidate_ids':[left.id,right.id],'reason':'DIFFERENT_EFFECTIVE_DATES','dates':[sorted(dates_a),sorted(dates_b)]})
            continue
        conflicts.append({'candidate_ids':[left.id,right.id], 'source_ids':[left.source_id,right.source_id],
            'same_effective_date':next(iter(dates_a)),'scope_key':left.scope_key,'predicate':left.predicate,
            'values':[a,b],'review_state':'CANDIDATE_ONLY_REQUIRES_CONTEXT_AND_HUMAN_REVIEW',
            'documents_to_request':DOC_REQUESTS.get(left.predicate,['Originals, revisions, and primary accounting records']),
            'not_proof_of_misconduct':True})
    return {'candidates':conflicts,'requires_dated_documents':needs_date[:80],
            'not_comparable':incomparable[:80], 'checked_records':len(rows),
            'state':'RESEARCH_LEADS_ONLY_NO_AUTOMATED_FINDINGS'}


def strict_disagreements(db:Session,subject_id:str,scope_key:str,*,limit:int=80)->dict:
    if not db.get(Entity,subject_id):raise ValueError('Unknown subject')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/-]{2,149}',scope_key):raise ValueError('Unsafe reference')
    if not 1<=limit<=100:raise ValueError('Limit out of range')
    rows=list(db.scalars(select(SemanticCandidate).where(SemanticCandidate.subject_id==subject_id,
        SemanticCandidate.scope_key==scope_key,SemanticCandidate.scope_anchored.is_(True)).limit(300)))
    source_cache={}
    answer=compare_candidates(rows,source_ok=lambda record:_source_ok(db,record,source_cache),limit=limit)
    answer.update({'subject_id':subject_id,'scope_key':scope_key})
    return answer
