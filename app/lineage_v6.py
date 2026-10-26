"""EVIDENCE-X v0.6 — documentary beneficiary resolution and payment continuity.

Evidence records describe what a *source says*. A source hash only establishes that
locally retained bytes have not changed; it does not establish a document's truth.
A grant, allocated budget, public tender or contract value is never a bank transfer.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import deque
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import Date, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base, Entity, FinancialRecord, RegistryIdentifier, Source, now, uid
from .evidence import append_audit
from .security_v3 import CURRENT_ACTOR

BENEFIT_KINDS = {'grant_award', 'ec_contribution', 'contract_value', 'budget_allocation'}
GLOBAL_IDS = {'LEI', 'PIC'}
COUNTRY_IDS = {'VAT', 'SIREN', 'SIRET', 'NIPC', 'NIF', 'CIF', 'HRB', 'HRA', 'COMPANIES_HOUSE'}


class FundingParticipation(Base):
    __tablename__ = 'funding_participations_v6'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    project_ref: Mapped[str] = mapped_column(String(150), nullable=False)
    participant_name: Mapped[str] = mapped_column(String(500), nullable=False)
    participant_country: Mapped[str | None] = mapped_column(String(2))
    participant_role: Mapped[str] = mapped_column(String(60), nullable=False)
    identifiers_json: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    source_locator: Mapped[str] = mapped_column(String(250), nullable=False)
    funding_kind: Mapped[str | None] = mapped_column(String(32))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    canonical_entity_id: Mapped[str | None] = mapped_column(ForeignKey('entities.id'))
    match_state: Mapped[str] = mapped_column(String(24), nullable=False, default='unresolved')
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    reviewer_actor: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[object] = mapped_column(Date(), default=date.today)
    __table_args__ = (UniqueConstraint('source_id','project_ref','source_locator',name='unique_v6_source_participation'),
                      Index('funding_v6_project', 'project_ref'),)


class PaymentContinuity(Base):
    __tablename__ = 'payment_continuity_v6'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    incoming_record_id: Mapped[str] = mapped_column(ForeignKey('financial_records.id'), nullable=False)
    outgoing_record_id: Mapped[str] = mapped_column(ForeignKey('financial_records.id'), nullable=False)
    attestation_source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    attestation_locator: Mapped[str] = mapped_column(String(250), nullable=False)
    shared_transaction_reference: Mapped[str] = mapped_column(String(150), nullable=False)
    state: Mapped[str] = mapped_column(String(32), default='proposed', nullable=False)
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    reviewer_actor: Mapped[str | None] = mapped_column(String(100))
    __table_args__ = (UniqueConstraint('incoming_record_id','outgoing_record_id',name='unique_v6_payment_pair'),)


def normalize_identifier(namespace: str, value: str, country: str | None = None) -> tuple[str,str,str]:
    """Explicit namespaces prevent false global matching across local registers."""
    ns = (namespace or '').upper().strip()
    if ns not in GLOBAL_IDS | COUNTRY_IDS:
        raise ValueError('Unsupported legal identifier namespace')
    if not isinstance(value, str):
        raise ValueError('Identifier value must be text')
    val = re.sub(r'[\s.-]', '', value).upper()
    jurisdiction = (country or '').upper().strip()
    if ns in GLOBAL_IDS:
        jurisdiction = 'ZZ'
        if ns == 'PIC' and not re.fullmatch(r'\d{9}', val):
            raise ValueError('PIC must be exactly nine digits')
        if ns == 'LEI':
            if not re.fullmatch(r'[A-Z0-9]{20}', val):
                raise ValueError('Invalid LEI length or characters')
            numeric = ''.join(str(ord(c)-55) if c.isalpha() else c for c in val)
            if int(numeric) % 97 != 1:
                raise ValueError('LEI checksum failure')
    else:
        if not re.fullmatch(r'[A-Z]{2}', jurisdiction):
            raise ValueError('National identifier requires ISO country scope')
        if not re.fullmatch(r'[A-Z0-9/]{4,100}', val):
            raise ValueError('Invalid national identifier')
        if ns == 'SIREN' and (jurisdiction != 'FR' or not re.fullmatch(r'\d{9}', val)):
            raise ValueError('SIREN must be French and nine digits')
        if ns == 'NIPC' and (jurisdiction != 'PT' or not re.fullmatch(r'\d{9}', val)):
            raise ValueError('NIPC must be Portuguese and nine digits')
        if ns in {'HRB', 'HRA'} and (jurisdiction != 'DE' or '/' not in val):
            raise ValueError('German commercial register identifiers require registering court scope and number')
    return ns, val, jurisdiction


def normalize_identifiers(identifiers: dict, country: str | None):
    if not isinstance(identifiers, dict) or len(identifiers) > 12:
        raise ValueError('Identifiers must be a bounded object')
    return [{'namespace': n, 'value': v, 'scope': c} for n,v,c in
            sorted(normalize_identifier(k, value, country) for k,value in identifiers.items())]


def money(value, kind: str, currency: str | None):
    if kind not in BENEFIT_KINDS:
        raise ValueError('Unsupported funding instrument; never interpret as actual payment')
    if not re.fullmatch(r'[A-Z]{3}', currency or ''):
        raise ValueError('ISO currency required')
    try:
        amount = Decimal(str(value))
    except (ValueError, InvalidOperation) as exc:
        raise ValueError('Invalid funding amount') from exc
    if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal('0.01')) or amount > Decimal('999999999999999999.99'):
        raise ValueError('Invalid funding amount precision/range')
    return amount


def register_participation(db: Session, *, project_ref: str, participant_name: str,
                           source_id: str, source_locator: str, identifiers: dict,
                           country: str | None = None, role='participant',
                           funding_kind: str | None = None, amount=None,
                           currency: str | None = None):
    """Store a source-backed public participation; never assume a grant was paid."""
    src = db.get(Source, source_id)
    if not src or src.source_status in {'user_supplied_unverified','synthetic_test_fixture'}:
        raise ValueError('Captured official-origin source required')
    if not re.fullmatch(r'[A-Za-z0-9_./:-]{1,150}', project_ref):
        raise ValueError('Invalid project or contract reference')
    if not 2 <= len(participant_name.strip()) <= 500 or not re.fullmatch(r'[A-Za-z0-9_./:#-]{1,250}', source_locator):
        raise ValueError('Participant and exact source locator required')
    if not re.fullmatch(r'[A-Za-z_-]{2,60}', role):
        raise ValueError('Invalid participant role')
    if country and not re.fullmatch(r'[A-Z]{2}', country):
        raise ValueError('Invalid country')
    ids=normalize_identifiers(identifiers, country)
    if amount is not None:
        amt=money(amount, funding_kind, currency)
    elif any(x is not None for x in (funding_kind,currency)):
        raise ValueError('Funding kind/currency require documented amount')
    else:
        amt=None
    existing=db.scalar(select(FundingParticipation).where(FundingParticipation.source_id==source_id,
         FundingParticipation.project_ref==project_ref,FundingParticipation.source_locator==source_locator))
    if existing:
        if (existing.participant_name != participant_name.strip() or existing.identifiers_json != json.dumps(ids,sort_keys=True) or
           existing.amount != amt or existing.funding_kind != funding_kind):
            raise ValueError('Conflicting data for same immutable source locator')
        return existing
    rec=FundingParticipation(project_ref=project_ref,participant_name=participant_name.strip(),
          participant_country=country,participant_role=role,identifiers_json=json.dumps(ids,sort_keys=True),
          source_id=source_id,source_locator=source_locator,funding_kind=funding_kind,amount=amt,currency=currency)
    db.add(rec);db.flush()
    append_audit(db,'v6_participation_recorded',{'record_id':rec.id,'source_id':source_id,'locator':source_locator})
    return rec


def beneficiary_candidates(db: Session, participation_id: str):
    rec=db.get(FundingParticipation, participation_id)
    if not rec:raise ValueError('Unknown participation')
    out=[]
    for i in json.loads(rec.identifiers_json):
        query=select(RegistryIdentifier).where(RegistryIdentifier.namespace==i['namespace'],
              RegistryIdentifier.value==i['value'])
        if i['scope']!='ZZ': query=query.where(RegistryIdentifier.country==i['scope'])
        for row in db.scalars(query.limit(100)):
            entity=db.get(Entity,row.entity_id)
            if entity and entity.kind=='organisation':
                out.append({'entity_id':entity.id,'entity_name':entity.name,'match_basis':i,
                            'identity_source_id':row.source_id,'resolution':'candidate_requires_review'})
    return list({(x['entity_id'],x['match_basis']['namespace']):x for x in out}.values())


def review_beneficiary(db: Session, participation_id: str, entity_id: str | None,
                       decision: str, rationale: str, reviewer: str):
    rec=db.get(FundingParticipation,participation_id)
    if not rec or rec.match_state!='unresolved':raise ValueError('Unknown or resolved participation')
    if decision not in {'accept','reject'} or len(rationale.strip())<30:
        raise ValueError('Decision and detailed reviewer rationale required')
    candidates=beneficiary_candidates(db,participation_id)
    if decision=='accept' and entity_id not in {x['entity_id'] for x in candidates}:
        raise ValueError('Recipient must have an exact, sourced identifier candidate')
    rec.match_state='reviewed_confirmed' if decision=='accept' else 'reviewed_rejected'
    rec.canonical_entity_id=entity_id if decision=='accept' else None
    rec.reviewer_note=rationale.strip();rec.reviewer_actor=reviewer
    append_audit(db,'v6_participation_identity_review',{'id':rec.id,'state':rec.match_state,
             'entity_id':rec.canonical_entity_id},actor=reviewer)
    return rec


def propose_payment_link(db: Session, incoming_id: str, outgoing_id: str,
                         attestation_source_id: str, locator: str, transaction_reference: str):
    a=db.get(FinancialRecord,incoming_id);b=db.get(FinancialRecord,outgoing_id)
    src=db.get(Source,attestation_source_id)
    if not a or not b or incoming_id==outgoing_id or not src or src.source_status in {'user_supplied_unverified','synthetic_test_fixture'}:
        raise ValueError('Valid distinct payment records and official corroborating source required')
    if a.instrument != 'actual_payment' or b.instrument != 'actual_payment':
        raise ValueError('Only documented actual payments can form a payment continuity chain')
    if a.to_id != b.from_id:
        raise ValueError('Payer/recipient must match at intermediate entity')
    if a.currency != b.currency:
        raise ValueError('No cross-currency inference without documented FX conversion')
    if a.effective_date and b.effective_date and a.effective_date > b.effective_date:
        raise ValueError('Payment chronology contradicts proposed continuity')
    if not re.fullmatch(r'[A-Za-z0-9_./:#-]{4,150}',transaction_reference) or not re.fullmatch(r'[A-Za-z0-9_./:#-]{3,250}',locator):
        raise ValueError('Exact transaction reference and source locator required')
    if a.review_state == 'rejected' or b.review_state=='rejected':
        raise ValueError('Rejected transaction cannot be traced')
    if db.scalar(select(PaymentContinuity).where(PaymentContinuity.incoming_record_id==incoming_id,
                  PaymentContinuity.outgoing_record_id==outgoing_id)):
        raise ValueError('Link already exists')
    link=PaymentContinuity(incoming_record_id=incoming_id,outgoing_record_id=outgoing_id,
          attestation_source_id=src.id,attestation_locator=locator,
          shared_transaction_reference=transaction_reference,state='proposed')
    db.add(link);db.flush()
    append_audit(db,'v6_payment_link_proposed',{'id':link.id,'source_id':src.id})
    return link


def review_payment_link(db: Session, link_id: str, decision: str, rationale: str, reviewer: str):
    link=db.get(PaymentContinuity,link_id)
    if not link or link.state!='proposed':raise ValueError('Unknown or already reviewed link')
    if decision not in {'support','reject'} or len(rationale.strip())<40:
        raise ValueError('Review decision and 40+ character rationale required')
    link.state='reviewed_supported' if decision=='support' else 'reviewed_rejected'
    link.reviewer_note=rationale.strip();link.reviewer_actor=reviewer
    append_audit(db,'v6_payment_continuity_reviewed',{'id':link.id,'state':link.state},actor=reviewer)
    return link


def trace_documented_payments(db: Session, start_id: str, end_id: str, *, max_steps=5):
    """No path without reviewed per-hop attestation; never connect grants to cash flows."""
    if not db.get(Entity,start_id) or not db.get(Entity,end_id) or start_id==end_id:
        raise ValueError('Two different known entities required')
    if not 1<=max_steps<=6: raise ValueError('Invalid search depth')
    pay_records=list(db.scalars(select(FinancialRecord).where(FinancialRecord.instrument=='actual_payment',
             FinancialRecord.review_state=='reviewed')))
    by_id={r.id:r for r in pay_records}
    approved=list(db.scalars(select(PaymentContinuity).where(PaymentContinuity.state=='reviewed_supported')))
    outgoing={}
    for link in approved:
        if link.incoming_record_id in by_id and link.outgoing_record_id in by_id:
            a,b=by_id[link.incoming_record_id],by_id[link.outgoing_record_id]
            if a.to_id==b.from_id and a.currency==b.currency:
                outgoing.setdefault(a.id,[]).append((b,link))
    results=[]
    for first in by_id.values():
        if first.from_id!=start_id:continue
        queue=deque([(first,[first],[],{first.id})])
        while queue and len(results)<25:
            last,chain,attestations,used=queue.popleft()
            if last.to_id==end_id:
                source_ids={r.source_id for r in chain}|{l.attestation_source_id for l in attestations}
                sources=[db.get(Source, sid) for sid in sorted(source_ids)]
                integrity=all(s and hashlib.sha256(s.payload).hexdigest()==s.sha256 for s in sources)
                results.append({'status':'reviewed_documentary_payment_sequence' if integrity else 'integrity_failure',
                  'payment_records':[{'record_id':r.id,'from_id':r.from_id,'to_id':r.to_id,
                     'amount':str(Decimal(str(r.amount)).quantize(Decimal('0.01'))),'currency':r.currency,'reference':r.reference,
                     'date':r.effective_date,'source_id':r.source_id,'source_locator':r.source_locator} for r in chain],
                  'continuity_evidence':[{'link_id':l.id,'attestation_source_id':l.attestation_source_id,
                     'locator':l.attestation_locator,'reference':l.shared_transaction_reference,
                     'reviewer':l.reviewer_actor} for l in attestations],
                  'source_sha256':{s.id:s.sha256 for s in sources if s},
                  'caveat':'Documentary continuity reviewed, not proof of identical monetary units, beneficial ownership or misconduct.'})
                continue
            if len(chain)>=max_steps:continue
            for next_record,link in outgoing.get(last.id,[]):
                if next_record.id not in used:
                    queue.append((next_record,chain+[next_record],attestations+[link],used|{next_record.id}))
    return {'status':('documented_path_found' if any(x['status']=='reviewed_documentary_payment_sequence' for x in results) else
                      ('SOURCE_INTEGRITY_FAILURE' if results else 'NO_DOCUMENTED_PAYMENT_CONTINUITY')),
            'paths':results,'excluded_instruments':['grant_award','procurement_award','contract_value','budget_allocation','declared_interest'],
            'warning':'No path is not proof no transaction occurred; missing records must be disclosed.'}


def beneficiary_dossier(db: Session, project_ref: str):
    if not re.fullmatch(r'[A-Za-z0-9_./:-]{1,150}',project_ref):raise ValueError('Invalid project reference')
    recs=list(db.scalars(select(FundingParticipation).where(FundingParticipation.project_ref==project_ref)))
    participants=[];used_sources=set()
    for r in recs:
        src=db.get(Source,r.source_id)
        valid=bool(src and hashlib.sha256(src.payload).hexdigest()==src.sha256)
        used_sources.add(r.source_id)
        participants.append({'id':r.id,'name':r.participant_name,'role':r.participant_role,
             'identifiers':json.loads(r.identifiers_json),'country':r.participant_country,
             'amount':str(r.amount) if r.amount is not None else None,'currency':r.currency,
             'funding_kind':r.funding_kind,'source_id':r.source_id,'source_locator':r.source_locator,
             'source_integrity':valid,'entity_id':r.canonical_entity_id if r.match_state=='reviewed_confirmed' else None,
             'match_state':r.match_state})
    evidence=[{'source_id':s.id,'sha256':s.sha256,'origin':s.source_url,'status':s.source_status} for sid in sorted(used_sources) if (s:=db.get(Source,sid))]
    return {'project_ref':project_ref,'participants':participants,'sources':evidence,
            'integrity':('NO_RECORDS' if not participants else ('PASS' if all(p['source_integrity'] for p in participants) else 'FAIL')),
            'status':'recorded_source_assertions_not_payments',
            'limitations':['Source integrity does not prove legal ownership or payment.',
                           'Identity requires explicit reviewer approval and exact registered identifiers.',
                           'No criminal liability, conflict of interest or influence is inferred.']}
