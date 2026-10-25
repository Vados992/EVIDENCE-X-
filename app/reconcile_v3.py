"""Evidence-preserving cross-dataset reconciliation: exact IDs and human-review queue.

This does not turn contracts into payments or prove an influence relationship.
"""
import json
import re
from difflib import SequenceMatcher
from sqlalchemy import ForeignKey, String, Text, DateTime, Integer, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column, Session
from .db import Base, Entity, Source, RegistryIdentifier, uid, now
from .evidence import append_audit, encode

KINDS = {'project', 'contract', 'award', 'organisation_participation'}
IDENTITY = {'LEI', 'PIC', 'SIREN', 'SIRET', 'NIPC', 'CIF', 'VAT', 'COMPANIES_HOUSE', 'HRB', 'HRA'}

class RegistryRecord(Base):
    __tablename__ = 'canonical_records'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    external_id: Mapped[str] = mapped_column(String(150), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    legal_name: Mapped[str | None] = mapped_column(String(500))
    country: Mapped[str | None] = mapped_column(String(2))
    identifiers_json: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[str | None] = mapped_column(ForeignKey('entities.id'))
    project_ref: Mapped[str | None] = mapped_column(String(150))
    __table_args__ = (UniqueConstraint('source_id', 'kind', 'external_id', name='unique_canonical_record'),)

class RecordLink(Base):
    __tablename__ = 'record_links'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    left_id: Mapped[str] = mapped_column(ForeignKey('canonical_records.id'), nullable=False)
    right_id: Mapped[str] = mapped_column(ForeignKey('canonical_records.id'), nullable=False)
    signals_json: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(String(30), nullable=False, default='candidate')
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    evidence_source_id: Mapped[str | None] = mapped_column(ForeignKey('sources.id'))
    __table_args__ = (UniqueConstraint('left_id', 'right_id', name='unique_record_pair'),)


def verified_id_map(identifiers):
    if not isinstance(identifiers, dict):
        raise ValueError('identifiers must be an object')
    clean = {}
    for k,v in identifiers.items():
        key = k.strip().upper() if isinstance(k,str) else ''
        if key not in IDENTITY or not isinstance(v,str) or not re.fullmatch(r'[A-Za-z0-9\- /.]{2,100}',v):
            raise ValueError('Invalid identifier namespace/value')
        clean[key] = v.upper().strip()
    return clean


def import_record(db: Session, kind, external_id, source_id, identifiers, legal_name=None, country=None, project_ref=None):
    if kind not in KINDS or not 1 <= len(external_id) <= 150:
        raise ValueError('Invalid kind or document reference')
    src = db.get(Source, source_id)
    if src is None:
        raise ValueError('Source must exist; unsupported records cannot be imported')
    if project_ref is not None and (not isinstance(project_ref, str) or not re.fullmatch(r"[A-Za-z0-9_./:-]{1,150}", project_ref)):
        raise ValueError("Project reference must be a safe stable identifier")
    clean = verified_id_map(identifiers)
    if not clean and not legal_name:
        raise ValueError('At least one identifier or legal name required')
    existing = db.scalars(select(RegistryRecord).where(RegistryRecord.source_id == source_id,
                  RegistryRecord.kind == kind, RegistryRecord.external_id == external_id)).first()
    if existing:
        return {'record_id': existing.id, 'created': False}
    r = RegistryRecord(kind=kind, external_id=external_id, source_id=source_id,
                       identifiers_json=encode(clean), legal_name=(legal_name or '')[:500],
                       country=country.upper() if country else None, project_ref=project_ref)
    db.add(r);db.flush()
    append_audit(db, 'import_canonical_record', {'id':r.id,'source':source_id,'kind':kind})
    return {'record_id':r.id,'created':True,'source_origin':src.source_status}


def _norm(name):
    return re.sub(r'[^a-z0-9]', '', (name or '').casefold())


def suggest_links(db: Session, record_id: str):
    target = db.get(RegistryRecord, record_id)
    if not target:
        raise ValueError('Unknown record')
    others = db.scalars(select(RegistryRecord).where(RegistryRecord.id != record_id).limit(500)).all()
    out=[]
    target_ids = json.loads(target.identifiers_json)
    for other in others:
        ids=json.loads(other.identifiers_json)
        matches = [{'namespace': k, 'value': v} for k,v in target_ids.items() if ids.get(k) == v]
        project_match=bool(target.project_ref and target.project_ref == other.project_ref and
             {target.kind,other.kind} == {'project','organisation_participation'})
        name_ratio = SequenceMatcher(None, _norm(target.legal_name), _norm(other.legal_name)).ratio()
        if not matches and not project_match and ((target.kind != other.kind) or
             (target.country != other.country) or name_ratio < .9 or not target.legal_name):
            continue
        left,right=sorted((record_id,other.id))
        link=db.scalars(select(RecordLink).where(RecordLink.left_id==left,RecordLink.right_id==right)).first()
        if link is None:
            link=RecordLink(left_id=left,right_id=right,signals_json=encode({'exact_identifiers':matches,
                                         'name_similarity':round(name_ratio,3),'shared_project_reference':target.project_ref if project_match else None, 'source_a':target.source_id,
                                         'source_b':other.source_id}))
            db.add(link);db.flush()
            append_audit(db,'record_link_candidate',{'link':link.id, 'exact_ids':len(matches)})
        out.append({'link_id':link.id,'other_record_id':other.id,'state':link.state,
            'signals':json.loads(link.signals_json), 'basis':'exact_identifier' if matches else ('project_participation_reference' if project_match else 'name_only_review'),
            'warning':'Same organisation does not imply same financial transaction or contract causality.'})
    return out[:100]


def decide_link(db: Session, link_id, decision, evidence_source_id, rationale):
    link=db.get(RecordLink,link_id)
    if not link or link.state!='candidate':
        raise ValueError('Unknown or reviewed link')
    if decision not in ('same_organisation','separate','related_records'):
        raise ValueError('Invalid decision')
    if len(rationale.strip())<30:
        raise ValueError('30+ character rationale required')
    source=db.get(Source,evidence_source_id)
    if not source:
        raise ValueError('Independent source reference required')
    if source.source_status=='user_supplied_unverified':
        raise ValueError('Unreviewed researcher submission cannot independently confirm link')
    link.state='reviewed_' + decision
    link.evidence_source_id=source.id
    link.reviewer_note=rationale
    append_audit(db,'record_link_review',{'link_id':link_id,'state':link.state,'source':source.id})
    return {'id':link_id,'state':link.state, 'source_id':source.id}


def import_cordis_matches(db: Session, source_id: str, matches: list[dict]):
    """Bounded CORDIS schema extraction from official ZIP search hits. No inferred payments."""
    imported=[]
    for match in matches[:150]:
        row=match.get('record')
        if not isinstance(row,dict):
            continue
        project_id=str(row.get('projectID') or row.get('projectId') or row.get('id') or '').strip()
        if not re.fullmatch(r'\d{1,14}',project_id):
            continue
        organisation=str(row.get('name') or row.get('legalName') or '').strip()
        is_participation=bool('projectID' in row or 'projectId' in row)
        kind='organisation_participation' if is_participation else 'project'
        label=organisation if is_participation else str(row.get('title') or row.get('name') or '').strip()
        if not label:continue
        pic=str(row.get('pic') or row.get('PIC') or '').strip()
        ids={'PIC':pic} if re.fullmatch(r'\d{9}',pic) else {}
        unique_key=f'{project_id}:{match.get("file","")}:{match.get("row",0)}' if is_participation else project_id
        country=str(row.get('country') or '').upper()
        result=import_record(db,kind,unique_key,source_id,ids,legal_name=label,
                              country=country if re.fullmatch(r'[A-Z]{2}',country) else None, project_ref=project_id)
        imported.append({'record_id':result['record_id'],'kind':kind,'project_ref':project_id})
    return imported
