"""Independently check a signed research packet against a separately pinned public key.

Usage:
 EVIDENCE_X_TRUSTED_SIGNERS_JSON='{"institution-key":"<base64-public-key>"}' \
 python tools/verify_attested.py signed-research.zip
 If an RFC3161 reply is present, specify EVIDENCE_X_TSA_TRUST_CHAIN for PEM trust chain.
 This is cryptographic validation only; it is not eIDAS qualification or legal admissibility.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from app.attest_v3 import verify_signature


def check(path):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist())>120_000_000:
            raise ValueError('Oversized envelope')
        if not {'research-packet.zip','attestation.json'} <= set(z.namelist()):
            raise ValueError('Missing research packet or attestation')
        packet=z.read('research-packet.zip')
        signature=json.loads(z.read('attestation.json'))
        result=verify_signature(packet,signature)
        for member in z.namelist():
            if member.endswith('.tsr'):
                ca=os.getenv('EVIDENCE_X_TSA_TRUST_CHAIN','')
                if not Path(ca).is_file():
                    raise ValueError('RFC3161 trust chain required to validate provided TSA token')
                with tempfile.TemporaryDirectory() as folder:
                    reply=Path(folder)/'reply.tsr';reply.write_bytes(z.read(member))
                    r=subprocess.run(['openssl','ts','-verify','-digest',hashlib.sha256(packet).hexdigest(),
                                      '-in',str(reply),'-CAfile',ca],capture_output=True,timeout=15)
                    if r.returncode:
                        raise ValueError('RFC3161 cryptographic verification failed')
                result['rfc3161_cryptographic_validation']=True
                result['qualified_eidas_timestamp']='not assessed'
        return result

if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('Usage: python tools/verify_attested.py research-attested.zip')
    print(json.dumps(check(sys.argv[1]),indent=2))
