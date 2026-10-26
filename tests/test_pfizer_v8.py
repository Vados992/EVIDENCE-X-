"""Mocked deterministic tests; separate from real network capture."""
from __future__ import annotations
import io, json, zipfile
from pathlib import Path
import requests
from tools.pfizer_primary_capture_v8 import Spec, allowed_url, run_capture, SOURCES
from tools.verify_pfizer_v8 import verify_bundle

class Response:
    def __init__(self, raw, content_type='text/html'):
        self.status_code=200; self.raw=raw; self.headers={'Content-Type':content_type,'Date':'Mon, 26 Oct 2026 00:00:00 GMT'}
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def iter_content(self,chunk_size): yield self.raw

class Session:
    def get(self,url,**kwargs):
        assert kwargs['verify'] is True
        assert kwargs['allow_redirects'] is False
        return Response(b'<html><head><title>SEC</title></head><body>PFIZER INC 2014 audited annual report</body></html>'*3)

def test_guard():
    assert allowed_url(SOURCES[0].url)
    assert not allowed_url('https://evil.net/anything')
    assert not allowed_url('http://www.sec.gov/Archives/x')
    assert not allowed_url('https://www.sec.gov:444/Archives/x')

def test_capture_and_independently_verify(tmp_path):
    specs=(Spec('sec_pfizer_2014_10k','SEC',SOURCES[0].url,'html',('PFIZER INC','2014'),'test'),)
    # For isolated fixture test, override just the selection; independent tool knows canonical source id/URL.
    report=run_capture(tmp_path,Session(),specs)
    assert report['sources_captured']==1
    path=tmp_path/'pfizer-first-party-originals.zip'
    assert verify_bundle(path)['ok']
    # Replace file contents while retaining original receipt.
    altered=tmp_path/'tampered.zip'
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(altered,'w') as zout:
        for name in zin.namelist():
            raw=zin.read(name)
            if name.startswith('originals/'):
                raw+=b' tampered'
            zout.writestr(name,raw)
    assert not verify_bundle(altered)['ok']
