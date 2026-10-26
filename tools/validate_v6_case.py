"""Reproducible on-demand v0.6 research dossier from a migrated designated DB.

Never automatically selects an allegation. Does not download court data or attest legal guilt.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path

from sqlalchemy.orm import Session

from app.courts_v6 import CourtDocument
from app.db import Source, make_engine
from app.evidence import verify_audit
from app.lineage_v6 import beneficiary_dossier, trace_documented_payments


def report(db: Session, *, project_ref: str, start_id: str|None=None, end_id: str|None=None, celex: str|None=None):
    dossier=beneficiary_dossier(db,project_ref)
    payment=None
    if bool(start_id)!=bool(end_id):raise ValueError('Both endpoints required for payment trace')
    if start_id and end_id:
        payment=trace_documented_payments(db,start_id,end_id)
    court=[]
    if celex:
        from sqlalchemy import select
        for doc in db.scalars(select(CourtDocument).where(CourtDocument.celex==celex)):
            src=db.get(Source,doc.source_id)
            court.append({'celex':doc.celex,'document_id':doc.id,'source_id':src.id,
                         'sha256':src.sha256,'integrity':hashlib.sha256(src.payload).hexdigest()==src.sha256,
                         'review_state':doc.review_state,'source_url':doc.retrieved_url})
    audit=verify_audit(db)
    return {'format':'EVIDENCE-X-COMPONENT-CASE-v0.6','project':dossier,'payment':payment,
            'court_documents':court,'audit':audit,
            'limitations':['Completeness of sources and independent authenticity are not certified.',
                'Recorded EC contributions and public awards are not actual payments.',
                'The report does not determine conflicts of interest, crimes or liability.']}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--project-ref',required=True)
    p.add_argument('--start-id')
    p.add_argument('--end-id')
    p.add_argument('--celex')
    p.add_argument('--out',default='validation/v6-case.json')
    args=p.parse_args()
    if not os.getenv('DATABASE_URL'):raise SystemExit('DATABASE_URL required: use migrated, designated DB')
    eng=make_engine(os.getenv('DATABASE_URL'))
    with Session(eng) as db:
        data=report(db,project_ref=args.project_ref,start_id=args.start_id,end_id=args.end_id,celex=args.celex)
    dest=Path(args.out);dest.parent.mkdir(parents=True,exist_ok=True)
    doc=json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True)
    dest.write_text(doc,encoding='utf-8')
    print(json.dumps({'path':str(dest),'sha256':hashlib.sha256(doc.encode()).hexdigest(),
                      'project_records':len(data['project']['participants']),
                      'payment_trace_status':data['payment']['status'] if data['payment'] else 'NOT_REQUESTED',
                      'court_documents':len(data['court_documents']),'audit_ok':data['audit']['ok']}))

if __name__=='__main__': main()
