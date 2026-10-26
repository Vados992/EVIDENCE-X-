"""EVIDENCE-X v0.7 — real-source documentary control case, NOT an accusation.

Fetch original GLEIF legal-entity JSON and official CORDIS Horizon CSV ZIP for one
public project. Check exact grant, name and jurisdiction, but never automatically
join LEI to CORDIS PIC. Preserve original bytes, calculate hash, maintain audit,
export independent PDF/JSON/original evidence packet. Payment confirmation is
always incomplete unless an independent, directly matched receipt is provided.

This script is a baseline *neutral* control of evidence processing, not a claim
of wrongdoing. An award or EU contribution is not a transfer of funds.
"""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re

from sqlalchemy.orm import Session

from app.archive import build_packet, verify_packet
from app.connectors import gleif_import, UpstreamError
from app.db import Claim, ClaimSource, Entity, Source, make_engine
from app.evidence import append_audit, capture, verify_audit
from app.lineage_v6 import register_participation
from app.structured_v5 import cordis_grant, _get_bytes

CASE_ID = 'CONTROL-EQUALITY-101080142-v1'
GRANT = '101080142'
LEI = '529900OFZBZWJFOYDZ63'
TARGET = 'AIRBUS DEFENCE AND SPACE GMBH'
COUNTRY = 'DE'
CORDIS_PROJECT = f'https://cordis.europa.eu/project/id/{GRANT}'
CORDIS_PROJECT_TITLE = 'Efficient QUantum ALgorithms for IndusTrY'


def checked_contribution(raw: object) -> str | None:
    """Only ingest explicitly labelled CORDIS numeric contribution; no guessing.

    CORDIS organisation CSV schemas may differ between published revisions. Never
    conflate totalCost, projectBudget, netEUContribution, and actual payment.
    """
    if not isinstance(raw, dict):
        return None
    candidates = ('netEcContribution', 'netEUContribution',
                  'net_EU_contribution', 'netEuContribution')
    values=[raw[k] for k in candidates if k in raw and str(raw[k]).strip()]
    if len(values)!=1:
        return None
    val = str(values[0]).replace('\xa0', '').replace(' ', '').strip()
    # Published EUR numeric may use 202000.00 or 202000,00 (never interpret ambiguous thousands)
    if not re.fullmatch(r'\d{1,13}([.,]\d{1,2})?', val):
        return None
    try:
        result=Decimal(val.replace(',', '.'))
    except InvalidOperation:
        return None
    if not result.is_finite() or result<=0:
        return None
    return f'{result:.2f}'


def extract_cordis_raw_row(archive: bytes, grant: str, *, target: str, country: str) -> dict | None:
    """Return exact matched organisation raw CSV row with auditable ZIP member/line.

    Scans one bounded official archive. Explicit duplicate matches are rejected.
    """
    import zipfile
    from app.structured_v5 import _archive_members, cordis_csv_reader
    z, members = _archive_members(archive)
    found=[]
    with z:
        for member in members:
            if not member.filename.lower().endswith('.csv') or member.file_size>80_000_000:
                continue
            with z.open(member) as raw:
                table=cordis_csv_reader(raw)
                for n,row in enumerate(table, 2):
                    if not isinstance(row, dict):
                        continue
                    project_id = str(row.get('projectID') or row.get('projectId') or row.get('project_id') or '').strip()
                    name = str(row.get('name') or row.get('legalName') or row.get('organizationName') or '').strip()
                    jurisdiction = str(row.get('country') or row.get('countryCode') or '').strip().upper()
                    if project_id==grant and name.casefold()==target.casefold() and jurisdiction==country:
                        found.append({'member':member.filename,'line':n,'row':row})
                        if len(found)>1:
                            return {'status':'ambiguous_duplicate_cordis_rows','matches':len(found)}
    return ({'status':'exact_one','matches':1,**found[0]} if found
            else {'status':'absent','matches':0})


def gleif_registration(body: bytes, lei: str):
    try:
        root=json.loads(body)
        obj=root['data']
        if not isinstance(obj,dict) or obj.get('id') != lei:
            raise ValueError('LEI identity mismatch')
        attrs=obj['attributes']; entity=attrs['entity']
        name=entity['legalName']['name']
        country=entity['legalAddress']['country']
        reg=entity.get('registeredAt') or {}
        regnum=entity.get('registeredAs') or entity.get('registrationAuthority',{}).get('otherRegistrationAuthorityID')
        authority=entity.get('registrationAuthority',{})
        national_id=authority.get('registrationAuthorityEntityID') or regnum
        return {'name':name,'country':country,'lei':lei,
                'national_registration_as_reported_by_gleif':national_id,
                'registry_authority_as_reported_by_gleif':authority.get('registrationAuthorityID'),
                'gleif_entity_status':entity.get('status'),
                'registration_status':(attrs.get('registration') or {}).get('status')}
    except (KeyError,ValueError,TypeError) as e:
        raise UpstreamError('GLEIF document missing verified LEI registration fields') from e


