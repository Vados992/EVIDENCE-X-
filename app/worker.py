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

from .connectors import gleif_import, ted_search
from .db import Session, init_db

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
