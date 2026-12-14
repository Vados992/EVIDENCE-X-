"""EVIDENCE-X v0.16: bounded *whole PDF* processing with no silent missing pages.

Runs using preserved source bytes. All extracted statements remain unreviewed proposals.
This module never treats a page-processed signal as source authenticity or a fact finding.
"""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

MAX_PDF_PAGES = 2000
MAX_WINDOWS = 300
MAX_SAVED_CANDIDATES = 1200
MAX_REVIEW_PREVIEWS = 40
MIN_TEXT_LENGTH = 30


@dataclass(frozen=True)
class PageObservation:
    page: int
    characters: int
    sha256: str
    low_text: bool


def original_pdf_observations(raw: bytes, *, expected_sha256: str, max_pdf_pages: int = MAX_PDF_PAGES) -> dict:
    """Inspect *every* page, never claim OCR or semantic understanding.

    Page hashes apply to extracted text, not page graphics. Caller verifies original hash.
    A low-text page might be blank, graphical, scanned or an extraction failure.
    """
    from pypdf import PdfReader

    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError('SOURCE_INTEGRITY_FAILURE')
    if not raw.startswith(b'%PDF-'):
        raise ValueError('INVALID_PDF_MAGIC')
    reader = PdfReader(io.BytesIO(raw), strict=False)
    total = len(reader.pages)
    if total < 1 or total > max_pdf_pages:
        raise ValueError('PDF_PAGE_COUNT_EXCEEDS_BUDGET')
    observations: list[PageObservation] = []
    for idx in range(total):
        try:
            text = reader.pages[idx].extract_text() or ''
        except Exception as exc:
            raise ValueError(f'PDF_PAGE_EXTRACTION_FAILED:{idx+1}:{type(exc).__name__}') from exc
        observations.append(PageObservation(idx + 1, len(text),
              hashlib.sha256(text.encode('utf-8')).hexdigest(),len(text.strip()) < MIN_TEXT_LENGTH))
    return {'total_pages':total,'pages_visited':len(observations),
        'page_observations':[p.__dict__ for p in observations],
        'low_text_page_numbers':[p.page for p in observations if p.low_text],
        'original_sha256':expected_sha256,'text_fidelity_verified':False,
        'ocr_performed':False,
        'warning':'Page extraction is not semantic validation. Image-only or graphical contents may be missed.'}


def extract_entire_source(db, *, source_id: str, subject_id: str, scope_key: str,
                          max_pages: int = 20, extract_page_window=None) -> dict:
    """Adapter for v0.15 run_cycle extractor; max_pages means per-window budget.

    Extracts all PDF pages in consecutive, disjoint windows. Error in any window raises
    and v0.15's transaction savepoint rolls back earlier proposals for that source.
    Partial PDFs / low text pages are **not** classified as comprehensively analyzed.
    """
    from .db import Source
    from .semantic_v13 import MAX_BYTES, extract_source

    src = db.get(Source, source_id)
    if src is None:
        raise ValueError('SOURCE_NOT_FOUND')
    if not 1 <= max_pages <= 40:
        raise ValueError('INVALID_WINDOW_PAGE_BUDGET')
    if extract_page_window is None:
        extract_page_window = extract_source
    media = (src.media_type or '').split(';')[0].lower().strip()
    if media != 'application/pdf':
        return extract_page_window(db, source_id=source_id, subject_id=subject_id,
                                   scope_key=scope_key, max_pages=max_pages)
    if len(src.payload) > MAX_BYTES:
        raise ValueError('DOCUMENT_EXCEEDS_EXISTING_V13_SOURCE_BYTE_LIMIT')

    obs = original_pdf_observations(src.payload, expected_sha256=src.sha256)
    total = obs['total_pages']
    windows = (total + max_pages - 1) // max_pages
    if windows > MAX_WINDOWS:
        raise ValueError('DOCUMENT_EXCEEDS_WINDOW_BUDGET')
    ids: set[str] = set()
    previews: list[dict] = []
    for start in range(1, total + 1, max_pages):
        step = extract_page_window(db, source_id=source_id, subject_id=subject_id,
                                   scope_key=scope_key, start_page=start, max_pages=max_pages)
        expected = list(range(start, min(start + max_pages, total + 1)))
        completed = []
        for entry in step.get('pages_processed', []):
            if not isinstance(entry, str) or not entry.startswith('pdf:page:'):
                raise ValueError('UNTRUSTED_PAGE_LOCATOR')
            completed.append(int(entry.rsplit(':', 1)[1]))
        if completed != expected:
            raise ValueError(f'MISSING_PAGES_IN_EXTRACTOR_RESULT:{start}')
        for c in step.get('candidates', []):
            candidate_id = c.get('id')
            if candidate_id:
                ids.add(candidate_id)
                if len(previews) < MAX_REVIEW_PREVIEWS:
                    previews.append(c)
            if len(ids) > MAX_SAVED_CANDIDATES:
                raise ValueError('TOO_MANY_UNREVIEWED_CANDIDATES_PER_DOCUMENT')
    low = obs['low_text_page_numbers']
    return {'status':'CANDIDATES_ONLY_NOT_VERIFIED',
            'source_id':source_id, 'source_sha256':src.sha256,
            'count':len(ids), 'candidates':previews,
            'pages_processed':[f'pdf:page:{i}' for i in range(1, total + 1)],
            'pdf_total_pages':total,
            'whole_document_checked':not low,
            'coverage_warning': ('LOW_TEXT_PAGES_NO_OCR_POSSIBLE_SCANNED_CONTENT:' + ','.join(map(str,low[:50]))) if low else None,
            'pdf_processing':{'window_size':max_pages,'windows':windows,
               'pages_visited':total,'pages_with_low_text':len(low),
               'original_sha256':src.sha256, 'semantic_proposals_only':True,
               'ocr_performed':False}}
