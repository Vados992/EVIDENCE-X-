"""Independent, offline manifest and content consistency verification.

Does not access network and cannot independently certify source authenticity,
verify TLS after the fact, establish payment evidence or make guilt judgments.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse
import zipfile

from .pfizer_primary_capture_v8 import ALLOWED_HOSTS, SOURCES, BAD_MARKERS


def verify_bundle(path: Path):
    errors=[]
    with zipfile.ZipFile(path) as z:
        members=z.namelist()
        if len(members)!=len(set(members)) or "capture-receipt.json" not in members:
            return {"ok":False,"errors":["Duplicate or missing manifest"],"verified_count":0}
        receipt=json.loads(z.read("capture-receipt.json"))
        if receipt.get("schema")!="evidence-x-pfizer-primaries-v0.8":
            errors.append("Invalid manifest format")
        expected={"capture-receipt.json"}
        captured=0
        catalog={s.id:s for s in SOURCES}
        for item in receipt.get("observations", []):
            spec=catalog.get(item.get("id"))
            if spec is None or item.get("requested_url")!=spec.url:
                errors.append("Unrecognised document identity/source")
                continue
            if item.get("status")!="captured_unreviewed":
                if item.get("stored_path"):
                    errors.append("Uncaptured record references stored evidence")
                continue
            name=item.get("stored_path","")
            ext={"html":".html","json":".json","pdf":".pdf"}[spec.media]
            if name!=f"originals/{spec.id}{ext}":
                errors.append(f"Unsafe/mismatched filename {spec.id}")
                continue
            expected.add(name)
            if name not in members:
                errors.append(f"Missing {name}")
                continue
            raw=z.read(name)
            if hashlib.sha256(raw).hexdigest()!=item.get("sha256") or len(raw)!=item.get("bytes"):
                errors.append(f"Hash/length mismatch for {spec.id}")
                continue
            if urlparse(item.get("effective_url", "")).hostname not in ALLOWED_HOSTS:
                errors.append(f"External final host in {spec.id}")
                continue
            if spec.media=="pdf" and not raw.startswith(b"%PDF-"):
                errors.append(f"PDF signature mismatch {spec.id}")
                continue
            if spec.media=="html" and not all(m.lower().encode() in raw.lower() for m in spec.markers):
                errors.append(f"Missing document markers {spec.id}")
                continue
            if any(token in raw[:150000].lower() for token in BAD_MARKERS):
                errors.append(f"Anti-bot response mistaken for original {spec.id}")
                continue
            if spec.media=="json":
                obj=json.loads(raw)
                if spec.id.startswith("gleif_") and (obj.get("data") or {}).get("id")!=spec.url.rsplit("/",1)[-1]:
                    errors.append(f"GLEIF identity mismatch {spec.id}")
                    continue
                if spec.id=="sec_pfizer_submissions" and str(obj.get("cik"))!="78003":
                    errors.append("SEC CIK mismatch")
                    continue
            captured+=1
        if set(members)!=expected:
            errors.append("Archive inventory differs from receipt")
        if captured!=receipt.get("sources_captured"):
            errors.append("Recorded captured count inconsistent")
    return {"ok":not errors,"verified_count":captured,"errors":errors,
            "total_reported":receipt.get("sources_expected"),"blocked_count":receipt.get("sources_blocked_or_unavailable"),
            "archive_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "notice":"Independent integrity verification only; authenticity and legal conclusions require human review."}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("bundle")
    p.add_argument("--output",default="")
    args=p.parse_args()
    out=verify_bundle(Path(args.bundle))
    if args.output:
        Path(args.output).write_text(json.dumps(out,indent=2),encoding="utf-8")
    print("INDEPENDENT_VERIFICATION="+json.dumps(out),flush=True)
    raise SystemExit(0 if out["ok"] else 1)

if __name__=="__main__":
    main()
