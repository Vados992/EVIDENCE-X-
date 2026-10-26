"""Promote fields from retained official CORDIS ZIP into source-located assertions.

This process does NOT rely on organization name equality or fabricate award/payment
links from the Funding & Tenders search corpus.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from .connectors import UpstreamError
from .db import Source
from .official_v2 import _archive_members
from .structured_v5 import cordis_csv_reader
from .lineage_v6 import register_participation


def extract_cordis_beneficiaries(db: Session, source_id: str, grant_id: str, *, max_matches: int = 80):
    """Exactly join participant rows on projectID; source rows are direct evidence."""
    if not re.fullmatch(r'\d{1,14}',grant_id):raise ValueError('Exact numeric CORDIS grant ID required')
    src=db.get(Source,source_id)
    if not src or src.provider not in {'cordis_bulk_horizon_v5','cordis_bulk_horizon'}:
        raise ValueError('Official retained CORDIS ZIP evidence required')
    if not src.payload.startswith(b'PK\x03\x04'):
        raise ValueError('Invalid original CORDIS ZIP')
    zipfile,infos=_archive_members(src.payload)
    results=[];skipped=[]
    with zipfile:
        for info in infos:
            if not info.filename.lower().endswith('.csv'):continue
            with zipfile.open(info) as stream:
                rows=cordis_csv_reader(stream)
                # Only participant rows; project headers cannot be beneficiaries.
                if not ({'projectID','projectId','project_id'} & set(rows.fieldnames or [])):
                    continue
                for line,row in enumerate(rows,2):
                    pid=str(row.get('projectID') or row.get('projectId') or row.get('project_id') or '').strip()
                    if pid!=grant_id:continue
                    # Do not silently truncate a selected grant: the operator must know it is incomplete.
                    if len(results)>=max_matches:
                        raise UpstreamError(f'Grant has >{max_matches} participants; increase bounded parser limit')
                    participant=(row.get('name') or row.get('legalName') or row.get('organizationName') or '').strip()
                    if not participant:
                        skipped.append({'member':info.filename,'row':line,'reason':'missing_organisation_name'})
                        continue
                    country=str(row.get('country') or row.get('countryCode') or '').strip().upper()
                    country=country if re.fullmatch(r'[A-Z]{2}',country) else None
                    pic=str(row.get('pic') or row.get('PIC') or '').strip()
                    identifiers={'PIC':pic} if re.fullmatch(r'\d{9}',pic) else {}
                    amount=None;kind=None;currency=None
                    ec_value=str(row.get('ecContribution') or '').strip()
                    if ec_value:
                        try:
                            parsed=Decimal(ec_value.replace(',','.'))
                            if parsed > 0 and parsed.is_finite() and parsed.as_tuple().exponent >= -2:
                                amount=str(parsed);kind='ec_contribution';currency='EUR'
                            else:skipped.append({'member':info.filename,'row':line,'reason':'non_positive_or_invalid_contribution'})
                        except InvalidOperation:
                            skipped.append({'member':info.filename,'row':line,'reason':'unparseable_contribution'})
                    rec=register_participation(db,project_ref=grant_id,participant_name=participant,
                       country=country,role=str(row.get('role') or 'participant')[:60] if
                           re.fullmatch(r'[A-Za-z_-]{2,60}',str(row.get('role') or 'participant')[:60]) else 'participant',
                       identifiers=identifiers,source_id=src.id,
                       source_locator=f'{info.filename}#{line}',funding_kind=kind,amount=amount,currency=currency)
                    results.append({'id':rec.id,'name':rec.participant_name,'PIC':pic if identifiers else None,
                         'contribution':str(rec.amount) if rec.amount else None,'currency':rec.currency,
                         'locator':rec.source_locator,'resolution':rec.match_state})
    return {'grant_id':grant_id,'source_id':src.id,'source_sha256':src.sha256,
            'record_count':len(results),'participants':results,'skipped':skipped,
            'status':'source_rows_unreviewed_not_payments'}
