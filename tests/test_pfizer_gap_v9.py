import json
import hashlib
from pathlib import Path
from unittest.mock import Mock
from tools.pfizer_gap_capture_v9 import Target,fetch,visible,vetted_url,validate_receipt_bundle,TARGETS
import zipfile

class Resp:
    status_code=200
    headers={'Content-Type':'text/html','Date':'Wed, 21 Oct 2026 00:00:00 GMT'}
    def __enter__(self):return self
    def __exit__(self,*a):return None
    def iter_content(self,chunk_size):yield self.data
class Session:
    def __init__(self,data):self.data=data
    def get(self,url,**kwargs):
        r=Resp();r.data=self.data;return r

def test_html_visible_entities_and_report_identity():
    raw=b'<html><body>U.S. Department of Justice: Wyeth and Pfizer agree to pay $784.6 million in 2016 ' +b'.'*1400+b'</body></html>'
    target=Target('t','https://www.justice.gov/opa/pr/test','html',('Wyeth','Pfizer','784.6','2016'),'civil_settlement_release')
    data,details=fetch(target,Session(raw))
    assert data==raw and details['tls_certificate_verification']

def test_no_autoverified_web_challenge():
    t=Target('t','https://www.justice.gov/opa/pr/test','html',('Pfizer',),'civil_settlement_release')
    raw=b'<html>Verify you are human Pfizer ' + b'X'*1000+b'</html>'
    try:fetch(t,Session(raw));assert False,'Should block fake document'
    except ValueError as exc: assert 'challenge' in str(exc)

def test_hosts_not_arbitrary():
    assert vetted_url('https://www.sec.gov/Archives/edgar/data/78003')
    assert not vetted_url('https://www.sec.gov.evil.example/file')
    assert not vetted_url('http://www.justice.gov/file')

def test_receipt_integrity_and_tamper(tmp_path):
    target=next(x for x in TARGETS if x.id=='doj_2016_wyeth')
    raw=b'<html><body>Wyeth Pfizer 784.6 2016 '+b'x'*1400+b'</body></html>'
    name='originals/'+target.id+'.html'
    receipt={'schema':'evidence-x-pfizer-closure/v0.9','captured_count':1,'sources':[dict(id=target.id,
        role=target.role,source_url=target.url,status='original_captured_unreviewed',archive_path=name,
        sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),effective_url=target.url)]}
    file=tmp_path/'originals.zip'
    with zipfile.ZipFile(file,'w') as z:
        z.writestr(name,raw);z.writestr('capture-receipt.json',json.dumps(receipt))
    assert validate_receipt_bundle(file)['ok']
    with zipfile.ZipFile(file,'w') as z:
        z.writestr(name,raw+b'alteration');z.writestr('capture-receipt.json',json.dumps(receipt))
    assert not validate_receipt_bundle(file)['ok']

def test_do_not_equate_aggregate_with_pfizer_payment():
    assert 'aggregate_eu_prepayments' not in [t.id for t in TARGETS]
