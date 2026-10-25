"""Externally verifiable Ed25519 research packet signatures with optional RFC3161 receipts.

Key identity MUST be pinned by the verifier; an embedded public key alone is NOT trusted.
TSA responses have to be cryptographically validated against independently maintained
TSA certificate trust anchors. A signature or RFC3161 receipt is not necessarily eIDAS qualified.
"""
import base64
import hashlib
import io
import json
import os
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives import serialization

from .archive import verify_packet
from .evidence import encode


def b64(data):
    return base64.b64encode(data).decode('ascii')


def unb64(data):
    return base64.b64decode(data, validate=True)


def private_signing_key():
    raw = os.getenv('EVIDENCE_X_SIGNING_PRIVATE_KEY', '')
    if not raw:
        raise ValueError('No Ed25519 signing key configured')
    private = unb64(raw)
    if len(private) != 32:
        raise ValueError('Ed25519 secret key must be 32 raw bytes (base64 encoded)')
    return Ed25519PrivateKey.from_private_bytes(private)


def sign_packet(packet: bytes, signer='institutional_research_service'):
    verify_packet(packet)
    key=private_signing_key()
    public = key.public_key().public_bytes(encoding=serialization.Encoding.Raw,
                                          format=serialization.PublicFormat.Raw)
    assertion={'format':'evidence-x-ed25519-packet/v1','signed_at_utc_untrusted':datetime.now(timezone.utc).isoformat(),
               'packet_sha256':hashlib.sha256(packet).hexdigest(),
               'signer_key_id':os.getenv('EVIDENCE_X_SIGNING_KEY_ID','local-development-key'),
               'signer_label':signer,
               'limitations':'Signature authenticates the byte digest against a pinned key; not a qualified electronic signature, legal finding, or proof of publication time.'}
    payload=encode(assertion).encode()
    signature=key.sign(payload)
    return {'assertion':assertion,'signature_base64':b64(signature),'public_key_base64_untrusted':b64(public)}


def trusted_signer_map():
    mapping=json.loads(os.getenv('EVIDENCE_X_TRUSTED_SIGNERS_JSON','{}'))
    if not isinstance(mapping,dict):
        raise ValueError('Trust store must be a mapping key-id -> base64 public key')
    return mapping


def verify_signature(packet: bytes, signed: dict, trusted: dict | None=None):
    verify_packet(packet)
    assertion = signed['assertion']
    if assertion['format'] != 'evidence-x-ed25519-packet/v1':
        raise ValueError('Unsupported signature format')
    if assertion['packet_sha256'] != hashlib.sha256(packet).hexdigest():
        raise ValueError('Packet hash mismatch')
    keys=trusted if trusted is not None else trusted_signer_map()
    key_bytes=keys.get(assertion['signer_key_id'])
    if key_bytes is None:
        raise ValueError('Signer key is not pinned in an independent trust store')
    key=Ed25519PublicKey.from_public_bytes(unb64(key_bytes))
    key.verify(unb64(signed['signature_base64']), encode(assertion).encode())
    return {'signature_valid':True,'key_id':assertion['signer_key_id'],
            'packet_sha256':assertion['packet_sha256'],
            'qualified_eidas_signature':False}


async def rfc3161_receipt(digest_hex: str, *, tsa_url: str, trust_chain: str, transport=None):
    """Generate and validate a TSA token using OpenSSL ts query/verify.

    Trust-chain location is explicit and configured independently of the TSA. Never use
    `-noverify`. This does NOT determine eIDAS qualified status.
    """
    from urllib.parse import urlsplit
    host=(urlsplit(tsa_url).hostname or '').lower()
    allowed=set(filter(None, os.getenv('EVIDENCE_X_TSA_ALLOWED_HOSTS','').split(',')))
    if not tsa_url.startswith('https://') or host not in allowed:
        raise ValueError('TSA URL must use HTTPS and an explicitly allowlisted host')
    if not os.path.isfile(trust_chain):
        raise ValueError('Independent TSA trust-chain PEM is required')
    with tempfile.TemporaryDirectory() as temp:
        request_path=os.path.join(temp,'request.tsq')
        receipt_path=os.path.join(temp,'receipt.tsr')
        request=subprocess.run(['openssl','ts','-query','-digest',digest_hex,'-sha256','-cert','-out',request_path],
                               capture_output=True,timeout=15)
        if request.returncode: raise ValueError('OpenSSL could not produce RFC3161 request')
        with open(request_path,'rb') as f: query=f.read()
        async with httpx.AsyncClient(timeout=20,follow_redirects=False,transport=transport) as client:
            response=await client.post(tsa_url,content=query,
                 headers={'Content-Type':'application/timestamp-query','Accept':'application/timestamp-reply'})
        if response.status_code!=200 or len(response.content)>100_000:
            raise ValueError('TSA rejected timestamp request or reply is too large')
        with open(receipt_path,'wb') as f:f.write(response.content)
        validation=subprocess.run(['openssl','ts','-verify','-digest',digest_hex,
                 '-in',receipt_path,'-CAfile',trust_chain],capture_output=True,timeout=15)
        if validation.returncode:
            raise ValueError('RFC3161 receipt failed cryptographic chain/imprint validation')
        return response.content


def assemble_attested_packet(packet: bytes, signed: dict, timestamp_token: bytes | None = None):
    verify_signature(packet,signed)  # fail closed if public key not pinned
    target=io.BytesIO()
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('research-packet.zip',packet)
        z.writestr('attestation.json',encode(signed).encode())
        if timestamp_token: z.writestr('rfc3161-unqualified-unless-independently-assessed.tsr',timestamp_token)
        z.writestr('VALIDATION.txt', 'The detached Ed25519 signature is over the nested research-packet.zip bytes.\n'
             'TSA receipt, if present, needs independent OpenSSL/DSS trusted validation.\n'
             'Not automatically a qualified eIDAS signature, qualified timestamp, or certified court dossier.\n')
    return target.getvalue()
