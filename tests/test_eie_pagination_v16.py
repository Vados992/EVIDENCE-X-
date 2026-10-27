"""Safe page coverage checks, injected extraction behavior, real PDF smoke separately."""
from __future__ import annotations
import hashlib
import io
from types import SimpleNamespace
import pytest
from pypdf import PdfReader, PdfWriter
from app.eie_pagination_v16 import original_pdf_observations


def _pdf(pages=125, words='INV-X was paid on 20 January 2025'):
    # Uncompressed extractable text created by reportlab: no OCR and no access to network.
    from reportlab.pdfgen import canvas
    b=io.BytesIO();c=canvas.Canvas(b)
    for idx in range(pages):
        c.drawString(72,750,f'Page {idx+1}: '+words)
        c.showPage()
    c.save()
    return b.getvalue()


def test_full_125_page_coverage_and_per_page_hash():
    raw=_pdf();digest=hashlib.sha256(raw).hexdigest()
    out=original_pdf_observations(raw,expected_sha256=digest)
    assert out['total_pages']==out['pages_visited']==125
    assert len({p['page'] for p in out['page_observations']})==125
    assert not out['low_text_page_numbers']
    assert out['text_fidelity_verified'] is False
    assert out['ocr_performed'] is False


def test_tamper_rejected_even_if_pdf_readable():
    raw=_pdf(3)
    with pytest.raises(ValueError,match='SOURCE_INTEGRITY_FAILURE'):
        original_pdf_observations(raw,expected_sha256='0'*64)


def test_page_limit_is_explicit_not_partial_pass():
    raw=_pdf(5)
    with pytest.raises(ValueError,match='PDF_PAGE_COUNT_EXCEEDS_BUDGET'):
        original_pdf_observations(raw,expected_sha256=hashlib.sha256(raw).hexdigest(),max_pdf_pages=4)


def test_zero_text_pages_flagged_as_incomplete():
    from reportlab.pdfgen import canvas
    b=io.BytesIO();c=canvas.Canvas(b)
    c.drawString(40,40,'a');c.showPage();c.drawString(40,40,'This page contains a complete textual entry for human review.');c.showPage();c.save()
    raw=b.getvalue()
    out=original_pdf_observations(raw,expected_sha256=hashlib.sha256(raw).hexdigest())
    assert out['low_text_page_numbers']==[1]


def test_encrypted_pdf_not_silently_skipped():
    raw=_pdf(2)
    rr=PdfReader(io.BytesIO(raw));w=PdfWriter();w.append_pages_from_reader(rr);w.encrypt('known-passphrase')
    b=io.BytesIO();w.write(b);cipher=b.getvalue()
    with pytest.raises((ValueError,Exception)):
        original_pdf_observations(cipher,expected_sha256=hashlib.sha256(cipher).hexdigest())
