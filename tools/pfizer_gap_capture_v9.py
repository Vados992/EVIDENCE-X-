"""EVIDENCE-X v0.9: compliant first-party capture for unresolved Pfizer evidence gaps.

Strict statuses: original_captured_unreviewed / blocked / wrong_document.
Hash+HTTPS verify provenance of downloaded bytes, not financial payment, legal authenticity or guilt.
Read-only, targeted and bounded; no spoofing, CAPTCHA bypass, proxy rotation, or password auth.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
import hashlib
import html
import io
import json
from pathlib import Path
import re
from urllib.parse import urlparse, urljoin
import zipfile
import requests
from pypdf import PdfReader

ALLOW = {
    'www.sec.gov','data.sec.gov','www.justice.gov','commission.europa.eu',
    'op.europa.eu','eur-lex.europa.eu','infocuria.curia.europa.eu',
    'curia.europa.eu','www.eca.europa.eu', 'oig.hhs.gov', 'www.oig.hhs.gov','s206.q4cdn.com',
}
UA='EVIDENCE-X/0.9 (public-source research; contact via GitHub Vados992/EVIDENCE-X- Issues)'
BOTS=('verify you are human','captcha','just a moment','checking your browser','verify that you are not a robot',
      'enable javascript and then reload the page','access denied','please enable javascript and cookies')

@dataclass(frozen=True)
class Target:
    id: str
    url: str
    kind: str
    markers: tuple[str,...]
    role: str  # financial statements / alleged civil settlement / judgment / contract / audit / policy
    limit: int=20_000_000
    expected_filing_year: int|None=None

TARGETS=(
    Target('sec_2016_10k','https://www.sec.gov/Archives/edgar/data/78003/000007800317000014/pfe-12312016x10kshell.htm','html',('PFIZER INC','FORM 10-K','2016'),'issuer_report',12_000_000,2016),
    Target('sec_2025_10k','https://www.sec.gov/Archives/edgar/data/78003/000007800326000026/pfe-20251231.htm','html',('PFIZER INC','FORM 10-K','2025'),'issuer_report',12_000_000,2025),
    Target('pfizer_issuer_2025_full_10k_pdf','https://s206.q4cdn.com/795948973/files/doc_financials/2025/q4/2025-Form-10-K.pdf','pdf',('PFIZER INC','FORM 10-K','2025'),'issuer_hosted_full_sec_filing_not_sec_host',24_000_000),
    Target('pfizer_issuer_2016_financial_pdf','https://s206.q4cdn.com/795948973/files/doc_downloads/event-announcement/2017/04/27/2016-financial-report.pdf','pdf',('PFIZER','2016 Financial Report'),'issuer_hosted_exhibit_13_not_complete_10k',15_000_000),
    Target('hhs_2016_wyeth','https://oig.hhs.gov/fraud/enforcement/wyeth-and-pfizer-agree-to-pay-7846-million-to-resolve-lawsuit-alleging-that-wyeth-underpaid-drug-rebates-to-medicaid/','html',('Wyeth','Pfizer','784.6'),'hhs_official_secondary_record'),
    Target('hhs_2018_pfizer','https://oig.hhs.gov/fraud/enforcement/drug-maker-pfizer-agrees-to-pay-2385-million-to-resolve-false-claims-act-liability-for-paying-kickbacks/','html',('Pfizer','23.85'),'hhs_official_secondary_record'),
    Target('doj_2016_wyeth','https://www.justice.gov/archives/opa/pr/wyeth-and-pfizer-agree-pay-7846-million-resolve-lawsuit-alleging-wyeth-underpaid-drug-rebates','html',('Wyeth','Pfizer','784.6','2016'),'civil_settlement_release'),
    Target('doj_2016_usao_ma','https://www.justice.gov/usao-ma/pr/wyeth-and-pfizer-agree-pay-7846-million-resolve-lawsuit-alleging-wyeth-underpaid-drug','html',('Wyeth','Pfizer','784.6','2016'),'civil_settlement_release'),
    Target('doj_2018_copay','https://www.justice.gov/archives/opa/pr/drug-maker-pfizer-agrees-pay-2385-million-resolve-false-claims-act-liability-paying-kickbacks','html',('Pfizer','23.85','2018'),'civil_settlement_release'),
    Target('court_t36_full_curia','https://infocuria.curia.europa.eu/tabs/redirect/juris/document/document.jsf?docid=299492&doclang=en','html',('Matina Stevi','Pfizer','Judgment'),'full_court_judgment',12_000_000),
    Target('court_t36_full_eurlex','https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62023TJ0036','html',('Matina Stevi','Pfizer','Judgment'),'full_court_judgment',12_000_000),
    Target('eu_pfizer_2021_purchase','https://commission.europa.eu/strategy-and-policy/coronavirus-response/public-health/eu-vaccines-strategy_en','html',('BioNTech-Pfizer','Purchase Agreement'),'commission_contract_index',3_000_000),
    Target('eu_pfizer_2020_apa','https://commission.europa.eu/system/files/2021-03/redacted_advance_purchase_agreement_biontech-pfizer_0.pdf','pdf',('SANTE/2020/C3/043','Pfizer'),'redacted_framework_contract',9_000_000),
    Target('eu_eca_vaccine_audit','https://op.europa.eu/webpub/eca/special-reports/covid19-vaccines-19-2022/en/index.html','html',('EU COVID-19 vaccine procurement','Pfizer'),'audit_aggregate_eu_vaccine',3_000_000),
    Target('ec_contract_payment_rules','https://commission.europa.eu/strategy-and-policy/coronavirus-response/safe-covid-19-vaccines-europeans/questions-and-answers-covid-19-vaccination-eu_en','html',('Member States','purchase price'),'rules_not_payment_records',4_000_000),
)

class _VisibleText(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True);self.parts=[];self.omit=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'):self.omit+=1
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'):self.omit=max(0,self.omit-1)
    def handle_data(self,data):
        if not self.omit:self.parts.append(data)

def visible(raw):
    p=_VisibleText();p.feed(raw.decode('utf-8','replace'))
    s=' '.join(p.parts)
    return re.sub(r'\s+',' ',html.unescape(s)).lower()

def vetted_url(url):
    p=urlparse(url)
    return p.scheme=='https' and p.hostname in ALLOW and p.port in (None,443) and not p.username and not p.password

def fetch(target:Target,session:requests.Session):
    url=target.url
    redirects=0
    while redirects<=3:
        if not vetted_url(url): raise ValueError('unapproved_host_or_redirect')
        with session.get(url,timeout=(12,45),stream=True,allow_redirects=False,
                         headers={'User-Agent':UA,'Accept':'application/pdf' if target.kind=='pdf' else 'text/html'}) as response:
            if response.status_code in (301,302,303,307,308):
                redirects+=1
                if redirects>3:raise ValueError('too_many_redirects')
                url=urljoin(url,response.headers.get('Location',''))
                continue
            if response.status_code!=200:raise ValueError('http_'+str(response.status_code))
            buf=bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                buf.extend(chunk)
                if len(buf)>target.limit:raise ValueError('size_limit_exceeded')
            raw=bytes(buf)
            if len(raw)<600:raise ValueError('too_short_to_be_complete')
            media=response.headers.get('Content-Type','').split(';')[0].lower().strip()
            if target.kind=='html':
                if media not in ('text/html','application/xhtml+xml'):raise ValueError('content_type_not_html')
                if b'<html' not in raw[:15000].lower() and b'<!doctype html' not in raw[:15000].lower():raise ValueError('not_html_document')
                t=visible(raw)
                if any(s in t[:13000] for s in BOTS):raise ValueError('upstream_security_challenge')
                missed=[m for m in target.markers if m.lower() not in t]
                if missed:raise ValueError('document_identity_mismatch:'+','.join(missed)[:85])
                if target.role=='full_court_judgment':
                    if len(t)<12_000 or 'court' not in t or 'the commission' not in t:
                        raise ValueError('not_full_judgment_text')
                if target.role=='issuer_report' and 'financial statements' not in t:
                    raise ValueError('not_full_form_10k')
            elif target.kind=='pdf':
                if not raw.startswith(b'%PDF-') or media not in ('application/pdf','application/octet-stream'):
                    raise ValueError('not_pdf')
                # OCR-free first-party PDF identity: do not promote generic PDF bytes to authentic filing.
                try:
                    pdf=PdfReader(io.BytesIO(raw),strict=False)
                    if len(pdf.pages)<1:raise ValueError('pdf_has_no_pages')
                    preview=' '.join((pdf.pages[i].extract_text() or '') for i in range(min(3,len(pdf.pages)))).lower()
                    if any(token.lower() not in preview for token in target.markers):
                        raise ValueError('pdf_document_identity_mismatch')
                    if 'full_10k' in target.id and len(pdf.pages)<40:
                        raise ValueError('pdf_filing_incomplete')
                except ValueError:raise
                except Exception as exc:raise ValueError('pdf_parse_failure:'+type(exc).__name__) from exc
            else:raise ValueError('unsupported_type')
            return raw,dict(effective_url=url,content_type=media,redirects=redirects,
                http_date=response.headers.get('Date'),etag=response.headers.get('ETag'),
                last_modified=response.headers.get('Last-Modified'),tls_certificate_verification=True)
    raise ValueError('too_many_redirects')

def validate_receipt_bundle(p):
    errors=[]
    with zipfile.ZipFile(p) as z:
        paths=z.namelist()
        if len(paths)!=len(set(paths)) or 'capture-receipt.json' not in paths:return {'ok':False,'errors':['invalid_zip_inventory']}
        receipt=json.loads(z.read('capture-receipt.json'))
        if receipt.get('schema')!='evidence-x-pfizer-closure/v0.9':errors.append('bad_schema')
        target_index={x.id:x for x in TARGETS};expected={'capture-receipt.json'};count=0
        for item in receipt['sources']:
            target=target_index.get(item.get('id'))
            if not target or item.get('source_url')!=target.url:errors.append('unknown_target');continue
            if item.get('status')!='original_captured_unreviewed':continue
            name=item['archive_path'];expected.add(name)
            if name not in paths:errors.append('missing_original:'+name);continue
            raw=z.read(name)
            if hashlib.sha256(raw).hexdigest()!=item['sha256'] or len(raw)!=item['bytes']:
                errors.append('hash_mismatch:'+name);continue
            if not vetted_url(item.get('effective_url','')):errors.append('untrusted_url:'+name);continue
            if target.kind=='pdf':
                if not raw.startswith(b'%PDF-'):errors.append('invalid_pdf:'+name);continue
                try:
                    pdf=PdfReader(io.BytesIO(raw),strict=False)
                    t=' '.join((pdf.pages[i].extract_text() or '') for i in range(min(3,len(pdf.pages)))).lower()
                    if any(token.lower() not in t for token in target.markers):
                        errors.append('wrong_pdf_identity:'+name);continue
                except Exception:
                    errors.append('unreadable_pdf:'+name);continue
            if target.kind=='html':
                t=visible(raw)
                if any(m.lower() not in t for m in target.markers):errors.append('identity_failed:'+name);continue
                if target.role=='full_court_judgment' and len(t)<12_000:errors.append('incomplete_judgment:'+name);continue
            count+=1
        if set(paths)!=expected:errors.append('unexpected_archive_members')
        if receipt['captured_count']!=count:errors.append('count_mismatch')
    return dict(ok=not errors, verified_files=count,errors=errors,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                scope='byte_integrity_and_issuer_location_not_proof_of_payment_or_criminal_liability')

def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='validation/pfizer-gap-v09')
    args=parser.parse_args(argv);folder=Path(args.output);folder.mkdir(parents=True,exist_ok=True)
    found={};status=[]
    with requests.Session() as session:
        for target in TARGETS:
            try:
                raw,info=fetch(target,session)
                name='originals/'+target.id+('.pdf' if target.kind=='pdf' else '.html')
                found[name]=raw
                item=dict(id=target.id,role=target.role,source_url=target.url,
                          status='original_captured_unreviewed',archive_path=name,
                          sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),**info)
            except (requests.RequestException,ValueError) as exc:
                item=dict(id=target.id,role=target.role,source_url=target.url,status='not_captured',
                          error=str(exc)[:155],missing_original=True)
            status.append(item);print(target.id,item['status'],item.get('error',''),flush=True)
    receipt=dict(schema='evidence-x-pfizer-closure/v0.9',created_utc=datetime.now(timezone.utc).isoformat(),
             expected=len(TARGETS),captured_count=len(found),sources=status,
             financial_evidence_policy={
               'contract':'NOT cash payment','aggregate_eu_prepayments':'NOT Pfizer-specific remittance',
               'dose_delivery':'NOT payment confirmation','member_state_invoice':'NOT bank-transfer receipt',
               'cash_payment_status':'NO_DOCUMENTED_PAYMENT_CONTINUITY',
               'notes':'Member States generally placed and paid national orders; seek lawful national vouchers.'},
             caveat='Issuer/host and source byte integrity only; no verified private payment trail or guilt finding.')
    bytes_receipt=json.dumps(receipt,ensure_ascii=False,indent=2).encode()
    zipout=folder/'pfizer-gap-primary-originals-v09.zip'
    with zipfile.ZipFile(zipout,'w',zipfile.ZIP_DEFLATED) as z:
        for name,raw in sorted(found.items()):z.writestr(name,raw)
        z.writestr('capture-receipt.json',bytes_receipt)
    (folder/'capture-receipt.json').write_bytes(bytes_receipt)
    result=validate_receipt_bundle(zipout)
    (folder/'independent-verification.json').write_text(json.dumps(result,indent=2))
    print('INTEGRITY='+json.dumps(result),flush=True)
    if not result['ok']:raise SystemExit(1)
if __name__=='__main__':main()
