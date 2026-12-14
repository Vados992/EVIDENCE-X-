"""EVIDENCE-X v0.15: source -> candidate -> contradiction queue -> document request.

No automatic factual finding, payment inference, person identification or claim promotion.
Every result carries deterministic provenance and a human-review gate.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base, Entity, Source, now, uid
from .evidence import append_audit
from .intelligence_v12 import (
    HYPOTHESIS_TYPES, InvestigationHypothesis, create_hypothesis, hypothesis_report,
    SENSITIVE_SOURCE_STATUS,
)
from .security_v3 import CURRENT_ACTOR

VERSION = '0.15.0'
MAX_INPUT_SOURCES = 20
MAX_DOCUMENT_PAGES = 40
LIMIT_FINDINGS = 40
SCOPE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{2,149}$')


class EvidenceCycleReceipt(Base):
    __tablename__ = 'eie_cycle_receipts_v15'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    subject_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(150), nullable=False)
    hypothesis_id: Mapped[str] = mapped_column(ForeignKey('eie_hypotheses_v12.id'), nullable=False)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    report_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index('eie_cycle_subject_scope_v15','subject_id','scope_key'),)


def canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def get_receipt(db: Session, receipt_id: str) -> dict:
    row = db.get(EvidenceCycleReceipt, receipt_id)
    if row is None:
        raise ValueError('Investigation cycle not found')
    got = hashlib.sha256(row.report_json.encode('utf-8')).hexdigest()
    if got != row.report_sha256:
        raise ValueError('CYCLE_RECEIPT_INTEGRITY_FAILURE')
    report = json.loads(row.report_json)
    if report.get('kind') != 'EVIDENCE_X_HUMAN_GATED_RESEARCH_CYCLE':
        raise ValueError('Unknown investigation receipt format')
    return {'receipt_id':row.id,'sha256':row.report_sha256,'integrity':'PASS_LOCAL_SHA256',
            'report':report,'limitation':'Digest detects inconsistent local bytes, not administrator rewrites or legal authenticity.'}


def _hypothesis(db:Session, subject_id:str, scope_key:str, kind:str, question:str, target_id:str|None):
    # Safe repeat execution: one pending hypothesis per exact researcher question.
    existing=db.scalar(select(InvestigationHypothesis).where(
        InvestigationHypothesis.subject_id==subject_id,
        InvestigationHypothesis.reference==scope_key,
        InvestigationHypothesis.kind==kind,
        InvestigationHypothesis.question==question,
        InvestigationHypothesis.target_id==target_id,
        InvestigationHypothesis.state=='unverified_hypothesis'
    ).order_by(InvestigationHypothesis.created_at).limit(1))
    return existing or create_hypothesis(db,kind=kind,subject_id=subject_id,
                                         reference=scope_key,question=question,target_id=target_id)


def run_cycle(db: Session, *, subject_id:str, scope_key:str, source_ids:list[str],
              hypothesis_kind:str, question:str, target_id:str|None=None,
              max_pages:int=25, extractor=None, comparator=None) -> dict:
    """Run one bounded, on-demand local research cycle. Calls no external network.

    `extractor`/`comparator` allow deterministic dependency injection for testing.
    On a corrupt source, no candidates from that document are admitted.
    """
    if not db.get(Entity,subject_id):
        raise ValueError('Subject must be an existing reviewed-or-unreviewed entity')
    if target_id and not db.get(Entity,target_id):
        raise ValueError('Unknown target entity')
    if not SCOPE_RE.fullmatch(scope_key):
        raise ValueError('Exact project / contract / invoice reference required')
    if hypothesis_kind not in HYPOTHESIS_TYPES:
        raise ValueError('Unsupported hypothesis kind')
    if not 20<=len(question.strip())<=2000:
        raise ValueError('Neutral research question must contain 20–2000 characters')
    if not 1<=len(source_ids)<=MAX_INPUT_SOURCES or len(set(source_ids))!=len(source_ids):
        raise ValueError('Provide 1–20 unique source identifiers')
    if not 1<=max_pages<=MAX_DOCUMENT_PAGES:
        raise ValueError('Invalid page budget')

    if extractor is None:
        from .semantic_v13 import extract_source as extractor
    # The default comparator only considers sources selected by this cycle.
    # Reusing all persisted candidates for the same case could introduce
    # evidence from an unrelated or subsequently excluded source.
    default_comparator = comparator is None

    snapshot=[]
    counters={'processed_sources':0,'blocked_sources':0,'candidate_count':0,'partial_coverage':0}
    accepted_source_ids=[]
    for source_id in source_ids:
        item=db.get(Source,source_id)
        if item is None:
            snapshot.append({'source_id':source_id,'state':'NOT_FOUND','sha256':None})
            counters['blocked_sources']+=1
            continue
        actual=hashlib.sha256(item.payload).hexdigest()
        status={'source_id':source_id,'sha256':item.sha256,'provider':item.provider,
                'source_status':item.source_status,'media_type':item.media_type}
        if actual!=item.sha256:
            status['state']='SOURCE_INTEGRITY_FAILURE'
        elif item.source_status in SENSITIVE_SOURCE_STATUS:
            status['state']='NON_PRIMARY_SOURCE_EXCLUDED'
        else:
            try:
                # Failed extraction cannot leave behind partly-written proposals.
                with db.begin_nested():
                    result=extractor(db,source_id=source_id,subject_id=subject_id,
                                     scope_key=scope_key,max_pages=max_pages)
                status.update({'state':'EXTRACTED_UNREVIEWED','candidate_count':result['count'],
                               'candidate_previews':[
                                   {'id':c.get('id'),'predicate':c.get('predicate'),
                                    'value':c.get('value'),
                                    'quote_sha256':hashlib.sha256(c['quote'].encode('utf-8')).hexdigest()
                                       if isinstance(c.get('quote'),str) else None,
                                    'source_locator':c.get('source_locator'),
                                    'state':c.get('state','UNREVIEWED')}
                                   for c in result.get('candidates',[])[:LIMIT_FINDINGS]],
                               'whole_document_checked':result.get('whole_document_checked',False),
                               'coverage_warning':result.get('coverage_warning'),
                               'pdf_total_pages':result.get('pdf_total_pages'),
                               'pages_processed_count':len(result.get('pages_processed',[])),
                               'page_processing':result.get('pdf_processing'),
                               'candidate_ids':[x['id'] for x in result.get('candidates',[])][:60]})
                accepted_source_ids.append(source_id)
                counters['processed_sources']+=1
                counters['candidate_count']+=result['count']
                if not result.get('whole_document_checked',False):counters['partial_coverage']+=1
            except (ValueError,RuntimeError,TypeError,KeyError,ImportError) as exc:
                # Never silently treat parser failure as evidence of absence.
                status.update({'state':'UNSUPPORTED_OR_UNREADABLE','error_type':type(exc).__name__,
                               'detail':str(exc)[:160]})
        if status['state']!='EXTRACTED_UNREVIEWED':counters['blocked_sources']+=1
        snapshot.append(status)

    hypothesis=_hypothesis(db,subject_id,scope_key,hypothesis_kind,question.strip(),target_id)
    evidence= hypothesis_report(db,hypothesis.id)
    if default_comparator:
        from .semantic_v13 import SemanticCandidate
        from .eie_quality_v14 import compare_candidates, _source_ok
        rows=[]
        if accepted_source_ids:
            rows=list(db.scalars(select(SemanticCandidate).where(
                SemanticCandidate.subject_id==subject_id,
                SemanticCandidate.scope_key==scope_key,
                SemanticCandidate.source_id.in_(accepted_source_ids),
                SemanticCandidate.scope_anchored.is_(True)).limit(300)))
        verified_text_cache={}
        conflicts=compare_candidates(rows,source_ok=lambda row: _source_ok(db,row,verified_text_cache),
                                     limit=LIMIT_FINDINGS)
    else:
        conflicts=comparator(db,subject_id,scope_key,limit=LIMIT_FINDINGS)
    actions=[]
    for row in evidence['requirements']:
        if not row['fulfilled']:
            actions.append({'requirement':row['requirement'],
                            'document_to_request':row['next_document_to_request'],
                            'state':'MISSING_HUMAN_REVIEWED_PRIMARY_EVIDENCE',
                            'priority':'HIGH' if hypothesis_kind=='payment_continuity' else 'NORMAL'})
    for missing in conflicts.get('requires_dated_documents',[])[:15]:
        actions.append({'requirement':'clarify_effective_date',
                        'document_to_request':missing.get('next_document','Dated original document'),
                        'state':'CANDIDATE_DISAGREEMENT_REQUIRES_CONTEXT',
                        'priority':'NORMAL','candidate_ids':missing.get('candidate_ids',[])})
    report={
        'kind':'EVIDENCE_X_HUMAN_GATED_RESEARCH_CYCLE','version':VERSION,
        'subject_id':subject_id,'target_id':target_id,'scope_key':scope_key,
        'source_inventory':snapshot,'counts':counters,
        'comparison_scope':'selected_integrity_checked_source_ids_only',
        'hypothesis':{'id':hypothesis.id,'kind':hypothesis.kind,'question':hypothesis.question,
                      'state':hypothesis.state,'requirements':evidence['requirements'],
                      'coverage':evidence['coverage']},
        'semantic_review_queue':{
            'potential_disagreements':conflicts.get('candidates',[])[:LIMIT_FINDINGS],
            'needs_dated_documents':conflicts.get('requires_dated_documents',[])[:LIMIT_FINDINGS],
            'incomparable':conflicts.get('not_comparable',[])[:LIMIT_FINDINGS]},
        'document_requests':actions,
        'verdict':'NO_AUTOMATED_FACTUAL_FINDING_OR_ACCUSATION',
        'human_review_required':True,
        'limitations':[
            'Source bytes and hashes alone cannot authenticate external assertions or financial transfers.',
            'Extraction is intentionally narrow; no candidates does not mean the document contains no relevant evidence.',
            'Only specifically provided source IDs were checked; this is not a comprehensive search.',
            'Scanned PDFs, tables, annexes and language variants may require specialist extraction.',
            'Funding allocations, contractual value and procurement notices are not payment receipts.',
            'Independent review of dates, legal identity, jurisdiction and original document meaning is mandatory.'
        ]
    }
    frozen=canonical_json(report)
    digest=hashlib.sha256(frozen.encode('utf-8')).hexdigest()
    receipt=EvidenceCycleReceipt(subject_id=subject_id,scope_key=scope_key,
                                  hypothesis_id=hypothesis.id,report_json=frozen,
                                  report_sha256=digest,actor=CURRENT_ACTOR.get())
    db.add(receipt);db.flush()
    append_audit(db,'v15_evidence_cycle',{'cycle_id':receipt.id,'digest':digest,
                 'sources':len(source_ids),'candidates':counters['candidate_count'],
                 'verdict':'NO_AUTOMATED_FACTUAL_FINDING'},actor=CURRENT_ACTOR.get())
    return {'receipt_id':receipt.id,'sha256':digest,'report':report}
