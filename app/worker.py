"""Controlled scheduled sync of specific IDs and targeted TED expert queries.

Run on demand: python -m app.worker
Run as periodic polling worker: python -m app.worker --loop
Requires EVIDENCE_X_API_KEY and DATABASE_URL and curated targets in env.
"""
import asyncio
import json
import logging
import os
import sys
from datetime import timedelta, timezone
from sqlalchemy import select

from .connectors import gleif_import, ted_search
from .official_v2 import (funding_tenders_search, france_company, uk_company,
                          cordis_search, declarations_search, eurlex_case)
from .db import Session, init_db, Run, now
from .structured_v5 import cordis_grant, funding_search_structured, cellar_judgment, cellar_sparql_case

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger("evidence_x.worker")


async def cycle():
    leis = [i.strip() for i in os.getenv("EVIDENCE_X_GLEIF_LEIS", "").split(",") if i.strip()]
    queries = json.loads(os.getenv("EVIDENCE_X_TED_QUERIES", "[]"))
    if not isinstance(queries, list) or not all(isinstance(q, str) for q in queries):
        raise ValueError("EVIDENCE_X_TED_QUERIES must be a JSON array of expert-query strings")
    if len(leis) > 100 or len(queries) > 20:
        raise ValueError("Sync targets exceed safety limits")
    summary = {"gleif_success": 0, "ted_success": 0, "failures": []}
    for lei in leis:
        with Session() as db:
            try:
                result = await gleif_import(db, lei)
                db.commit()
                summary["gleif_success"] += 1
                log.info("GLEIF: %s / %s", lei, result["source_id"])
            except Exception as exc:
                db.rollback()
                log.warning("GLEIF failed for %s: %s", lei, exc)
                summary["failures"].append({"provider": "gleif", "target": lei, "error": type(exc).__name__})
        await asyncio.sleep(1)
    for query in queries:
        with Session() as db:
            try:
                result = await ted_search(db, query, 50)
                db.commit()
                summary["ted_success"] += 1
                log.info("TED: %s / %s", query, result["source_id"])
            except Exception as exc:
                db.rollback()
                log.warning("TED failed for query: %s", exc)
                summary["failures"].append({"provider": "ted", "target": query, "error": type(exc).__name__})
        await asyncio.sleep(2)
    # Explicit allowlisted targets only. Heavy monthly archives are never polled on every cycle.
    async def action(provider, targets, func, *, sleep=1, min_days=0):
        if len(targets) > 20:
            raise ValueError(f"{provider} targets exceed 20")
        for target in targets:
            with Session() as db:
                if min_days:
                    last = db.scalars(select(Run).where(Run.provider == provider,
                        Run.query == target, Run.status == 'success').order_by(Run.started_at.desc()).limit(1)).first()
                    if last:
                        t = last.started_at
                        if t.tzinfo is None:
                            t = t.replace(tzinfo=timezone.utc)
                        if now() - t < timedelta(days=min_days):
                            summary[provider + '_skipped_recent'] = summary.get(provider + '_skipped_recent', 0) + 1
                            continue
                run = Run(provider=provider, query=target, status='running')
                db.add(run)
                db.flush()
                try:
                    result = await func(db, target)
                    run.status = 'success'
                    run.result_count = len(result.get('matches', [])) if 'matches' in result else 1
                    db.commit()
                    summary[provider + '_success'] = summary.get(provider + '_success', 0) + 1
                    log.info('%s: processed %s, captured %s', provider, target, result.get('source_id') or result.get('metadata_source_id'))
                except Exception as exc:
                    db.rollback()
                    with Session() as failed:
                        failed.add(Run(provider=provider, query=target, status='failed', error=type(exc).__name__))
                        failed.commit()
                    log.warning('%s: failed for configured target: %s', provider, type(exc).__name__)
                    summary['failures'].append({'provider': provider, 'target': target, 'error': type(exc).__name__})
            await asyncio.sleep(sleep)

    def parsed(key):
        values = json.loads(os.getenv(key, '[]'))
        if not isinstance(values, list) or any(not isinstance(x, str) for x in values):
            raise ValueError(f'{key} must contain a JSON array of strings')
        return values

    await action('funding_tenders', parsed('EVIDENCE_X_FT_KEYWORDS'), funding_tenders_search)
    await action('registry_fr', [x.strip() for x in os.getenv('EVIDENCE_X_FR_SIRENS', '').split(',') if x.strip()], france_company)
    await action('registry_uk', [x.strip() for x in os.getenv('EVIDENCE_X_UK_NUMBERS', '').split(',') if x.strip()], uk_company)
    await action('eurlex', [x.strip() for x in os.getenv('EVIDENCE_X_EURLEX_CELEX', '').split(',') if x.strip()], eurlex_case)

    # CORDIS and EC interests are monthly/bulky ZIP files, so require a separate opt-in.
    if os.getenv('EVIDENCE_X_INCLUDE_BULK', '0') == '1':
        await action('cordis', parsed('EVIDENCE_X_CORDIS_KEYWORDS')[:3], cordis_search, sleep=3, min_days=27)
        await action('interests', parsed('EVIDENCE_X_INTERESTS_TERMS')[:3], declarations_search, sleep=3, min_days=27)
    # Opt-in structured public EU data. Targets are bounded and jobs are stateful.
    if os.getenv('EVIDENCE_X_V5_ENABLED', '0') == '1':
        await action('cordis_grant_v5', parsed('EVIDENCE_X_V5_CORDIS_GRANTS')[:3], cordis_grant,
                     sleep=2, min_days=27)
        await action('funding_structured_v5', parsed('EVIDENCE_X_V5_FUNDING_TERMS')[:10],
                     funding_search_structured, sleep=2, min_days=7)
        await action('cellar_judgment_v5', parsed('EVIDENCE_X_V5_CELEX_IDS')[:10],
                     cellar_judgment, sleep=2, min_days=30)
        await action('cellar_sparql_v5', parsed('EVIDENCE_X_V5_CELEX_IDS')[:10],
                     cellar_sparql_case, sleep=2, min_days=30)
    return summary


async def main():
    init_db()
    loop = "--loop" in sys.argv
    if loop and int(os.getenv("SYNC_INTERVAL_SECONDS", "21600")) < 3600:
        raise ValueError("Minimum worker interval is one hour")
    while True:
        log.info("Ingestion cycle: %s", await cycle())
        if not loop:
            return
        await asyncio.sleep(int(os.getenv("SYNC_INTERVAL_SECONDS", "21600")))


if __name__ == '__main__':
    asyncio.run(main())
