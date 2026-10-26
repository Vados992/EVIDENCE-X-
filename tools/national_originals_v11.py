"""Read-only capture of identified national COVID procurement audit originals.

Never treats aggregate spending as a payment to Pfizer. The authentic byte capture,
source-identity test and human review are three distinct states.
No credentials, bypass techniques, or private/payment data are accessed.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from pypdf import PdfReader

SOURCES = (
    dict(id='PT_TDC_13_2023', jurisdiction='PT', institution='Tribunal de Contas',
         kind='national_audit_pdf',
         url='https://www.tcontas.pt/pt-pt/ProdutosTC/Relatorios/RelatoriosAuditoria/Documents/2023/rel013-2023-2s.pdf',
         tokens=['vacinação', '352,0', 'Comirnaty'], max_mb=18),
    dict(id='DE_BUNDESTAG_20_5883', jurisdiction='DE', institution='Deutscher Bundestag',
         kind='national_aggregate_budget_pdf',
         url='https://dserver.bundestag.de/btd/20/058/2005883.pdf',
         tokens=['20/5883', 'Impfstoffen'], max_mb=18),
    dict(id='US_SEC_PFE_SUBSIDIARIES_2025', jurisdiction='US', institution='US SEC',
         kind='issuer_subsidiary_register',
         url='https://www.sec.gov/Archives/edgar/data/78003/000007800326000026/pfe-exh21x12312025x10k.htm',
         tokens=['EXHIBIT 21', 'Laborat'], max_mb=9),
    dict(id='PL_KAS_OFFICIAL_NOTICE_2026', jurisdiction='PL', institution='Polish Ministry of Finance / KAS',
         kind='investigation_announcement_not_guilt',
         url='https://www.gov.pl/web/kas/z-zawiadomienia-kas-prokuratura-wszczela-sledztwo',
         tokens=['Pfizer', '2026'], max_mb=9),
    dict(id='PL_HEALTH_COURT_NOTICE_2026', jurisdiction='PL', institution='Polish Ministry of Health',
         kind='first_instance_judgment_announcement_not_payment',
         url='https://www.gov.pl/web/zdrowie/komunikat-dotyczacy-nieprawomocnego-wyroku-w-sprawie-pfizer-export',
         tokens=['Pfizer Export', '2026'], max_mb=9),
    dict(id='EU_T36_23_JUDGMENT_PDF', jurisdiction='EU', institution='General Court / EUR-Lex',
         kind='judgment_full_text_not_corruption_verdict',
         url='https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX%3A62023TJ0036',
         tokens=['T-36/23', '2025'], max_mb=16),
    dict(id='EU_T36_23_JUDGMENT_HTML', jurisdiction='EU', institution='General Court / EUR-Lex',
         kind='judgment_full_text_alternative',
         url='https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A62023TJ0036',
         tokens=['T-36/23', '2025'], max_mb=16),
)
ALLOWED_HOSTS = {'www.tcontas.pt','dserver.bundestag.de','www.sec.gov','www.gov.pl',
                 'eur-lex.europa.eu', 'op.europa.eu', 'publications.europa.eu'}
MAX_TOTAL_UNCOMPRESSED = 72_000_000
USER_AGENT = 'EVIDENCE-X/0.11 research-integrity (low-volume public-original capture; contact via repository)' 

class ExtractHTML(HTMLParser):
    def __init__(self):
        super().__init__(); self.out=[]; self.omit=0
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style'): self.omit+=1
    def handle_endtag(self, tag):
        if tag in ('script','style') and self.omit: self.omit-=1
    def handle_data(self, data):
        if not self.omit: self.out.append(data)

def sha(raw:bytes): return hashlib.sha256(raw).hexdigest()

def validate_location(url:str):
    parsed=urlparse(url)
    if parsed.scheme!='https' or parsed.hostname not in ALLOWED_HOSTS or parsed.username or parsed.password:
        raise ValueError('Rejected non-official or non-HTTPS destination')
    return url

def identity_validation(blob:bytes, media:str, spec:dict):
    kind='pdf' if blob[:5]==b'%PDF-' else 'html' if (b'<html' in blob[:5000].lower() or b'<!doctype html' in blob[:5000].lower()) else 'unrecognized'
    if kind=='unrecognized': return {'status':'identity_check_failed','reason':'Not a complete PDF or HTML response'}
    if b'captcha' in blob[:20000].lower() or b'verify that you are human' in blob[:20000].lower():
        return {'status':'identity_check_failed','reason':'Anti-bot challenge, not original document'}
    if kind=='pdf':
        try:
            reader=PdfReader(io.BytesIO(blob),strict=False)
            total=len(reader.pages)
            if total<1 or total>1200: raise ValueError('PDF page count outside permitted range')
            # Read selected beginning and end pages, with a small PDF text budget.
            indexes=sorted(set(i for i in [0,1,2,min(4,total-1),64,65,66,67,75,total-1] if i<total))
            excerpt=' '.join((reader.pages[i].extract_text() or '')[:25000] for i in indexes)
        except Exception as exc:
            return {'status':'identity_check_failed','reason':f'Unreadable PDF: {type(exc).__name__}'}
    else:
        try:
            parser=ExtractHTML();parser.feed(blob.decode('utf-8','replace'));excerpt=' '.join(parser.out)
        except Exception as exc: return {'status':'identity_check_failed','reason':f'Bad HTML: {type(exc).__name__}'}
        total=None
    norm=' '.join(excerpt.casefold().split())
    missing=[token for token in spec['tokens'] if token.casefold() not in norm]
    status='captured_identity_tokens_match' if not missing else 'captured_requires_identity_review'
    return {'status':status,'format':kind,'pages':total, 'missing_identity_tokens':missing}

async def fetch_one(spec,transport=None):
    validate_location(spec['url'])
    max_bytes=spec['max_mb']*1024*1024
    async with httpx.AsyncClient(transport=transport,timeout=httpx.Timeout(35,read=60),follow_redirects=False,
                      headers={'User-Agent':USER_AGENT,'Accept':'application/pdf,text/html;q=0.9'},trust_env=transport is None) as client:
        url=spec['url']; hops=0
        try:
            while True:
                async with client.stream('GET',url) as resp:
                    if resp.is_redirect:
                        if hops>=2: raise ValueError('Redirect hop limit')
                        nxt=urljoin(str(resp.request.url),resp.headers.get('location',''))
                        validate_location(nxt)
                        url=nxt;hops+=1;continue
                    if resp.status_code!=200:
                        return {'id':spec['id'],'state':'blocked','http_status':resp.status_code,'original_url':spec['url'],'final_url':str(resp.request.url)},None
                    buf=bytearray()
                    async for chunk in resp.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf)>max_bytes: raise ValueError('Exceeded per-document byte limit')
                    raw=bytes(buf)
                    if len(raw)<250: raise ValueError('Document too short')
                    check=identity_validation(raw,resp.headers.get('content-type',''),spec)
                    receipt={'id':spec['id'],'jurisdiction':spec['jurisdiction'],'kind':spec['kind'],
                          'institution':spec['institution'],'original_url':spec['url'],
                          'final_url':str(resp.request.url),'http_status':200,
                          'received_at_utc':datetime.now(timezone.utc).isoformat(),
                          'sha256':sha(raw),'size_bytes':len(raw),'content_type':resp.headers.get('content-type',''),
                          'content_validation':check,'state':check['status']}
                    return receipt,raw
        except (httpx.HTTPError,ValueError,EOFError) as exc:
            return {'id':spec['id'],'state':'blocked','original_url':spec['url'],
                   'error':type(exc).__name__,'reason':str(exc)[:180]},None

async def run(output:Path, specs=SOURCES, transport=None):
    output.mkdir(parents=True,exist_ok=True)
    obs=[]; obtained={}
    for spec in specs:
        receipt,raw=await fetch_one(spec,transport=transport)
        obs.append(receipt)
        if raw and receipt['state']=='captured_identity_tokens_match':
            ext='.pdf' if raw.startswith(b'%PDF-') else '.html'
            obtained['originals/'+spec['id']+ext]=raw
    if sum(map(len,obtained.values()))>MAX_TOTAL_UNCOMPRESSED: raise ValueError('Archive cumulative size limit')
    manifest={'schema':'evidence-x-national-originals-v11','generated_utc':datetime.now(timezone.utc).isoformat(),
          'source_observations':obs,
          'files':{k:{'sha256':sha(v),'bytes':len(v)} for k,v in sorted(obtained.items())},
          'important_limitations':[
           'Digest proves byte consistency, not truth, legal authentication, or court admissibility.',
           'National vaccine expenditure aggregates include manufacturers other than Pfizer.',
           'Pfizer orders and Pfizer revenue do not establish national invoice settlement.',
           'Investigations or nonfinal court decisions are not proof of Pfizer criminal wrongdoing.',
           'No bank transfer or natural-person beneficiary inference is made here.'
          ]}
    (output/'capture-receipt.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    zip_path=output/'official-originals.zip'
    with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as z:
        for name,raw in sorted(obtained.items()): z.writestr(name,raw)
        z.writestr('capture-receipt.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode())
    checked=verify(zip_path)
    if not checked['ok']: raise RuntimeError('Post-capture integrity check FAILED')
    print(json.dumps({'status':'completed','verified_source_files':len(obtained),
                      'attempted':len(obs),'blocked':[r['id'] for r in obs if r['state']=='blocked'],
                      'not_identity_verified':[r['id'] for r in obs if r['state']=='captured_requires_identity_review'],
                      'zip_sha256':sha(zip_path.read_bytes()),'archive_verified':True},indent=2))
    return manifest

def verify(zip_path):
    try:
        with zipfile.ZipFile(zip_path) as z:
            names=z.namelist()
            if len(names)!=len(set(names)):raise ValueError('duplicate ZIP entries')
            m=json.loads(z.read('capture-receipt.json'))
            if m.get('schema')!='evidence-x-national-originals-v11':raise ValueError('bad schema')
            if set(names)!=set(m['files'])|{'capture-receipt.json'}:raise ValueError('unlisted files')
            if sum(i.file_size for i in z.infolist())>MAX_TOTAL_UNCOMPRESSED+1_000_000:raise ValueError('oversized')
            for k,v in m['files'].items():
                if not k.startswith('originals/') or '..' in k:raise ValueError('bad path')
                dat=z.read(k)
                if sha(dat)!=v['sha256'] or len(dat)!=v['bytes']:raise ValueError('hash mismatch:'+k)
        return {'ok':True,'documents':len(m['files'])}
    except (ValueError,KeyError,zipfile.BadZipFile,json.JSONDecodeError) as exc:
        return {'ok':False,'reason':str(exc)}

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='validation/national-originals')
    p.add_argument('--verify',default=None)
    args=p.parse_args()
    if args.verify:
        res=verify(Path(args.verify));print(json.dumps(res));sys.exit(0 if res['ok'] else 1)
    import asyncio
    asyncio.run(run(Path(args.output)))

if __name__=='__main__':main()
