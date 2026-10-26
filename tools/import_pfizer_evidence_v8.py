"""EVIDENCE-X-native source inventory import (NO legal wrongdoing conclusions).

Consumes only a source bundle that independently passes v0.8 verifier.
Run with an ephemeral fresh/test DB and encrypted evidence key (or staging DB), not production.
"""
from __future__ import annotations
import argparse, hashlib, json, os, zipfile
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db import Base, Entity, Claim, ClaimSource, Source
from app import reconcile_v3, national_v3, lineage_v6, courts_v6  # register all models for fresh schema
from app.evidence import capture, append_audit, verify_audit
from app.archive import build_packet, verify_packet
from .verify_pfizer_v8 import verify_bundle


def import_originals(bundle: Path, db_url: str, outdir: Path):
    outdir.mkdir(parents=True,exist_ok=True)
    verified=verify_bundle(bundle)
    if not verified['ok'] or verified['verified_count'] < 1:
        raise ValueError('Input bundle failed independent source/sha checks')
    engine=create_engine(db_url,connect_args={'check_same_thread':False} if db_url.startswith('sqlite') else {},pool_pre_ping=True)
    if engine.dialect.name!='sqlite':
        raise ValueError('This CLI is for a new isolated SQLite staging DB only, not production PostgreSQL')
    Base.metadata.create_all(engine)
    with zipfile.ZipFile(bundle) as z, Session(engine) as db:
        receipt=json.loads(z.read('capture-receipt.json'))
        subject=Entity(kind='organisation',name='Pfizer Inc. — official-source review')
        db.add(subject); db.flush()
        captured=[]
        for record in receipt['observations']:
            if record['status']!='captured_unreviewed': continue
            raw=z.read(record['stored_path'])
            assert hashlib.sha256(raw).hexdigest()==record['sha256']
            sid=record['id']; media=record['content_type']
            origin=capture(db,record['category'].lower().replace(' ','_'),sid,
                           record['effective_url'],raw,media,status='official_origin_unreviewed')
            claim=Claim(subject_id=subject.id,
                        text=f"Primary document {sid} preserved for independent review; no substantive legal or payment finding recorded.",
                        state='under_review',note='Document inventory ONLY; issuer and context require analyst/legal review.')
            db.add(claim); db.flush()
            db.add(ClaimSource(claim_id=claim.id,source_id=origin.id,stance='context',locator=sid))
            captured.append({'source_id':origin.id,'source_label':sid,'sha256':origin.sha256})
        append_audit(db,'pfizer_primary_document_import',{'count':len(captured),'case':subject.id},actor='system')
        db.commit()
        assert verify_audit(db)['ok']
        dossier=build_packet(db,subject.id)
        check=verify_packet(dossier)
        assert check['ok'],check
        result={'status':'SOURCE_INVENTORY_ONLY_NOT_CORRUPTION_FINDING',
                'capture_reported':receipt['sources_captured'],
                'imported':len(captured),'blocked':receipt['sources_blocked_or_unavailable'],
                'bundle_integrity':verified,'native_dossier_integrity':check,
                'native_packet_sha256':hashlib.sha256(dossier).hexdigest(),
                'observations':captured,
                'caveat':'No bank-payment documents, personal enrichment or corruption allegations proven.'}
        assert len(captured)==receipt['sources_captured']
        (outdir/'evidence-x-pfizer-primary-native.zip').write_bytes(dossier)
        (outdir/'evidence-x-native-import-receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
        print(json.dumps({'status':result['status'],'count':len(captured),'packet_sha256':result['native_packet_sha256']},indent=2))
        return result


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--bundle',required=True)
    cli.add_argument('--db-url',required=True)
    cli.add_argument('--output',required=True)
    args=cli.parse_args()
    import_originals(Path(args.bundle),args.db_url,Path(args.output))

if __name__=='__main__': main()
