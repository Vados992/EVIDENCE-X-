"""Lawful official court-document retrieval, independently reviewable byte provenance.

No anti-bot circumvention. A PDF magic signature and a trusted-domain URL do not
prove judicial authenticity or the legal correctness of an extracted assertion.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base, Source, uid
from .evidence import capture, append_audit, validate_url
from .connectors import UpstreamError

COURT_HOSTS = frozenset({'eur-lex.europa.eu','curia.europa.eu',
    'publications.europa.eu','op.europa.eu'})
CELEX_PATTERN = re.compile(r'6\d{4}[A-Z]{1,3}\d{4}')
MAX_COURT_BYTES = 16_000_000


class CourtDocument(Base):
    __tablename__ = 'court_documents_v6'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    celex: Mapped[str] = mapped_column(String(30), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    retrieved_url: Mapped[str] = mapped_column(Text, nullable=False)
    format: Mapped[str] = mapped_column(String(30), nullable=False)
    review_state: Mapped[str] = mapped_column(String(30), default='awaiting_human_verification', nullable=False)
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    reviewer_actor: Mapped[str | None] = mapped_column(String(100))
    __table_args__ = (UniqueConstraint('source_id','celex','language',name='unique_v6_court_source'),)


def _court_host(url: str) -> str:
    validate_url(url)
    parts = urlsplit(url)
    if parts.hostname not in COURT_HOSTS or parts.username or parts.password or parts.port not in (None, 443):
        raise ValueError('Only HTTPS official EU court / Publications Office domains are permitted')
    return parts.hostname


async def download_court_pdf(url: str, *, transport=None):
    """Follow at most 3 official-only redirects, record final URL, reject challenges.

    Transport injection is for deterministic unit tests; operator requests require
    an allowlisted official URL, not an arbitrary website or search-result URL.
    """
    _court_host(url)
    async with httpx.AsyncClient(timeout=35, follow_redirects=False,
            headers={'User-Agent':'EVIDENCE-X/0.6 source-preserving academic research',
                     'Accept':'application/pdf'},transport=transport,trust_env=False) as client:
        current=url
        for hop in range(4):
            try:
                async with client.stream('GET',current) as resp:
                    if resp.is_redirect:
                        if hop >= 3:raise UpstreamError('Official document redirect depth exceeded')
                        loc=resp.headers.get('location','')
                        if not loc:raise UpstreamError('Redirect without location')
                        target=urljoin(str(resp.request.url),loc)
                        try:_court_host(target)
                        except ValueError as exc:raise UpstreamError('Redirect outside trusted EU domains') from exc
                        current=target
                        continue
                    if resp.status_code != 200:
                        raise UpstreamError(f'Official court endpoint returned HTTP {resp.status_code}')
                    payload=bytearray()
                    async for chunk in resp.aiter_bytes():
                        payload.extend(chunk)
                        if len(payload)>MAX_COURT_BYTES:raise UpstreamError('Court document larger than 16 MB')
                    data=bytes(payload)
                    media=resp.headers.get('content-type','').lower().split(';')[0].strip()
                    if media not in {'application/pdf','application/octet-stream'}:
                        raise UpstreamError('Court response was not a PDF: likely HTML or authentication page')
                    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-4096:]:
                        raise UpstreamError('Incomplete/invalid PDF signature; original not captured')
                    return data,str(resp.request.url)
            except httpx.HTTPError as exc:
                raise UpstreamError(f'Official court HTTP transport failure: {type(exc).__name__}') from exc
    raise UpstreamError('Document not available after redirects')


async def capture_court_document(db: Session, celex: str, language: str, official_url: str, *, transport=None):
    if not CELEX_PATTERN.fullmatch(celex):raise ValueError('Invalid CELEX identifier')
    if language not in {'en','fr','de','es','pt','it'}:raise ValueError('Invalid court document language')
    data,final_url=await download_court_pdf(official_url,transport=transport)
    src=capture(db,'court_original_pdf_v6',f'{celex}:{language}',final_url,data,
                'application/pdf',status='official_domain_pdf_unreviewed')
    doc=db.scalar(select(CourtDocument).where(CourtDocument.source_id==src.id,
                       CourtDocument.celex==celex,CourtDocument.language==language))
    if not doc:
        doc=CourtDocument(celex=celex,language=language,source_id=src.id,
                          retrieved_url=final_url,format='PDF')
        db.add(doc);db.flush()
        append_audit(db,'v6_court_original_captured',{'id':doc.id,'source_id':src.id,'sha256':src.sha256})
    return {'document_id':doc.id,'source_id':src.id,'sha256':src.sha256,'bytes':len(data),
            'source_url':final_url,'status':doc.review_state,
            'warning':'PDF bytes from allowlisted official host. CELEX identity and legal meaning require human review.'}


def verify_court_identity(db: Session, document_id: str, decision: str, reviewer: str, rationale: str):
    doc=db.get(CourtDocument,document_id)
    if not doc or doc.review_state != 'awaiting_human_verification':
        raise ValueError('Unknown or previously reviewed document')
    if decision not in {'confirmed','rejected'} or len(rationale.strip())<40:
        raise ValueError('Explicit verification decision and legal rationale required (40+ chars)')
    src=db.get(Source,doc.source_id)
    if not src or hashlib.sha256(src.payload).hexdigest()!=src.sha256:
        raise ValueError('Document integrity verification failed')
    doc.review_state='identity_reviewed_confirmed' if decision=='confirmed' else 'identity_reviewed_rejected'
    doc.reviewer_actor=reviewer;doc.reviewer_note=rationale.strip()
    append_audit(db,'v6_court_identity_reviewed',{'document_id':doc.id,'state':doc.review_state},actor=reviewer)
    return {'document_id':doc.id,'review_state':doc.review_state,'sha256':src.sha256,
            'warning':'Identity review does not determine guilt, legal holdings, or admissibility.'}


async def resolve_official_court_celex(db: Session, celex: str, language='en', *, transport=None):
    """Resolve official CELLAR/SPARQL candidate by CELEX, then preserve source and review gate.

    Reuses the versioned v5 official SPARQL adapter. A blocked PDF means *metadata only*.
    No second copy is fabricated from snippets or from nonofficial mirrors.
    """
    from .structured_v5 import cellar_sparql_case
    if not CELEX_PATTERN.fullmatch(celex):
        raise ValueError('Invalid CELEX identifier')
    if language not in {'en','fr','de','es','pt'}:
        raise ValueError('Unsupported language for official SPARQL resolution')
    receipt=await cellar_sparql_case(db,celex,language,transport=transport)
    if not receipt.get('document'):
        return {'status':'metadata_only_no_official_pdf', 'celex':celex,
                'metadata_source_id':receipt.get('source_id'),
                'candidate_count':receipt.get('pdf_candidates',0),
                'warning':'Official judicial original not captured; no court text is available for automated assertion.'}
    ref=receipt['document']
    src=db.get(Source,ref['source_id'])
    if not src or hashlib.sha256(src.payload).hexdigest()!=src.sha256:
        raise UpstreamError('Source content failed integrity authentication')
    _court_host(src.source_url)
    if not src.payload.startswith(b'%PDF-') or b'%%EOF' not in src.payload[-4096:]:
        raise UpstreamError('Downloaded candidate is not a complete signed-off PDF structure')
    doc=db.scalar(select(CourtDocument).where(CourtDocument.source_id==src.id,
                     CourtDocument.celex==celex,CourtDocument.language==language))
    if not doc:
        doc=CourtDocument(celex=celex,language=language,source_id=src.id,
                          retrieved_url=src.source_url,format='PDF')
        db.add(doc);db.flush()
        append_audit(db,'v6_court_original_resolved',{'id':doc.id,'sha256':src.sha256,
                      'celex':celex,'source_id':src.id})
    return {'status':'pdf_captured_pending_identity_review','celex':celex,
            'document_id':doc.id,'source_id':src.id,'sha256':src.sha256,
            'metadata_source_id':receipt.get('source_id'),
            'warning':'Exact official PDF bytes saved, but document meaning/identity await independent review.'}
