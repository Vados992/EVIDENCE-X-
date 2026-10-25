"""Run a source-preserving public-document integration case, with no allegations.

Only real HTTP bytes fetched at runtime can be marked as retrieved. If a provider
blocks a request, report BLOCKED; do not substitute web excerpts or fixtures.
No automatic person/company relationships or culpability assessments are produced.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.archive import build_packet, verify_packet
from app.db import Claim, ClaimSource, Entity, make_engine
from app.evidence import append_audit, capture, verify_audit
from app.connectors import USER_AGENT, UpstreamError
from app.evidence import validate_url

OFFICIAL_DOCS = (
    {'label': 'ECA Special Report 19/2022',
     'url': 'https://op.europa.eu/webpub/eca/special-reports/covid19-vaccines-19-2022/en/index.html',
     'external_id': 'ECA-SR-19-2022',
     'identity_tokens': (b'vaccine procurement', b'Special report')},
    {'label': 'EU General Court T-36/23',
     'url': 'https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62023TJ0036',
     'external_id': 'CELEX-62023TJ0036',
     'identity_tokens': (b'T-36/23', b'2025')},
)


async def download_and_validate(db: Session, item: dict, transport=None):
    url = validate_url(item['url'])
    async with httpx.AsyncClient(timeout=35, follow_redirects=False, transport=transport,
                                  headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,application/pdf'}) as client:
        try:
            response = await client.get(url)
            if response.is_redirect:
                raise UpstreamError('Redirect requires explicit allowlist/URL review')
            response.raise_for_status()
            if len(response.content) > 8_000_000 or len(response.content) < 200:
                raise UpstreamError('Unreasonable source size; no capture')
            raw = response.content
            content_type = response.headers.get('content-type','').split(';')[0].lower()
            if content_type in ('text/html','application/xhtml+xml'):
                if b'<html' not in raw[:10000].lower() and b'<!doctype html' not in raw[:10000].lower():
                    raise UpstreamError('Not a full HTML document')
                lowered = raw.lower()
                if b'verify that you' in lowered and b'robot' in lowered:
                    raise UpstreamError('Anti-bot interstitial; source NOT retrieved')
                if not any(token.lower() in lowered for token in item['identity_tokens']):
                    raise UpstreamError('Response content does not identify the requested official document')
            elif content_type == 'application/pdf':
                if not raw.startswith(b'%PDF'):
                    raise UpstreamError('Claimed PDF lacks PDF signature')
            else:
                raise UpstreamError(f'Unsupported primary document format: {content_type}')
            source = capture(db,'official_primary_document',item['external_id'],url,raw,content_type)
            return {'source_id':source.id,'source_url':url,'sha256':source.sha256,
                    'size_bytes':len(raw),'status':'original_bytes_captured_not_human_reviewed'}
        except httpx.HTTPError as exc:
            raise UpstreamError(f'{type(exc).__name__}: original document not retrieved') from exc


async def run_case(db: Session, items=OFFICIAL_DOCS, transport=None):
    """Integrate only successful original HTTP captures. No automatic findings."""
    subject = Entity(kind='authority', name='European Commission (research case)')
    db.add(subject)
    db.flush()
    source_status = []
    for item in items:
        try:
            evidence = await download_and_validate(db,item,transport=transport)
            claim = Claim(subject_id=subject.id,
                          text=f"Primary document '{item['label']}' captured for independent examination; conclusions pending legal review.",
                          state='under_review', note='Not a corruption allegation; no relationship inferred.')
            db.add(claim)
            db.flush()
            db.add(ClaimSource(claim_id=claim.id,source_id=evidence['source_id'],
                               stance='context',locator=item['external_id']))
            source_status.append({'label':item['label'],**evidence})
        except (UpstreamError, ValueError) as exc:
            source_status.append({'label':item['label'], 'source_url':item['url'],
                                  'status':'blocked_no_evidence', 'error_type':type(exc).__name__,
                                  'reason':str(exc)[:120]})
    if not any(x['status']=='original_bytes_captured_not_human_reviewed' for x in source_status):
        db.rollback()
        return {'status':'BLOCKED','evidence_captured':0,'sources':source_status,
                'warning':'No original source bytes captured: no dossier produced.'},None
    append_audit(db,'case_snapshot',{'case_id':subject.id,'documents':len(source_status)}, actor='system')
    db.commit()
    packet = build_packet(db,subject.id)
    integrity = verify_packet(packet)
    audit = verify_audit(db)
    assert integrity['ok'] and audit['ok']
    captured = sum(x['status']=='original_bytes_captured_not_human_reviewed' for x in source_status)
    return {'status':'CAPTURED_UNREVIEWED' if captured==len(items) else 'PARTIAL_SOURCE_COVERAGE',
            'case_subject_id':subject.id,'evidence_captured':captured,
            'sources':source_status,'packet_sha256':hashlib.sha256(packet).hexdigest(),
            'packet_verified':integrity['ok'],'audit_verified':audit['ok'],
            'generated_utc':datetime.now(timezone.utc).isoformat(),
            'warning':'Successful byte capture is not independent source authentication, legal review, or proof of misconduct.'},packet


async def execute(db_url: str,output: str):
    target = Path(output)
    target.mkdir(parents=True, exist_ok=True)
    engine = make_engine(db_url)
    with Session(engine) as db:
        report,packet = await run_case(db)
    (target/'case-validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if packet:
        (target/'case-research-packet.zip').write_bytes(packet)
    print(json.dumps({'status':report['status'],'documents':report['evidence_captured'],
                      'packet_verified':report.get('packet_verified',False)},indent=2))
    if report['status']=='BLOCKED':
        raise SystemExit(2)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',default='validation/case_live')
    args=parser.parse_args()
    db_url=os.getenv('DATABASE_URL')
    if not db_url:
        raise SystemExit('DATABASE_URL is required; use a migrated, designated test database')
    asyncio.run(execute(db_url,args.output))


if __name__=='__main__':main()
