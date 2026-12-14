#!/usr/bin/env python3
"""Read-only privacy-pattern inventory across fetched Git ref tips and commit metadata.

This is a triage aid, not a DLP certification or a substitute for human review.
Only redacted match summaries are written to the report.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9.-])")
PHONE = re.compile(r"(?<![A-Za-z0-9])(?:\+\d{1,3}[ .-]?)?(?:\(?\d{2,4}\)?[ .-])\d{3,4}[ .-]\d{3,4}(?![A-Za-z0-9])")
CASE_ID = re.compile(r"\\bEVX-PFE-\\d{4}-\\d{4}-\\d+\\b")
MAX_MATCHES = 2000


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def mask_email(value: str) -> str:
    local, _, domain = value.partition("@")
    parts = domain.split(".")
    host = parts[0] if parts else domain
    suffix = "." + parts[-1] if len(parts) > 1 else ""
    return (local[:1] or "*") + "***@" + (host[:1] or "*") + "***" + suffix


def mask_digits(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    return "***" + digits[-2:] if digits else "***"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="privacy-scan.json")
    args = parser.parse_args()

    refs = git("for-each-ref", "--format=%(refname)", "refs/remotes/origin", "refs/tags").decode().splitlines()
    report = {
        "scanner": "EVIDENCE-X read-only privacy pattern inventory",
        "scope": "tip trees of all fetched remote branches and tags; all reachable commit author/committer email metadata",
        "limitations": [
            "Pattern matching produces candidates, not confirmed personal data.",
            "No reliable automated detection of names, postal addresses, identity documents, or contextual confidential content.",
            "Binary files and files that cannot be decoded as UTF-8 are counted but not inspected.",
            "A human must review every candidate and inspect the substantive content of all public files and artifacts."
        ],
        "refs_scanned": len(refs),
        "branch_refs": [r for r in refs if r.startswith("refs/remotes/origin/")],
        "tag_refs": [r for r in refs if r.startswith("refs/tags/")],
        "text_blobs_scanned": 0,
        "binary_or_non_utf8_blobs_skipped": 0,
        "candidate_counts": {},
        "candidates": [],
        "commit_metadata_email_candidates": [],
        "manual_review_required": True
    }

    seen = set()
    counts = Counter()
    for ref in refs:
        try:
            entries = git("ls-tree", "-r", "-z", "--full-tree", ref).split(b"\0")
        except subprocess.CalledProcessError:
            continue
        for entry in entries:
            if not entry or b"\t" not in entry:
                continue
            meta, path_b = entry.split(b"\t", 1)
            fields = meta.split()
            if len(fields) < 3 or fields[1] != b"blob":
                continue
            blob_sha = fields[2].decode("ascii", "ignore")
            path = path_b.decode("utf-8", "replace")
            key = (ref, blob_sha)
            if key in seen:
                continue
            seen.add(key)
            try:
                raw = git("cat-file", "-p", blob_sha)
                if b"\0" in raw:
                    report["binary_or_non_utf8_blobs_skipped"] += 1
                    continue
                text = raw.decode("utf-8")
            except (subprocess.CalledProcessError, UnicodeDecodeError):
                report["binary_or_non_utf8_blobs_skipped"] += 1
                continue
            report["text_blobs_scanned"] += 1
            for line_no, line in enumerate(text.splitlines(), 1):
                for match in EMAIL.finditer(line):
                    prefix = line[max(0, match.start() - 100):match.start()]
                    if re.search(r"https?://[^\\s]*$", prefix):
                        continue  # URL userinfo in SSRF test cases, not a contact address
                    counts["email"] += 1
                    if len(report["candidates"]) < MAX_MATCHES:
                        report["candidates"].append({
                            "ref": ref, "path": path, "line": line_no,
                            "type": "email", "masked_value": mask_email(match.group(0))
                        })
                if CASE_ID.search(line):
                    continue  # Numeric case identifier, not a phone number
                for match in PHONE.finditer(line):
                    candidate = match.group(0)
                    if len(re.sub(r"\D", "", candidate)) < 8:
                        continue
                    counts["phone_candidate"] += 1
                    if len(report["candidates"]) < MAX_MATCHES:
                        report["candidates"].append({
                            "ref": ref, "path": path, "line": line_no,
                            "type": "phone_candidate", "masked_value": mask_digits(candidate)
                        })

    try:
        emails = git("log", "--all", "--format=%ae%n%ce").decode("utf-8", "replace").splitlines()
    except subprocess.CalledProcessError:
        emails = []
    unique_emails = sorted({e.strip() for e in emails if "@" in e})
    report["commit_metadata_email_candidates"] = [
        {"masked_value": mask_email(e)} for e in unique_emails
    ]
    report["commit_metadata_email_count"] = len(unique_emails)
    report["candidate_counts"] = dict(counts)
    report["candidates_truncated"] = sum(counts.values()) > len(report["candidates"])
    Path(args.output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "refs_scanned": report["refs_scanned"],
        "branch_count": len(report["branch_refs"]),
        "tag_count": len(report["tag_refs"]),
        "text_blobs_scanned": report["text_blobs_scanned"],
        "candidate_counts": report["candidate_counts"],
        "unique_commit_metadata_emails": report["commit_metadata_email_count"],
        "report": args.output,
        "manual_review_required": True
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
