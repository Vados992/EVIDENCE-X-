"""Operational validation (v0.4): PostgreSQL migration and end-to-end evidence.

Modes:
  fixture - deterministic, explicitly SYNTHETIC upstream JSON, REAL PostgreSQL
  live    - live official GLEIF JSON captured and verified for byte integrity

Both modes exercise SQL persistence, source hashing, audit chain, graph identity,
ZIP + PDF dossier export, and independent archive verification. A successful
run validates software behaviour, *not* authenticity or legal conclusions.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import select, text


FIXTURE_LEI = 'AAAAAAAAAAAAAAAAAAAA'  # intentionally non-real synthetic identifier


def report_write(output: str, result: dict):
    p = Path(output)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')


def fixture_transport():
    # Explicitly synthetic, not copied from an official source.
    payload = {'data': {'type': 'lei-records', 'id': FIXTURE_LEI,
                        'attributes': {'entity': {'legalName': {'name': 'SYNTHETIC SOFTWARE TEST ENTITY'},
                                                   'legalAddress': {'country': 'FR'}},
                                       'registration': {'status': 'ISSUED'}}}}

    def respond(request: httpx.Request):
        if str(request.url).endswith('/lei-records/' + FIXTURE_LEI):
            return httpx.Response(200, json=payload,
                                  headers={'content-type': 'application/vnd.api+json'})
        return httpx.Response(404, json={'error': 'only test fixture endpoint allowed'})

    return httpx.MockTransport(respond)


async def live_first_lei():
    # Use actual upstream index to select a genuine current record. No invented LEI.
    from app.connectors import download_json, GLEIF_URL, UpstreamError
    result, _, url = await download_json(f'{GLEIF_URL}/lei-records', params={'page[size]': '1'})
    rows = result.get('data')
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise UpstreamError('GLEIF list response lacks valid data array')
    value = rows[0].get('id')
    import re
    if not isinstance(value, str) or not re.fullmatch('[A-Z0-9]{20}', value):
        raise UpstreamError('GLEIF list response does not contain a valid LEI')
    return value, url


async def execute(mode: str, output: str, packet_path: str | None = None) -> dict:
    # Requires an explicit PostgreSQL URL: no silent fallback to SQLite.
    dburl = os.getenv('DATABASE_URL', '')
    if not dburl.startswith(('postgresql+psycopg://', 'postgresql://')):
        raise RuntimeError('DATABASE_URL must target real PostgreSQL for operational validation')
    if not os.getenv('EVIDENCE_X_EVIDENCE_KEY') or os.getenv('EVIDENCE_X_REQUIRE_ENCRYPTION') != '1':
        raise RuntimeError('EVIDENCE_X_EVIDENCE_KEY and REQUIRE_ENCRYPTION=1 required')
    from app.db import Session, Source, Entity, engine, init_db
    from app.connectors import gleif_import
    from app.evidence import verify_audit
    from app.archive import build_packet, verify_packet

    init_db(engine)
    if engine.dialect.name != 'postgresql':
        raise RuntimeError('PostgreSQL dialect not confirmed')

    lei, index_url = (FIXTURE_LEI, 'synthetic://fixture-only') if mode == 'fixture' else await live_first_lei()
    transport = fixture_transport() if mode == 'fixture' else None
    with Session() as db:
        record = await gleif_import(db, lei, transport=transport)
        db.commit()
        record_again = await gleif_import(db, lei, transport=transport)
        db.commit()
        if record_again['source_id'] != record['source_id'] or record_again['entity_id'] != record['entity_id']:
            raise AssertionError('Non-idempotent exact-LEI entity/source ingestion')
        source = db.get(Source, record['source_id'])
        canonical_sha = hashlib.sha256(source.payload).hexdigest()
        if source.sha256 != canonical_sha:
            raise AssertionError('Original bytes fail SHA256 integrity check')
        encrypted_bytes = db.execute(text('SELECT payload FROM sources WHERE id=:id'),
                                     {'id': source.id}).scalar_one()
        if not encrypted_bytes.startswith(b'EVXENC1:'):
            raise AssertionError('Source evidence not encrypted at rest')
        audit_status = verify_audit(db)
        if not audit_status.get('ok'):
            raise AssertionError('Audit chain invalid')
        packet = build_packet(db, record['entity_id'])
        checked = verify_packet(packet)
        if not checked['ok']:
            raise AssertionError('Research evidence packet invalid')
        # Require that the exact original record is present, not merely an empty dossier.
        import zipfile
        with zipfile.ZipFile(io.BytesIO(packet)) as z:
            original_name = f'evidence/{source.id}.bin'
            if original_name not in z.namelist() or z.read(original_name) != source.payload:
                raise AssertionError('Primary source missing from research packet')
        if packet_path:
            p = Path(packet_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(packet)
        result = {
            'release': '0.4.0', 'run_timestamp_utc': datetime.now(timezone.utc).isoformat(),
            'mode': mode, 'environment': {'database_dialect': engine.dialect.name,
                                         'at_rest_encryption': 'verified'},
            'primary_source': {'provider': 'GLEIF', 'source_url': source.source_url,
                               'source_id': source.id, 'raw_sha256': canonical_sha,
                               'captured_original_bytes': len(source.payload),
                               'provenance': 'synthetic_mock_transport' if mode == 'fixture' else 'live_https_response',
                               'source_authenticity_certified': False,
                               'index_url': index_url},
            'entity': {'lei': record['lei'], 'name': record['name']},
            'e2e_checks': {'postgresql': True, 'encryption_at_rest': True, 'source_hash': True,
                           'idempotent_import': True, 'audit_chain': True,
                           'dossier_pdf_json_originals_zip': True,
                           'packet_integrity': checked['ok']},
            'dossier': {'size_bytes': len(packet), 'sha256': hashlib.sha256(packet).hexdigest(),
                        'manifest_verified_files': checked['files_checked']},
            'limitations': ['SHA256/ZIP check establishes internal byte integrity, not truth of statements.',
                            'LEI source does not prove ownership, wrongdoing or payments.',
                            'Test does not certify eIDAS qualified evidence or court admissibility.'],
        }
    report_write(output, result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=('fixture', 'live'), required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--packet', default=None)
    args = parser.parse_args()
    try:
        result = asyncio.run(execute(args.mode, args.out, args.packet))
    except Exception as exc:
        report_write(args.out, {'release': '0.4.0', 'mode': args.mode, 'outcome': 'failed',
                               'exception': type(exc).__name__, 'reason': str(exc)[:250],
                               'evidence_validation_completed': False})
        print(f'Operational validation FAILED ({args.mode}): {type(exc).__name__}: {str(exc)[:250]}', file=sys.stderr)
        return 1
    print(json.dumps({'mode': args.mode, 'result': 'passed', 'checks': result['e2e_checks']}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
