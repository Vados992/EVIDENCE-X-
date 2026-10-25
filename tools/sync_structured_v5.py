"""Bounded targeted scheduled import of official structured EU public data.

Use --once with explicit configuration before enabling scheduling. No wildcard crawling.
"""
from __future__ import annotations
import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy.orm import Session
from app.db import make_engine, init_db
from app.structured_v5 import cordis_grant, funding_search_structured, cellar_judgment


async def sync_once(*, transport=None):
    mapping = {
        'cordis': ('EVIDENCE_X_V5_CORDIS_GRANTS', cordis_grant),
        'funding': ('EVIDENCE_X_V5_FUNDING_TERMS', funding_search_structured),
        'cellar': ('EVIDENCE_X_V5_CELEX_IDS', cellar_judgment),
    }
    url = os.getenv('DATABASE_URL', 'sqlite:///./evidence_x.db')
    eng = make_engine(url)
    init_db(eng)
    records = []
    try:
        for provider, (key, fn) in mapping.items():
            targets = json.loads(os.getenv(key, '[]'))
            if not isinstance(targets, list) or len(targets) > 15 or any(not isinstance(x, str) for x in targets):
                raise ValueError(f'{key}: expected <=15 strings')
            for target in targets:
                with Session(eng) as db:
                    try:
                        out = await fn(db, target, transport=transport)
                        db.commit()
                        records.append({'source': provider, 'target': target,
                                        'state': out.get('status', 'retrieved'),
                                        'source_id': out.get('source_id') or out.get('metadata_source_id'),
                                        'sha256': out.get('source_sha256') or out.get('metadata_sha256')})
                    except Exception as exc:
                        db.rollback()
                        records.append({'source': provider, 'target': target, 'state': 'blocked',
                                        'reason': type(exc).__name__})
                # Avoid burst requests even across independent providers.
                await asyncio.sleep(1 if transport is None else 0)
    finally:
        eng.dispose()
    return {'retrieved_utc': datetime.now(timezone.utc).isoformat(), 'results': records,
            'note': 'Transport failures indicate unavailable records, never absence of corporate/financial connections.'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='validation/structured-v5.json')
    args = parser.parse_args()
    report = asyncio.run(sync_once())
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'results': len(report['results']), 'output': str(output)}))


if __name__ == '__main__':
    main()
