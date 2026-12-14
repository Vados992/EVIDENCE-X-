"""Integration contract checks with a deterministic injectable per-window extractor."""
import hashlib
import io
import sys
import types
from types import SimpleNamespace
from reportlab.pdfgen import canvas
import pytest


def make_pdf(n=125):
    b=io.BytesIO();c=canvas.Canvas(b)
    for i in range(n):
        c.drawString(72,730,f'Invoice INV-A completed entry line for page {i+1} with clear textual contents.')
        c.showPage()
    c.save()
    return b.getvalue()


def test_125_page_adapter_bounded_windows(monkeypatch):
    from app.eie_pagination_v16 import extract_entire_source
    raw=make_pdf(125)
    doc=SimpleNamespace(media_type='application/pdf',payload=raw,sha256=hashlib.sha256(raw).hexdigest(),id='s1')
    db=SimpleNamespace(get=lambda model,ident:doc)
    v13=types.ModuleType('app.semantic_v13')
    v13.MAX_BYTES=6_000_000
    v13.extract_source=None
    monkeypatch.setitem(sys.modules,'app.semantic_v13',v13)
    calls=[]
    def fake(*args,source_id,subject_id,scope_key,start_page,max_pages):
        calls.append((start_page,max_pages))
        return {'count':1,'candidates':[{'id':f'x{start_page}','quote':'Invoice INV-A is paid'}],
                'pages_processed':[f'pdf:page:{i}' for i in range(start_page,min(start_page+max_pages,126))]}
    result=extract_entire_source(db,source_id='s1',subject_id='e1',scope_key='INV-A',max_pages=20,extract_page_window=fake)
    assert result['pdf_total_pages']==125
    assert result['whole_document_checked']
    assert result['count']==7
    assert len(calls)==7 and calls[-1]==(121,20)


def test_partial_batch_is_rejected_not_reported_complete(monkeypatch):
    from app.eie_pagination_v16 import extract_entire_source
    raw=make_pdf(4)
    doc=SimpleNamespace(media_type='application/pdf',payload=raw,sha256=hashlib.sha256(raw).hexdigest(),id='s1')
    db=SimpleNamespace(get=lambda model,ident:doc)
    v13=types.ModuleType('app.semantic_v13');v13.MAX_BYTES=6_000_000;v13.extract_source=None
    monkeypatch.setitem(sys.modules,'app.semantic_v13',v13)
    def fake(*args,source_id,subject_id,scope_key,start_page,max_pages):
        return {'count':0,'candidates':[],'pages_processed':[]}
    with pytest.raises(ValueError,match='MISSING_PAGES_IN_EXTRACTOR_RESULT'):
        extract_entire_source(db,source_id='s1',subject_id='e1',scope_key='INV-A',max_pages=2,extract_page_window=fake)