async def run(db: Session, *, gleif_transport=None, cordis_transport=None,
              project_transport=None, include_project_html=True) -> tuple[dict, bytes | None]:
    """Only official-source capture can build a real investigation packet.

    If a primary source fails, report BLOCKED/PARTIAL; never fill with fixtures.
    Keep transactions local until all source/claim recording is complete.
    """
    started=datetime.now(timezone.utc).isoformat()
    findings={'case_id':CASE_ID,'started_utc':started,'project_grant':GRANT,
              'target_lei':LEI,'target_company':TARGET,
              'case_classification':'neutral_documentary_control',
              'legal_assertion':'NO_ALLEGATION',
              'source_checks':[], 'gates':{},'limitations':[]}
    sources=[]
    entity_id=None
    gleif_meta=None
    try:
        imported=await gleif_import(db, LEI, transport=gleif_transport)
        src=db.get(Source,imported['source_id'])
        gleif_meta=gleif_registration(src.payload,LEI)
        if gleif_meta['name'].casefold()!=TARGET.casefold() or gleif_meta['country']!=COUNTRY:
            raise UpstreamError('GLEIF legal name/jurisdiction does not match control scope')
        sources.append(('gleif_registration',src))
        entity_id=imported['entity_id']
        findings['source_checks'].append({'provider':'GLEIF', 'state':'original_captured',
            'url':src.source_url,'sha256':src.sha256,'source_id':src.id, 'record':gleif_meta})
        findings['gates']['corporate_registration']='SOURCE_IDENTIFIED_UNREVIEWED'
    except Exception as exc:
        # Do not create entities based on unverified data.
        findings['source_checks'].append({'provider':'GLEIF','state':'BLOCKED','error_type':type(exc).__name__,
            'details':str(exc)[:180]})
        findings['gates']['corporate_registration']='BLOCKED'
    cordis_info=None
    try:
        cordis_info=await cordis_grant(db,GRANT,transport=cordis_transport)
        source=db.get(Source,cordis_info['source_id'])
        row=extract_cordis_raw_row(source.payload,GRANT,target=TARGET,country=COUNTRY)
        if row['status']!='exact_one':
            raise UpstreamError(f"Exact controlled CORDIS participation absent/ambiguous: {row['status']}")
        match=[x for x in cordis_info['matches'] if x['kind']=='organisation_participation' and
               x['title'].casefold()==TARGET.casefold() and x['country']==COUNTRY]
        if len(match)!=1:
            raise UpstreamError('CORDIS parse mismatch in project participant')
        src_locator=f"{row['member']}:{row['line']}"
        contrib=checked_contribution(row['row'])
        ids={'PIC': match[0]['pic']} if match[0]['pic'] else {}
        participation=register_participation(db,project_ref=GRANT, participant_name=TARGET,
               source_id=source.id, source_locator=src_locator, identifiers=ids,country=COUNTRY,
               role='participant',funding_kind='ec_contribution' if contrib else None,
               amount=contrib,currency='EUR' if contrib else None)
        sources.append(('cordis_participation',source))
        findings['source_checks'].append({'provider':'CORDIS','state':'exact_grant_and_participant_captured',
           'url':source.source_url,'sha256':source.sha256, 'source_id':source.id,
           'csv_member':row['member'],'csv_line':row['line'],'participant_pic':match[0]['pic'],
           'contribution_recorded_not_paid_eur':contrib,'participation_record_id':participation.id})
        findings['gates']['grant_participation']='SOURCE_IDENTIFIED_UNREVIEWED'
        findings['gates']['funding_award']='PUBLISHED_CONTRIBUTION_NOT_DISBURSEMENT' if contrib else 'AMOUNT_NOT_EXTRACTED'
    except Exception as exc:
        findings['source_checks'].append({'provider':'CORDIS','state':'BLOCKED_OR_INCOMPLETE',
          'error_type':type(exc).__name__,'details':str(exc)[:180]})
        findings['gates']['grant_participation']='BLOCKED'
        findings['gates']['funding_award']='NOT_VERIFIED'

    if include_project_html:
        try:
            raw,url,typ=await _get_bytes(CORDIS_PROJECT,transport=project_transport,
                                  accept='text/html',max_bytes=2_000_000)
            content=raw.lower()
            if b'<html' not in content[:5000] or GRANT.encode() not in content or b'equality' not in content:
                raise UpstreamError('Project HTML lacks expected official project identity markers')
            src=capture(db,'cordis_project_fact_sheet',GRANT,url,raw,'text/html')
            sources.append(('cordis_fact_sheet',src))
            findings['source_checks'].append({'provider':'CORDIS project fact sheet','state':'original_captured_unreviewed',
                 'url':src.source_url,'sha256':src.sha256,'source_id':src.id})
        except Exception as exc:
            findings['source_checks'].append({'provider':'CORDIS project fact sheet','state':'BLOCKED',
               'error_type':type(exc).__name__,'details':str(exc)[:180]})

    # Even two matching names are NOT enough: CORDIS PIC and GLEIF LEI have no verified crosswalk.
    findings['gates']['recipient_legal_identity']='REQUIRES_CROSS_REGISTRY_IDENTIFIER_OR_HUMAN_REVIEW'
    findings['gates']['actual_project_disbursement']='NO_PRIMARY_PAYMENT_RECORD'
    findings['gates']['payment_continuity']='NO_DOCUMENTED_PAYMENT_CONTINUITY'
    findings['gates']['ultimate_beneficial_owner']='NOT_REVIEWED'
    findings['limitations']=[
      'GLEIF is an official LEI source but does not replace an authenticated German commercial register extract.',
      'Matching legal names and jurisdictions are candidate signals, not a confirmed CORDIS PIC-to-LEI equivalence.',
      'The CORDIS EU contribution is grant financing, not evidence of money being paid to this participant.',
      'No statement of actual disbursement, procurement purchase, subsequent bank transfer or beneficial ownership is inferred.',
      'A locally computed SHA-256 verifies retained bytes, not their legal authenticity or the truth of each statement.',
      'The project is a Horizon Europe GRANT, not a TED public procurement contract.',
      'An independent qualified timestamp/signature and legal review are required before evidentiary use.'
    ]
    if sources and entity_id:
        # Attach real originals to a case dossier without making identity equivalence claims.
        for label,source in sources:
            claim=Claim(subject_id=entity_id,
               text=f'Official document {label} was captured in control case {CASE_ID}; content requires human review.',
               state='under_review',note='Provenance inventory only; not an allegation.')
            db.add(claim);db.flush()
            db.add(ClaimSource(claim_id=claim.id,source_id=source.id,stance='context',locator=label))
        append_audit(db,'v7_real_source_control_case',{'case':CASE_ID,
               'original_sources':[s.id for _,s in sources],'financial_claims_established':0})
        db.commit()
        packet=build_packet(db,entity_id)
        verification=verify_packet(packet)
        chain=verify_audit(db)
        if not verification.get('ok') or not chain.get('ok'):
            raise RuntimeError('Provenance integrity violation; abort dossier')
        findings['packet_sha256']=hashlib.sha256(packet).hexdigest()
        findings['packet_bytes']=len(packet)
        findings['packet_integrity_verified']=True
        findings['audit_chain_verified']=True
        findings['entity_id']=entity_id
    else:
        db.rollback();packet=None
    both=(findings['gates']['corporate_registration']=='SOURCE_IDENTIFIED_UNREVIEWED' and
          findings['gates']['grant_participation']=='SOURCE_IDENTIFIED_UNREVIEWED')
    findings['status']='DOCUMENTARY_CASE_INCOMPLETE_PAYMENT_AND_IDENTITY' if both else (
        'PARTIAL_PRIMARY_SOURCES' if sources else 'BLOCKED_NO_PRIMARY_SOURCES')
    findings['completed_utc']=datetime.now(timezone.utc).isoformat()
    return findings,packet


