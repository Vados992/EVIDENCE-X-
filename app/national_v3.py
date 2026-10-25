"""National company records: official Spanish BORME index and controlled PT/DE extracts.

BORME index is NOT the signed official PDF. Portugal/Germany sources are researcher
uploads pending manual registry confirmation, never claims of live government APIs.
"""
import hashlib
import re
from datetime import date
from urllib.parse import urlsplit

from defusedxml import ElementTree
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Base, Source, Entity, RegistryIdentifier, uid, now
from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .evidence import capture, append_audit
from .official_v2 import fetch_official, UpstreamError

BORME = 'https://www.boe.es/datosabiertos/api/borme/sumario/'
OFFICIAL_REFERENCE = {
    'PT': {'registo.justica.gov.pt', 'justica.gov.pt', 'irn.justica.gov.pt'},
    'DE': {'www.handelsregister.de', 'www.unternehmensregister.de', 'www.bundesanzeiger.de'},
    'ES': {'www.boe.es', 'www.registradores.org', 'sede.registradores.org'}
}

class NationalFiling(Base):
    __tablename__ = 'national_filings'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    registry_id: Mapped[str] = mapped_column(String(100), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(500), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default='pending_manual_authentication')
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=now)


def validate_identifier(country: str, registry_id: str):
    country = country.upper()
    v = registry_id.strip().upper()
    if country == 'PT':
        if not re.fullmatch(r'\d{9}', v):
            raise ValueError('Portuguese NIPC must have nine digits')
        digits = list(map(int, v))
        control = 11 - sum(a*b for a,b in zip(digits[:8], range(9, 1, -1))) % 11
        if (0 if control >= 10 else control) != digits[8]:
            raise ValueError('Invalid Portuguese NIPC check digit')
    elif country == 'ES':
        if not re.fullmatch(r'[A-Z0-9]{9}', v):
            raise ValueError('Spanish company registry identifier must have 9 alphanumeric characters')
    elif country == 'DE':
        if not re.fullmatch(r'(?:HR[AB]|PR|VR|GNR)\s?\d{1,12}', v):
            raise ValueError('Expected German register abbreviation and registration number (HRB 12345)')
    else:
        raise ValueError('Supported jurisdictions: PT, ES, DE')
    return v


async def borme_index(db: Session, day: str, transport=None):
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError('Date must be YYYY-MM-DD') from exc
    url = BORME + day.replace('-', '')
    raw, final_url, media = await fetch_official(url, headers={'Accept': 'application/xml'}, limit=6_000_000, transport=transport)
    try:
        root = ElementTree.fromstring(raw)
    except Exception as exc:
        raise UpstreamError('BORME response is not valid XML; no index imported') from exc
    if 'borme' not in raw[:6000].decode('utf-8','ignore').lower():
        raise UpstreamError('Unexpected BORME index root/content; no import')
    src = capture(db, 'es_borme_daily_index', day, final_url, raw, 'application/xml')
    return {'source_id': src.id, 'sha256': src.sha256, 'date': day,
            'root_element': root.tag, 'state': 'official_index_captured_not_signed_filing',
            'warning': 'For legal authenticity download and validate original signed BORME PDF.'}


def filing_submit(db: Session, country: str, registry_id: str, legal_name: str, reference_url: str, original: bytes, media_type: str):
    country = country.upper()
    code = validate_identifier(country, registry_id)
    if not 2 <= len(legal_name.strip()) <= 500 or not original or len(original) > 8_000_000:
        raise ValueError('Legal name must be 2-500 characters and file must be 1-8 MB')
    if not (media_type in ('application/pdf', 'application/xml', 'text/xml', 'application/json') or media_type == 'text/plain'):
        raise ValueError('Only PDF, XML, JSON or text official extracts can be uploaded')
    host = (urlsplit(reference_url).hostname or '').lower()
    if host not in OFFICIAL_REFERENCE[country]:
        raise ValueError('Reference URL must point to the correct national registry host')
    # Upload is never promoted to authenticated official data by its URL or file name.
    source = capture(db, f'{country.lower()}_filing_upload', f'{code}:{hashlib.sha256(original).hexdigest()[:14]}',
                     reference_url, original, media_type, status='user_supplied_unverified')
    existing = db.scalars(select(NationalFiling).where(NationalFiling.source_id == source.id)).first()
    obj = existing or NationalFiling(country=country, registry_id=code,
                                    legal_name=legal_name.strip(), source_id=source.id)
    if not existing: db.add(obj)
    db.flush()
    append_audit(db, 'national_filing_submitted', {'filing': obj.id, 'source_id': source.id, 'country': country})
    return {'id': obj.id, 'source_id': source.id, 'status': obj.status,
            'notice': 'File hash verified locally; source authenticity not established.'}


def review_filing(db: Session, filing_id: str, source_checked: bool, rationale: str):
    filing = db.get(NationalFiling, filing_id)
    if not filing or filing.status != 'pending_manual_authentication':
        raise ValueError('Unknown or already reviewed filing')
    if len(rationale.strip()) < 40:
        raise ValueError('Independent registry verification rationale must contain 40+ characters')
    filing.status = 'registry_checked_manual_review' if source_checked else 'rejected'
    filing.reviewer_note = rationale
    # Do not change Source.source_status: uploaded original remains user-supplied.
    append_audit(db, 'national_filing_review', {'filing': filing_id, 'accepted': source_checked,
                                                  'reason': rationale[:1500]})
    return {'id': filing.id, 'status': filing.status, 'source_authentication': 'manual_reported_not_cryptographic'}
