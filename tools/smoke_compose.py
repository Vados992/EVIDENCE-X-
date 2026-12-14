#!/usr/bin/env python3
"""End-to-end smoke check for a fresh Docker Compose deployment."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = os.getenv("EVIDENCE_X_SMOKE_BASE_URL", "http://127.0.0.1:8018")
FEED_URL = "https://www.bundestag.de/static/appdata/includes/rss/gesundheit.rss"
CAMPAIGN_NAME = "EVIDENCE-X clean-install worker smoke"


def request(path: str, *, key: str | None = None, method: str = "GET", payload: dict | None = None, timeout: int = 20):
    headers = {"Accept": "application/json"}
    if key:
        headers["X-Evidence-Key"] = key
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"body": body[:500]}
        return exc.code, parsed


def running_services() -> set[str]:
    result = subprocess.run(
        ["docker", "compose", "ps", "--services", "--status", "running"],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def worker_logs() -> str:
    result = subprocess.run(
        ["docker", "compose", "logs", "--no-color", "--tail=300", "discovery-worker"],
        check=False, capture_output=True, text=True, timeout=30,
    )
    return result.stdout + result.stderr


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=600, help="Maximum seconds to wait for a worker campaign run")
    args = parser.parse_args()
    key = os.getenv("EVIDENCE_X_API_KEY")
    if not key:
        raise SystemExit("ERROR: EVIDENCE_X_API_KEY must be exported in the smoke-test process.")
    if len(key) < 32:
        raise SystemExit("ERROR: EVIDENCE_X_API_KEY must contain at least 32 characters.")

    deadline = time.monotonic() + args.timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            status, health = request("/health")
            if status == 200 and health.get("status") == "ok":
                break
        except Exception as exc:
            last_error = str(exc)
        time.sleep(3)
    else:
        raise SystemExit(f"FAIL: API did not become available. Last error: {last_error}")

    status, _ = request("/health/ready")
    if status != 401:
        raise SystemExit(f"FAIL: unauthenticated readiness should return 401, got {status}")
    status, ready = request("/health/ready", key=key)
    if status != 200 or ready.get("database") != "postgresql" or ready.get("schema_migrated") is not True or ready.get("encryption_configured") is not True:
        raise SystemExit(f"FAIL: authenticated readiness check failed: HTTP {status}, body={ready}")

    services = running_services()
    required_services = {"postgres", "api", "worker", "discovery-worker"}
    if not required_services.issubset(services):
        raise SystemExit(f"FAIL: expected running services {sorted(required_services)}, found {sorted(services)}")

    status, created = request("/v17/discovery/campaigns", key=key, method="POST", payload={
        "name": CAMPAIGN_NAME,
        "provider": "official_feed",
        "query": "EVIDENCE_X_CI_SMOKE_NO_MATCH_8472",
        "target_url": FEED_URL,
        "jurisdiction": "DE",
        "interval_hours": 24,
    })
    if status not in (200, 201) or not created.get("id"):
        raise SystemExit(f"FAIL: could not create worker smoke campaign: HTTP {status}, body={created}")
    campaign_id = created["id"]

    print("PASS: API is live; authentication and PostgreSQL/Alembic/encryption readiness verified.")
    print("PASS: API, PostgreSQL, source worker and Discovery Worker containers are running.")
    print("Waiting for Discovery Worker to execute the isolated smoke campaign before bootstrapping the starter set.")

    while time.monotonic() < deadline:
        status, data = request("/v17/discovery/campaigns", key=key)
        if status == 200:
            campaign = next((item for item in data.get("campaigns", []) if item.get("id") == campaign_id), None)
            if campaign and campaign.get("last_run_at"):
                logs = worker_logs()
                if "campaign run:" not in logs:
                    time.sleep(3)
                    continue
                status, hits = request("/v17/discovery/hits?campaign_id=" + campaign_id, key=key)
                if status != 200 or not isinstance(hits.get("hits"), list):
                    raise SystemExit(f"FAIL: hits endpoint did not return a valid response: HTTP {status}, body={hits}")
                status, bootstrap = request("/v17/discovery/campaigns/bootstrap-vaccine-case", key=key, method="POST")
                if status != 200 or len(bootstrap.get("created", [])) + len(bootstrap.get("existing", [])) < 10:
                    raise SystemExit(f"FAIL: starter campaign bootstrap did not return ten campaigns: HTTP {status}, body={bootstrap}")
                print("PASS: Discovery Worker executed the due campaign and persisted last_run_at.")
                print(f"PASS: campaign hits endpoint responds ({len(hits['hits'])} hit(s); zero hits is not interpreted as absence).")
                print("PASS: ten idempotent starter campaigns bootstrapped.")
                print("Worker log excerpt:")
                for line in logs.splitlines():
                    if "campaign run:" in line:
                        print(line[-1200:])
                print("NOTE: this smoke test validates worker execution and persistence; external-source success is assessed from each run status.")
                return 0
        time.sleep(5)

    logs = worker_logs()
    raise SystemExit("FAIL: Discovery Worker did not record execution of the smoke campaign before timeout.\n" + logs[-5000:])


if __name__ == "__main__":
    raise SystemExit(main())
