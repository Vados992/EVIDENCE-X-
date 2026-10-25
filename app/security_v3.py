"""Server-side API key RBAC and transparent authenticated encryption of source bytes.

API keys are never emitted in evidence files. Historic plaintext rows remain readable and
must be re-encrypted using tools/encrypt_existing.py before production use.
"""
import base64
import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from contextvars import ContextVar

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.types import LargeBinary, TypeDecorator

CURRENT_ACTOR = ContextVar('evidence_x_current_actor', default='system')
ROLE_RANK = {'viewer': 1, 'investigator': 2, 'reviewer': 3, 'admin': 4}
MAGIC = b'EVXENC1:'

@dataclass(frozen=True)
class Principal:
    actor: str
    role: str


def identify(secret: str | None) -> Principal | None:
    if not secret:
        return None
    admin_key = os.getenv('EVIDENCE_X_API_KEY', '')
    if admin_key and hmac.compare_digest(secret, admin_key):
        return Principal('legacy_admin', 'admin')
    digest = hashlib.sha256(secret.encode()).hexdigest()
    try:
        definitions = json.loads(os.getenv('EVIDENCE_X_KEY_ROLES_JSON', '{}'))
    except (ValueError, TypeError):
        return None
    if not isinstance(definitions, dict):
        return None
    for expected, item in definitions.items():
        if not isinstance(expected, str) or len(expected) != 64:
            continue
        if hmac.compare_digest(digest, expected) and isinstance(item, dict):
            actor, role = item.get('actor'), item.get('role')
            if isinstance(actor, str) and 1 <= len(actor) <= 100 and role in ROLE_RANK:
                return Principal(actor, role)
    return None


def require_minimum(principal: Principal, role: str) -> bool:
    return ROLE_RANK.get(principal.role, 0) >= ROLE_RANK[role]


def fernet():
    key = os.getenv('EVIDENCE_X_EVIDENCE_KEY', '')
    return Fernet(key.encode()) if key else None


class EncryptedEvidence(TypeDecorator):
    """Encrypt at SQLAlchemy boundary; plaintext retained only in process memory.

    Key rotation requires a controlled migration and an offline backup; no auto-rotation.
    """
    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        key = fernet()
        if os.getenv('EVIDENCE_X_REQUIRE_ENCRYPTION') == '1' and key is None:
            raise ValueError('Evidence encryption is mandatory but EVIDENCE_X_EVIDENCE_KEY is unset')
        return MAGIC + key.encrypt(bytes(value)) if key else bytes(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.startswith(MAGIC):
            key = fernet()
            if key is None:
                raise ValueError('Encrypted evidence requires EVIDENCE_X_EVIDENCE_KEY')
            try:
                return key.decrypt(value[len(MAGIC):])
            except InvalidToken as exc:
                raise ValueError('Cannot authenticate encrypted evidence: wrong key or corruption') from exc
        if os.getenv('EVIDENCE_X_REJECT_LEGACY_PLAINTEXT') == '1':
            raise ValueError('Legacy plaintext evidence encountered; run offline encryption migration')
        return value


def production_check(database_url: str):
    if not database_url.startswith('postgresql'):
        return
    if os.getenv('EVIDENCE_X_REQUIRE_ENCRYPTION') != '1':
        raise RuntimeError('PostgreSQL mode requires EVIDENCE_X_REQUIRE_ENCRYPTION=1')
    if fernet() is None:
        raise RuntimeError('PostgreSQL mode requires valid EVIDENCE_X_EVIDENCE_KEY (Fernet)')
    if len(os.getenv('EVIDENCE_X_API_KEY', '')) < 32:
        raise RuntimeError('PostgreSQL mode requires an admin key with 32+ characters')
