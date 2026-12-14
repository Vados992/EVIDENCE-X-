"""Scheduled EVIDENCE-X v0.17 discovery worker."""
import argparse, asyncio, logging, os, time
from .db import Session, init_db
from .discovery_v17 import run_due_campaigns
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("evidence_x.discovery_worker")
async def cycle():
    with Session() as db:
        results = await run_due_campaigns(db, limit=10)
        db.commit()
    for item in results: log.info("campaign run: %s", item)
    return len(results)
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--interval", type=int, default=int(os.getenv("DISCOVERY_POLL_SECONDS","60")))
    args = parser.parse_args()
    if not 10 <= args.interval <= 3600: raise SystemExit("poll interval must be 10–3600 seconds")
    init_db()
    if not args.loop: asyncio.run(cycle()); return
    while True:
        try: asyncio.run(cycle())
        except Exception: log.exception("Discovery cycle failed; next cycle will retry")
        time.sleep(args.interval)
if __name__ == "__main__": main()