async def execute(*,output:str,dsn:str,include_project_html=True):
    from cryptography.fernet import Fernet
    if not os.getenv('EVIDENCE_X_EVIDENCE_KEY') or os.getenv('EVIDENCE_X_REQUIRE_ENCRYPTION')!='1':
        raise SystemExit('Encrypted evidence storage required for live case')
    if not dsn.startswith('postgresql'):
        raise SystemExit('Live control case requires a separately migrated PostgreSQL staging database')
    root=Path(output);root.mkdir(parents=True,exist_ok=True)
    engine=make_engine(dsn)
    try:
        with Session(engine) as session:
            report,packet=await run(session,include_project_html=include_project_html)
        (root/'case-receipt.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
        if packet:
            (root/'documentary-dossier.zip').write_bytes(packet)
        print(json.dumps({'status':report['status'],'case_id':CASE_ID,
               'original_sources':len([x for x in report['source_checks'] if x['state'].startswith('original_') or x['state']=='exact_grant_and_participant_captured']),
               'dossier_verified':report.get('packet_integrity_verified',False)},indent=2))
        if report['status']=='BLOCKED_NO_PRIMARY_SOURCES':
            raise SystemExit(2)
    finally:
        engine.dispose()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',default='validation/control_case_v7')
    parser.add_argument('--skip-project-html',action='store_true')
    args=parser.parse_args()
    dsn=os.getenv('DATABASE_URL')
    if not dsn:raise SystemExit('DATABASE_URL must point to separately migrated staging PostgreSQL')
    asyncio.run(execute(output=args.output,dsn=dsn,include_project_html=not args.skip_project_html))

if __name__=='__main__':main()
