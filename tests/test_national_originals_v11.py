import asyncio
import io
import json
import zipfile
from pathlib import Path
import pytest
import httpx
from tools.national_originals_v11 import validate_location, identity_validation, fetch_one, run, verify

def test_ssrf_url_guards():
    for u in ('http://www.gov.pl/abc','https://evil.example/path', 'https://www.gov.pl@evil.example/fake','file:///etc/passwd'):
        with pytest.raises(ValueError):validate_location(u)

def test_html_identity_and_interstitial():
    spec={'tokens':['Pfizer','2026']}
    data=b'<html><head><title>official</title></head><body>Pfizer 2026 official report.</body></html>'
    assert identity_validation(data,'text/html',spec)['status']=='captured_identity_tokens_match'
    assert identity_validation(b'<html>captcha Pfizer 2026</html>','text/html',spec)['status']=='identity_check_failed'
    assert identity_validation(b'%PDF-invalid','application/pdf',spec)['status']=='identity_check_failed'

@pytest.mark.asyncio
async def test_official_capture_and_archive(tmp_path):
    raw=b'<html><h1>Pfizer 2026</h1>Official ministry notice with citations</html>'+b' '*260
    specs=[{'id':'PL_SAMPLE','jurisdiction':'PL','institution':'Official fixture','kind':'notice',
          'url':'https://www.gov.pl/web/kas/example','tokens':['Pfizer','2026'],'max_mb':1}]
    transport=httpx.MockTransport(lambda req: httpx.Response(200,content=raw,headers={'Content-Type':'text/html'}))
    m=await run(tmp_path,specs,transport)
    assert m['source_observations'][0]['state']=='captured_identity_tokens_match'
    assert verify(tmp_path/'official-originals.zip')=={'ok':True,'documents':1}
    with zipfile.ZipFile(tmp_path/'official-originals.zip') as z:
        names=z.namelist();p=names[0]
        payload={name:z.read(name) for name in names}
    payload[p]=payload[p]+b'altered'
    altered=tmp_path/'altered.zip'
    with zipfile.ZipFile(altered,'w') as z:
        for name,value in payload.items():z.writestr(name,value)
    assert not verify(altered)['ok']

@pytest.mark.asyncio
async def test_blocked_cannot_be_saved(tmp_path):
    specs=[{'id':'COURT','jurisdiction':'EU','institution':'EU','kind':'judgment','url':'https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:62023TJ0036','tokens':['T-36/23'],'max_mb':1}]
    transport=httpx.MockTransport(lambda req:httpx.Response(202,content=b'<html>verify robot</html>'))
    m=await run(tmp_path,specs,transport)
    assert m['files']=={}
    assert m['source_observations'][0]['state']=='blocked'

@pytest.mark.asyncio
async def test_redirect_rejected_to_unknown_host(tmp_path):
    spec={'id':'TEST','url':'https://www.gov.pl/ok','max_mb':1}
    transport=httpx.MockTransport(lambda req:httpx.Response(302,headers={'location':'https://evil.example/bad'}))
    obs,raw=await fetch_one(spec,transport)
    assert obs['state']=='blocked' and raw is None
