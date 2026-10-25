"""Reproducible, independently verifiable *research* evidence packet.

The ZIP and hashes certify only byte consistency with the produced archive; they
are not electronic signatures, source authentication, or legal admissibility.
"""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .db import Source
from .evidence import digest, encode
from .forensics import dossier_pdf, forensic_dossier

MAX_EVIDENCE_ITEMS = 80
MAX_TOTAL_RAW = 75_000_000


def build_packet(db: Session, entity_id: str) -> bytes:
    report = forensic_dossier(db, entity_id)
    identifiers = [record['id'] for record in report['sources']]
    if len(identifiers) > MAX_EVIDENCE_ITEMS:
        raise ValueError('Dossier exceeds evidence packet source cap')
    payloads = {}
    size = 0
    for source_id in identifiers:
        source = db.get(Source, source_id)
        if source is None:
            raise ValueError('Missing original evidence object')
        if digest(source.payload) != source.sha256:
            raise ValueError(f'Evidence integrity mismatch for source {source.id}')
        size += len(source.payload)
        if size > MAX_TOTAL_RAW:
            raise ValueError('Dossier original evidence exceeds packet size limit')
        # Source IDs are internal UUIDs or other opaque IDs: never trust paths.
        payloads[f'evidence/{source.id}.bin'] = source.payload

    # The canonical JSON snapshot is recorded independently of PDF rendering.
    report_json = encode(report).encode('utf-8')
    report_pdf = dossier_pdf(report)
    payloads['dossier.json'] = report_json
    payloads['dossier.pdf'] = report_pdf
    index = {
        'format': 'evidence-x-research-packet/v1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'subject_id': entity_id,
        'snapshot_sha256': report['snapshot_sha256'],
        'files': {k: {'sha256': digest(value), 'bytes': len(value)} for k, value in sorted(payloads.items())},
        'limitations': ('Local SHA-256 checks only. Neither authenticity of external sources nor court admissibility '
                        'is certified. Review original documents, source provenance, privacy and lawfulness.'),
    }
    payloads['packet-manifest.json'] = encode(index).encode('utf-8')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for filename, value in sorted(payloads.items()):
            # ZIP entries have predictable dates to aid repeatability. The manifest
            # itself contains the generation time.
            info = zipfile.ZipInfo(filename, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, value)
    return out.getvalue()


def verify_packet(raw: bytes) -> dict:
    """Standalone check; rejects missing, altered, and unexpected ZIP entries."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zipobj:
            filenames = zipobj.namelist()
            if sum(i.file_size for i in zipobj.infolist()) > MAX_TOTAL_RAW + 20_000_000:
                raise ValueError('Evidence archive decompression exceeds safety limit')
            if len(filenames) != len(set(filenames)) or 'packet-manifest.json' not in filenames:
                raise ValueError('Missing or duplicated ZIP members')
            manifest = json.loads(zipobj.read('packet-manifest.json'))
            if manifest.get('format') != 'evidence-x-research-packet/v1':
                raise ValueError('Unknown packet schema')
            expected = set(manifest['files']) | {'packet-manifest.json'}
            if set(filenames) != expected or len(filenames) > MAX_EVIDENCE_ITEMS + 3:
                raise ValueError('Archive inventory differs from manifest')
            for filename, info in manifest['files'].items():
                if not (filename in ('dossier.json', 'dossier.pdf') or filename.startswith('evidence/')):
                    raise ValueError('Invalid evidence file path')
                data = zipobj.read(filename)
                if digest(data) != info['sha256'] or len(data) != info['bytes']:
                    raise ValueError(f'Artifact checksum mismatch: {filename}')
            record = json.loads(zipobj.read('dossier.json'))
            embedded = record.pop('snapshot_sha256', None)
            if embedded != digest(encode(record).encode('utf-8')) or embedded != manifest['snapshot_sha256']:
                raise ValueError('Canonical JSON evidence snapshot checksum mismatch')
            return {'ok': True, 'subject_id': manifest['subject_id'], 'files_checked': len(manifest['files']),
                    'snapshot_sha256': embedded,
                    'warning': 'Integrity verification is not source authentication, notarization or proof of wrongdoing.'}
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, TypeError, OSError) as exc:
        raise ValueError('Invalid or corrupt evidence archive') from exc
