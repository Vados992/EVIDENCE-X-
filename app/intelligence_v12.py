"""EVIDENCE-X Evidence Intelligence Engine v0.12.

Deterministic, provenance-preserving investigative *suggestions*, never adjudication.
No NLP output, graph proximity or same-name match upgrades a factual conclusion.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from itertools import combinations

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base, Entity, Source, RegistryIdentifier, now, uid
from .reconcile_v3 import RegistryRecord
from .evidence import append_audit
from .security_v3 import CURRENT_ACTOR

PREDICATES = frozenset({'payment_amount','payment_status','invoice_amount',
    'contract_amount','contract_party','grant_allocation','legal_identifier',
    'ownership_assertion','delivery_quantity','appointment','statement'})
SINGLE_VALUED = frozenset({'payment_amount','payment_status','invoice_amount',
    'contract_amount','delivery_quantity'})
HYPOTHESIS_TYPES = frozenset({'corporate_identity','procurement_execution',
    'payment_continuity','ownership_link','conflict_of_interest'})
REQUIREMENTS = {
    'corporate_identity': [
        ('registry_extract','Obtain a current dated corporate register extract for each legal entity'),
        ('unique_identifier','Obtain official registration numbers including jurisdiction; compare LEI/PIC where present'),
        ('identity_review','Independent human reviewer checks name changes, dates and registration authority')],
    'procurement_execution': [
        ('signed_contract','Obtain original signed contract and applicable annexes/amendments'),
        ('purchase_order','Obtain order with exact contracting entities, dates and reference'),
        ('invoice','Obtain itemized invoice issued to the specific public purchaser'),
        ('delivery_acceptance','Obtain delivery/acceptance or reconciliation record'),
        ('payment_confirmation','Obtain official settlement ledger or payment confirmation for that invoice')],
    'payment_continuity': [
        ('paid_invoice','Obtain the paid invoice identifying a legal payee, transaction and amount'),
        ('bank_or_treasury_confirmation','Obtain authorized bank/treasury settlement proof and value date'),
        ('beneficiary_identity','Verify receiving legal entity using original register evidence'),
        ('next_transfer_proof','Obtain separate outbound payment documentation with payer/payee identities'),
        ('continuity_attestation','Obtain independent attestation linking individual adjacent transactions')],
    'ownership_link': [
        ('corporate_filing','Obtain original subsidiary/ownership filing covering the asserted period'),
        ('beneficial_owner_record','Obtain lawfully accessible beneficial-owner record if legally relevant'),
        ('ownership_dates','Establish effective dates and percentages where supplied'),
        ('independent_review','Human reviewer checks document scope and jurisdiction')],
    'conflict_of_interest': [
        ('interest_declaration','Obtain authentic, dated interest declaration for relevant decision-maker'),
        ('decision_record','Obtain official decision, authority and timing'),
        ('relationship_evidence','Verify relationship and any relevant financial interest at the time'),
        ('legal_standard_review','Independent counsel reviews applicable conflict-of-interest legal standards')],
}
SENSITIVE_SOURCE_STATUS = {'user_supplied_unverified','synthetic_test_fixture','reference_only',
                           'metadata_only','bibliography_only','unverified'}


class EvidenceAssertion(Base):
    __tablename__ = 'eie_assertions_v12'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    subject_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    predicate: Mapped[str] = mapped_column(String(50), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(150), nullable=False)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
    country: Mapped[str | None] = mapped_column(String(2))
    valid_from: Mapped[str | None] = mapped_column(String(10))
    valid_to: Mapped[str | None] = mapped_column(String(10))
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    source_locator: Mapped[str] = mapped_column(String(250), nullable=False)
    supporting_quote: Mapped[str | None] = mapped_column(Text)
    quote_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    review_state: Mapped[str] = mapped_column(String(24), nullable=False, default='proposed')
    proposed_by: Mapped[str] = mapped_column(String(100),nullable=False,default='system')
    reviewer: Mapped[str | None] = mapped_column(String(100))
    rationale: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    __table_args__ = (UniqueConstraint('subject_id','predicate','scope_key','source_id','source_locator',
                                      name='unique_eie_assertion_origin'),
                      Index('eie_v12_scope','subject_id','scope_key'))


class InvestigationHypothesis(Base):
    __tablename__ = 'eie_hypotheses_v12'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    target_id: Mapped[str | None] = mapped_column(ForeignKey('entities.id'))
    reference: Mapped[str] = mapped_column(String(150), nullable=False)
    question: Mapped[str] = mapped_column(String(2000), nullable=False)
    state: Mapped[str] = mapped_column(String(40), nullable=False, default='unverified_hypothesis')
    proposed_by: Mapped[str] = mapped_column(String(100),nullable=False,default='system')
    reviewer: Mapped[str | None] = mapped_column(String(100))
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class HypothesisEvidence(Base):
    __tablename__ = 'eie_hypothesis_evidence_v12'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    hypothesis_id: Mapped[str] = mapped_column(ForeignKey('eie_hypotheses_v12.id'), nullable=False)
    requirement: Mapped[str] = mapped_column(String(70), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    locator: Mapped[str] = mapped_column(String(250), nullable=False)
    supporting_quote: Mapped[str | None] = mapped_column(Text)
    quote_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    review_state: Mapped[str] = mapped_column(String(24), nullable=False, default='proposed')
    proposed_by: Mapped[str] = mapped_column(String(100),nullable=False,default='system')
    reviewer: Mapped[str | None] = mapped_column(String(100))
    rationale: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint('hypothesis_id','requirement','source_id','locator',
                                      name='unique_eie_hypothesis_support'),)


def _canonical(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _date(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        if len(value) != 10 or date.fromisoformat(value).isoformat() != value:
            raise ValueError()
        return value
    except (ValueError, TypeError) as exc:
        raise ValueError('Date must be valid YYYY-MM-DD') from exc


def _verified_source(db: Session, source_id: str) -> Source:
    source = db.get(Source, source_id)
    if source is None:
        raise ValueError('Source object missing')
    if hashlib.sha256(source.payload).hexdigest() != source.sha256:
        raise ValueError('SOURCE_INTEGRITY_FAILURE')
    return source


class _VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style'): self.skip += 1
    def handle_endtag(self, tag):
        if tag in ('script','style') and self.skip: self.skip -= 1
    def handle_data(self, text):
        if not self.skip: self.parts.append(text)


def _source_text(source: Source) -> str | None:
    raw = source.payload
    # Keep bounded parsing; unavailable formats require manual source review.
    if len(raw) > 12_000_000: return None
    media = source.media_type.lower()
    if media in ('text/plain','text/csv','application/json','application/xml','text/xml'):
        return raw.decode('utf-8-sig', errors='replace')
    if 'html' in media:
        parser = _VisibleHTML()
        parser.feed(raw.decode('utf-8', errors='replace'))
        return ' '.join(parser.parts)
    if media == 'application/pdf' and raw.startswith(b'%PDF-'):
        from pypdf import PdfReader
        try:
            reader=PdfReader(io.BytesIO(raw), strict=False)
            if len(reader.pages) > 120: return None
            return ' '.join(page.extract_text() or '' for page in reader.pages)
        except Exception:
            return None
    return None


def verified_quote(source: Source, quote: str | None) -> bool:
    if not quote or not 12 <= len(quote.strip()) <= 1000:
        return False
    normalize = lambda s: re.sub(r'\s+',' ',html.unescape(s)).casefold().strip()
    expected=normalize(quote)
    txt = _source_text(source)
    if txt is not None:
        return expected in normalize(txt)
    # Long original PDFs require page-by-page verification; no silent truncation.
    if (source.media_type.split(';')[0].lower().strip()=='application/pdf'
            and source.payload.startswith(b'%PDF-') and len(source.payload)<=12_000_000):
        try:
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(source.payload),strict=False)
            if len(reader.pages)>500:return False
            for page in reader.pages:
                if expected in normalize(page.extract_text() or ''):
                    return True
        except Exception:
            return False
    return False

def _value(predicate: str, value: dict) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get('value'), (str,int,float)):
        raise ValueError('Structured value with a scalar value is required')
    if len(value) > 5 or len(str(value['value'])) > 300:
        raise ValueError('Unexpected or oversized value structure')
    allowed = {'value','currency','unit','namespace','jurisdiction'}
    if set(value) - allowed:
        raise ValueError('Unsupported value fields')
    out = {k: str(v).strip() for k,v in value.items()}
    if predicate in {'payment_amount','invoice_amount','contract_amount','grant_allocation'}:
        if not re.fullmatch(r'[A-Z]{3}',out.get('currency','')):
            raise ValueError('Currency ISO code required for monetary value')
        try:
            amount=Decimal(out['value'])
        except InvalidOperation as exc:
            raise ValueError('Invalid monetary value') from exc
        if not amount.is_finite() or amount < 0 or amount > Decimal('999999999999999999.99'):
            raise ValueError('Invalid monetary range')
        if amount != amount.quantize(Decimal('.01')):
            raise ValueError('More than two monetary decimals')
        out['value'] = str(amount.quantize(Decimal('.01')))
    if predicate == 'payment_status':
        if out['value'] not in ('paid','unpaid','cancelled','partially_paid','pending'):
            raise ValueError('Invalid settlement status')
    return out


def assert_record(db: Session, *, subject_id: str, predicate: str, scope_key: str, value: dict,
                  source_id: str, source_locator: str, supporting_quote: str | None = None,
                  valid_from: str | None = None, valid_to: str | None = None,
                  country: str | None = None) -> EvidenceAssertion:
    if not db.get(Entity,subject_id): raise ValueError('Unknown entity')
    if predicate not in PREDICATES: raise ValueError('Unsupported predicate')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/-]{2,149}', scope_key):
        raise ValueError('Exact contract/invoice/project scope key required')
    if not 3 <= len(source_locator.strip()) <= 250: raise ValueError('Source page, row or field locator required')
    a,b=_date(valid_from),_date(valid_to)
    if a and b and a>b: raise ValueError('Invalid temporal interval')
    if country and not re.fullmatch('[A-Z]{2}', country): raise ValueError('Invalid jurisdiction')
    src=_verified_source(db,source_id)
    val=_canonical(_value(predicate,value))
    old=db.scalar(select(EvidenceAssertion).where(EvidenceAssertion.subject_id==subject_id,
         EvidenceAssertion.predicate==predicate,EvidenceAssertion.scope_key==scope_key,
         EvidenceAssertion.source_id==source_id,EvidenceAssertion.source_locator==source_locator))
    if old:
        if old.value_json!=val or old.supporting_quote!=(supporting_quote or None):
            raise ValueError('Conflicting immutable source assertion; add new source version')
        return old
    item=EvidenceAssertion(subject_id=subject_id,predicate=predicate,scope_key=scope_key,
        value_json=val,source_id=source_id,source_locator=source_locator.strip(),
        supporting_quote=supporting_quote or None,quote_verified=verified_quote(src,supporting_quote),
        valid_from=a,valid_to=b,country=country,proposed_by=CURRENT_ACTOR.get())
    db.add(item);db.flush()
    append_audit(db,'eie_assertion_proposed',{'id':item.id,'source':src.id,'digest':src.sha256})
    return item


def _review_record(db: Session, record, *, decision: str, reviewer: str, rationale: str):
    if record.review_state != 'proposed': raise ValueError('Record has already been reviewed')
    if decision not in ('accept','reject'): raise ValueError('Invalid review decision')
    if len(rationale.strip()) < 40: raise ValueError('Independent reviewer rationale must be at least 40 characters')
    src=_verified_source(db,record.source_id)
    if decision=='accept':
        if src.source_status in SENSITIVE_SOURCE_STATUS:
            raise ValueError('Reference/synthetic/unverified source cannot be accepted as primary evidence')
        if not record.quote_verified:
            raise ValueError('Supporting quote absent or not found in original; cannot accept')
        if record.proposed_by==reviewer:
            raise ValueError('Reviewer conflict')
    record.review_state='reviewed_supported' if decision=='accept' else 'reviewed_rejected'
    record.reviewer=reviewer;record.rationale=rationale.strip()
    append_audit(db,'eie_human_review',{'id':record.id,'decision':decision,'source_id':record.source_id},actor=reviewer)
    return record


def review_assertion(db:Session, assertion_id:str, **kwargs):
    item=db.get(EvidenceAssertion,assertion_id)
    if item is None: raise ValueError('Unknown assertion')
    return _review_record(db,item,**kwargs)


def _overlap(a:EvidenceAssertion,b:EvidenceAssertion):
    if not all([a.valid_from,a.valid_to,b.valid_from,b.valid_to]):return None
    return max(a.valid_from,b.valid_from)<=min(a.valid_to,b.valid_to)


def candidate_contradictions(db: Session, subject_id: str, limit=100) -> dict:
    if not db.get(Entity,subject_id):raise ValueError('Unknown subject')
    if not 1<=limit<=300:raise ValueError('Limit exceeded')
    records=list(db.scalars(select(EvidenceAssertion).where(EvidenceAssertion.subject_id==subject_id,
                EvidenceAssertion.review_state!='reviewed_rejected').order_by(EvidenceAssertion.id).limit(1000)))
    groups={}
    for r in records:
        if r.predicate not in SINGLE_VALUED:continue
        groups.setdefault((r.predicate,r.scope_key,r.country),[]).append(r)
    out=[];missing_time=[]
    for (predicate,scope,country),items in groups.items():
        for left,right in combinations(items,2):
            if left.source_id == right.source_id:continue
            va,vb=json.loads(left.value_json),json.loads(right.value_json)
            if va.get('currency')!=vb.get('currency') or va.get('unit')!=vb.get('unit'):
                continue  # incomparable basis, not contradiction
            if va['value']==vb['value']:continue
            time=_overlap(left,right)
            if time is None:
                if len(missing_time)<limit:
                    missing_time.append({'assertions':[left.id,right.id],'scope_key':scope,
                       'reason':'Temporal coverage incomplete; obtain dated documents before contradiction review'})
                continue
            if time is False:continue
            out.append({'type':'potential_document_disagreement','assertions':[left.id,right.id],
                'source_ids':[left.source_id,right.source_id], 'predicate':predicate,'scope_key':scope,
                'values':[va,vb], 'review_states':[left.review_state,right.review_state],
                'conclusion':'candidate_only_requires_human_comparison_of_document_versions'})
            if len(out)>=limit:break
        if len(out)>=limit:break
    return {'subject_id':subject_id,'candidates':out,
      'missing_temporal_scope':missing_time,
      'warning':'Different sources may describe amendments, accounting views or errors. Never infer wrongdoing from a mismatch.'}


def create_hypothesis(db:Session,*,kind:str,subject_id:str,reference:str,question:str,
                     target_id:str|None=None)->InvestigationHypothesis:
    if kind not in HYPOTHESIS_TYPES:raise ValueError('Unsupported hypothesis class')
    if not db.get(Entity,subject_id) or (target_id and not db.get(Entity,target_id)):
        raise ValueError('Unknown legal entity')
    if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._:/-]{2,149}',reference):
        raise ValueError('Exact case/contract/project reference required')
    if not 20<=len(question.strip())<=2000:raise ValueError('A neutral, testable question is required')
    hypothesis=InvestigationHypothesis(kind=kind,subject_id=subject_id,target_id=target_id,
             reference=reference,question=question.strip(),proposed_by=CURRENT_ACTOR.get())
    db.add(hypothesis);db.flush()
    append_audit(db,'eie_hypothesis_created',{'id':hypothesis.id,'kind':kind,'reference':reference})
    return hypothesis


def attach_evidence(db:Session,*,hypothesis_id:str,requirement:str,source_id:str,
                    locator:str,supporting_quote:str|None=None):
    hypothesis=db.get(InvestigationHypothesis,hypothesis_id)
    if not hypothesis:raise ValueError('Hypothesis not found')
    if requirement not in dict(REQUIREMENTS[hypothesis.kind]):
        raise ValueError('Unknown requirement for hypothesis type')
    if not 3<=len(locator.strip())<=250:raise ValueError('Source locator required')
    source=_verified_source(db,source_id)
    old=db.scalar(select(HypothesisEvidence).where(HypothesisEvidence.hypothesis_id==hypothesis_id,
          HypothesisEvidence.requirement==requirement,HypothesisEvidence.source_id==source_id,
          HypothesisEvidence.locator==locator))
    if old:return old
    rec=HypothesisEvidence(hypothesis_id=hypothesis_id,requirement=requirement,source_id=source_id,
          locator=locator.strip(),supporting_quote=supporting_quote or None,
          quote_verified=verified_quote(source,supporting_quote),proposed_by=CURRENT_ACTOR.get())
    db.add(rec);db.flush()
    append_audit(db,'eie_evidence_attached',{'id':rec.id,'hypothesis':hypothesis_id,'source':source_id})
    return rec


def review_evidence(db:Session,evidence_id:str,**kwargs):
    rec=db.get(HypothesisEvidence,evidence_id)
    if rec is None:raise ValueError('Unknown evidence attachment')
    return _review_record(db,rec,**kwargs)


def review_hypothesis(db:Session,hypothesis_id:str,*,decision:str,reviewer:str,rationale:str):
    rec=db.get(InvestigationHypothesis,hypothesis_id)
    if rec is None:raise ValueError('Unknown hypothesis')
    if rec.state!='unverified_hypothesis':raise ValueError('Hypothesis already reviewed')
    if reviewer==rec.proposed_by:raise ValueError('Investigator cannot independently review own hypothesis')
    if decision not in ('close_unsubstantiated','escalate_to_legal_review'):
        raise ValueError('Hypotheses cannot be automatically declared true or criminally proven')
    if len(rationale.strip()) < 60:raise ValueError('Independent written review required')
    if decision=='escalate_to_legal_review' and any(not item['fulfilled'] for item in hypothesis_report(db,hypothesis_id)['requirements']):
        raise ValueError('Cannot escalate: required documentary support remains missing')
    rec.state=decision;rec.reviewer=reviewer;rec.reviewer_note=rationale.strip()
    append_audit(db,'eie_hypothesis_review',{'id':rec.id,'decision':decision},actor=reviewer)
    return rec


def hypothesis_report(db:Session,hypothesis_id:str) -> dict:
    hypothesis=db.get(InvestigationHypothesis,hypothesis_id)
    if not hypothesis:raise ValueError('Hypothesis not found')
    items=list(db.scalars(select(HypothesisEvidence).where(HypothesisEvidence.hypothesis_id==hypothesis_id)))
    requirements=[]
    for key,instruction in REQUIREMENTS[hypothesis.kind]:
        candidates=[x for x in items if x.requirement==key]
        checks=[]
        for it in candidates:
            source=db.get(Source,it.source_id)
            valid=bool(source and hashlib.sha256(source.payload).hexdigest()==source.sha256)
            checks.append({'evidence_id':it.id,'source_id':it.source_id,'source_sha256':source.sha256 if source else None,
               'source_url':source.source_url if source else None,'locator':it.locator,
               'quote_verified':it.quote_verified,'review_state':it.review_state,
               'integrity':('pass' if valid else 'failure')})
        fulfilled=any(x['review_state']=='reviewed_supported' and x['integrity']=='pass' for x in checks)
        requirements.append({'requirement':key,'fulfilled':fulfilled,'sources':checks,
          'next_document_to_request':None if fulfilled else instruction})
    missing=[x['next_document_to_request'] for x in requirements if not x['fulfilled']]
    return {'hypothesis_id':hypothesis.id,'kind':hypothesis.kind,'subject_id':hypothesis.subject_id,
      'target_id':hypothesis.target_id,'reference':hypothesis.reference,'question':hypothesis.question,
      'state':hypothesis.state,'requirements':requirements,'missing_documents':missing,
      'coverage':{'requirements_fulfilled':len(requirements)-len(missing),'requirements_total':len(requirements)},
      'automatic_conclusion':'NO_ADJUDICATION; DOCUMENTARY_CHECKLIST_ONLY',
      'limitations':'Source hashes attest to locally held bytes, not issuer authenticity, truth, legal admissibility or wrongdoing.'}


def comparable_id_suggestions(db:Session,entity_id:str,limit=100):
    """Suggest exact-ID joins across independent official record snapshots.

    A unique entity-id table cannot contain two owners for the same canonical ID;
    compare independent, not-yet-reviewed canonical records instead.
    """
    if not db.get(Entity,entity_id):raise ValueError('Unknown entity')
    if not 1<=limit<=100:raise ValueError('Limit out of range')
    ids=list(db.scalars(select(RegistryIdentifier).where(RegistryIdentifier.entity_id==entity_id).limit(100)))
    result=[];warnings=[]
    for identifier in ids:
        if identifier.namespace in {'HRB','HRA'}:
            warnings.append('German HRB/HRA requires registering court: number alone does not identify a German company')
            continue
        official_key=identifier.namespace.upper()
        for rec in db.scalars(select(RegistryRecord).limit(2000)):
            try:
                keys=json.loads(rec.identifiers_json)
            except (ValueError,TypeError):continue
            if not isinstance(keys,dict):continue
            other=str(keys.get(official_key,'')).strip().upper()
            if not other or other!=identifier.value.upper():continue
            if official_key not in {'LEI','PIC'} and identifier.country!=rec.country:continue
            if rec.entity_id==entity_id:continue
            src1=db.get(Source,identifier.source_id);src2=db.get(Source,rec.source_id)
            if not src1 or not src2 or any(hashlib.sha256(src.payload).hexdigest()!=src.sha256 for src in (src1,src2)):
                continue
            result.append({'record_id':rec.id,'candidate_entity_id':rec.entity_id,
                 'name_as_reported':rec.legal_name,'jurisdiction':rec.country,
                 'namespace':official_key,'exact_identifier':identifier.value,
                 'source_ids':[identifier.source_id,rec.source_id],
                 'state':'candidate_human_review_required'})
            if len(result)>=limit:break
        if len(result)>=limit:break
    return {'entity_id':entity_id,'exact_id_candidates':result,'warnings':warnings,
      'note':'Exact identifiers are documentary leads only; legal-entity sameness, dates and ownership need review.'}


def intelligence_scan(db:Session,entity_id:str,max_findings:int=50)->dict:
    """Read-only autonomous suggestion pass over source-backed financial records.

    Generates *testable questions* only. No claims, identities or payments are
    created/approved by this procedure; investigator must open a case explicitly.
    """
    from .db import FinancialRecord
    if not db.get(Entity,entity_id):raise ValueError('Unknown entity')
    if not 1<=max_findings<=100:raise ValueError('Invalid maximum findings')
    monetary=list(db.scalars(select(FinancialRecord).where(
        (FinancialRecord.from_id==entity_id)|(FinancialRecord.to_id==entity_id))
        .order_by(FinancialRecord.id).limit(1000)))
    suggestions=[];origin_problems=[]
    for rec in monetary:
        src=db.get(Source,rec.source_id)
        if not src or hashlib.sha256(src.payload).hexdigest()!=src.sha256:
            origin_problems.append({'financial_record_id':rec.id,'status':'SOURCE_INTEGRITY_FAILURE'})
            continue
        if src.source_status in SENSITIVE_SOURCE_STATUS:
            origin_problems.append({'financial_record_id':rec.id,'status':'UNVERIFIED_OR_REFERENCE_ONLY_SOURCE'})
            continue
        if rec.instrument not in {'procurement_award','contract_value','grant_award','ec_contribution',
                                  'budget_allocation','actual_payment'}:
            continue
        # An award or grant is not a bank settlement. A reported payment is still
        # not a verified onward remittance to any beneficial owner.
        requirement='procurement_execution' if rec.instrument!='actual_payment' else 'payment_continuity'
        key=rec.reference
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/-]{2,149}', key):
            continue  # unstructured source reference needs manual normalization
        question=(f'Which original orders, invoices and treasury settlement records establish '
                  f'the execution of reference {key}?'
                  if requirement=='procurement_execution' else
                  f'Which authenticated transfer records establish continuity beyond payment reference {key}?')
        suggestions.append({'origin_record_id':rec.id,'source_id':src.id,
          'source_sha256':src.sha256,'source_locator':rec.source_locator,
          'type':requirement,'reference':key,'subject_id':entity_id,
          'target_id':rec.to_id if rec.from_id==entity_id else rec.from_id,
          'instrument_as_reported':rec.instrument,'amount_as_reported':str(rec.amount),
          'currency':rec.currency,'review_state':rec.review_state,
          'question':question,
          'why':'This source describes an award/commitment, not verified settlement.'
                if requirement=='procurement_execution' else
                'This source describes a payment record, not a documented onward chain.',
          'missing_document_categories':[k for k,_ in REQUIREMENTS[requirement]],
          'status':'UNVERIFIED_RESEARCH_HYPOTHESIS_SUGGESTION'})
        if len(suggestions)>=max_findings:break
    return {'subject_id':entity_id,
      'contradictions':candidate_contradictions(db,entity_id,limit=max_findings),
      'identity_candidates':comparable_id_suggestions(db,entity_id,limit=max_findings),
      'suggested_hypotheses':suggestions,
      'source_problems':origin_problems,
      'note':'Read-only source-backed research suggestions: no automatic truth labels, ownership merges, guilt conclusions or money-transfer links.'}
