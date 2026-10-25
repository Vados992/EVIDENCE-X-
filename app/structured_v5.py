"""Official EU machine-readable ingestion with conservative evidentiary classification.

CORDIS: versioned, published CSV ZIP snapshot (not live transactions).
Funding & Tenders: documented SEDIA public search POST, result shape checked.
CELLAR: CELEX-based XML notice plus independently verified PDF content where supplied.

Original bytes remain source evidence; no ownership, bribery or cash-flow links inferred.
"""
from __future__ import annotations

import csv
import io
from itertools import chain
import json
import re
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy.orm import Session

from .connectors import UpstreamError, USER_AGENT
from .evidence import capture, validate_url
from .official_v2 import CORDIS_BULK, FTS_SEARCH, _archive_members, check_keyword
from .reconcile_v3 import import_record
from defusedxml import ElementTree as SafeET

CELLAR_CELEX = 'https://publications.europa.eu/resource/celex/'
CORDIS_BYTES_LIMIT = 44_000_000
CELLAR_ALLOWED = {'publications.europa.eu', 'op.europa.eu'}


def _json_object(raw: bytes, *, expected: tuple[str, ...] = ()):  # no schema invention
    try:
        obj = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise UpstreamError('Expected JSON from official structured endpoint') from exc
    if not isinstance(obj, dict):
        raise UpstreamError('Expected object at JSON response root')
    if expected and not any(key in obj for key in expected):
        raise UpstreamError('Unrecognized schema: expected an official result container')
    return obj


async def _get_bytes(url: str, *, transport=None, params=None, method='GET', data=None,
                     accept='application/json', max_bytes=6_000_000, cellar_redirects=False):
    """Bound memory, require TLS and vetted hosts, refuse untrusted redirects or bot pages."""
    validate_url(url)
    if cellar_redirects and urlsplit(url).hostname not in CELLAR_ALLOWED:
        raise ValueError('CELLAR redirects allowed only for CELLAR resources')
    async with httpx.AsyncClient(timeout=35, follow_redirects=False, transport=transport,
                                 headers={'User-Agent': USER_AGENT, 'Accept': accept}) as client:
        current = url
        hops = 0
        while True:
            try:
                async with client.stream(method, current, params=params, data=data) as response:
                    if response.is_redirect:
                        if not cellar_redirects or hops >= 3:
                            raise UpstreamError('Official endpoint redirect not approved')
                        nxt = urljoin(str(response.request.url), response.headers.get('location', ''))
                        try:
                            validate_url(nxt)
                        except ValueError as exc:
                            raise UpstreamError('Unapproved redirect from CELLAR') from exc
                        if urlsplit(nxt).hostname not in CELLAR_ALLOWED:
                            raise UpstreamError('Redirect left trusted CELLAR domains')
                        current, hops = nxt, hops + 1
                        params, data, method = None, None, 'GET'
                        continue
                    response.raise_for_status()
                    if response.status_code != 200:
                        raise UpstreamError(f'Unexpected official HTTP {response.status_code}, not accepted as evidence')
                    buf = bytearray()
                    async for chunk in response.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise UpstreamError('Official document exceeds configured byte limit')
                    body = bytes(buf)
                    if not body:
                        raise UpstreamError('Empty response does not count as evidence')
                    media = response.headers.get('content-type', '').split(';')[0].lower().strip()
                    if b'verify that you are human' in body[:4000].lower() or b'captcha' in body[:2500].lower():
                        raise UpstreamError('Human-verification gate; document NOT retrieved')
                    return body, str(response.request.url), media
            except httpx.HTTPError as exc:
                raise UpstreamError(f'Official HTTP failure: {type(exc).__name__}') from exc


def cordis_csv_reader(member):
    """CORDIS currently publishes semicolon-delimited CSV; tolerate legacy commas.

    Uses the first line only for delimiter detection, never full unbounded reads.
    """
    wrapper = io.TextIOWrapper(member, encoding='utf-8-sig', errors='replace', newline='')
    header = wrapper.readline()
    if not header:
        raise UpstreamError('CORDIS CSV has no header')
    delim = ';' if header.count(';') > header.count(',') else ','
    return csv.DictReader(chain((header,), wrapper), delimiter=delim)


def _parse_cordis_csv(raw: bytes, grant: str, *, max_rows=80):
    """Extract only exact grant-ID matches, independent of organisation name similarity."""
    z, infos = _archive_members(raw)
    found = []
    with z:
        for item in infos:
            if not item.filename.lower().endswith('.csv') or item.file_size > 80_000_000:
                continue
            with z.open(item) as stream:
                table = cordis_csv_reader(stream)
                for rowno, row in enumerate(table, 2):
                    if not isinstance(row, dict):
                        continue
                    # A participant record is identified by projectID, projectId or project_id,
                    # not its own organisational 'id'. Project files commonly use 'id'.
                    project_ref = str(row.get('projectID') or row.get('projectId') or
                                   row.get('project_id') or row.get('id') or '').strip()
                    if project_ref != grant:
                        continue
                    participation = any(row.get(key) for key in ('projectID', 'projectId', 'project_id'))
                    if participation:
                        title = (row.get('name') or row.get('legalName') or row.get('organizationName') or '').strip()
                        pic = (row.get('pic') or row.get('PIC') or '').strip()
                        kind = 'organisation_participation'
                    else:
                        title = (row.get('title') or row.get('acronym') or '').strip()
                        pic = ''
                        kind = 'project'
                    if not title:
                        continue
                    country = (row.get('country') or row.get('countryCode') or '').strip().upper()
                    record = {'kind': kind, 'grant_id': grant, 'title': title[:500],
                              'pic': pic if re.fullmatch(r'\d{9}', pic) else None,
                              'country': country if re.fullmatch(r'[A-Z]{2}', country) else None,
                              'member': item.filename, 'line': rowno}
                    found.append(record)
                    if len(found) >= max_rows:
                        return found, True
    return found, False


async def cordis_grant(db: Session, grant_id: str, transport=None):
    """Fetch CORDIS monthly structured export and import only exact grant-ID records."""
    if not re.fullmatch(r'\d{1,14}', grant_id):
        raise ValueError('CORDIS grant identifier must be 1–14 digits')
    body, url, media = await _get_bytes(CORDIS_BULK, transport=transport,
                                        accept='application/zip', max_bytes=CORDIS_BYTES_LIMIT)
    if not body.startswith(b'PK\x03\x04'):
        raise UpstreamError('CORDIS endpoint did not return a ZIP archive')
    matches, truncated = _parse_cordis_csv(body, grant_id)
    src = capture(db, 'cordis_bulk_horizon_v5', 'horizon:monthly-export', url,
                  body, 'application/zip')
    imported = []
    for row in matches:
        ids = {'PIC': row['pic']} if row['pic'] else {}
        key = (grant_id if row['kind'] == 'project' else
               f"{grant_id}:{row['member']}:{row['line']}")
        out = import_record(db, row['kind'], key, src.id, ids,
                            legal_name=row['title'], country=row['country'], project_ref=grant_id)
        imported.append({'record_id': out['record_id'], 'kind': row['kind'], 'source_line': row['line']})
    return {'status': 'exact_grant_records_found' if matches else 'grant_not_found_in_this_snapshot',
            'source_id': src.id, 'source_sha256': src.sha256, 'snapshot_url': url,
            'matches': matches, 'records': imported, 'truncated': truncated,
            'warning': 'Published project/participation data is not proof of payment, ownership or misconduct.'}


def _ft_items(obj):
    """Return only items from recognized *top-level* public API containers."""
    for key in ('results', 'items', 'documents'):
        value = obj.get(key)
        if isinstance(value, list):
            return key, value
    hits = obj.get('hits')
    if isinstance(hits, dict) and isinstance(hits.get('hits'), list):
        return 'hits.hits', hits['hits']
    return None, []


async def funding_search_structured(db: Session, term: str, transport=None):
    """Official SEDIA search. Do not treat opportunities as awards or transfer records."""
    term = check_keyword(term, 2, 120)
    query = {'bool': {'must': [{'terms': {'type': ['0', '1', '2', '8']}}]}}
    body, url, media = await _get_bytes(FTS_SEARCH, method='POST', transport=transport,
                   params={'apiKey': 'SEDIA', 'text': term, 'language': 'en'},
                   data={'query': json.dumps(query, separators=(',', ':'))},
                   accept='application/json', max_bytes=16_000_000)
    obj = _json_object(body)
    container, items = _ft_items(obj)
    src = capture(db, 'funding_tenders_search_v5', f'text:{term}', url, body, 'application/json')
    result = []
    for item in items[:50]:
        if not isinstance(item, dict):
            continue
        doc = item.get('_source', item)
        if not isinstance(doc, dict):
            continue
        # Field names have not been universally stable between search corpora.
        # Return only present values and require positive project/award schema review.
        result.append({'identifier': next((str(doc[x])[:150] for x in
                       ('id', 'reference', 'identifier', 'projectId') if isinstance(doc.get(x), (str, int))), None),
                       'title': next((str(doc[x])[:500] for x in
                       ('title', 'name', 'topicTitle') if isinstance(doc.get(x), str)), None),
                       'source_fields': sorted(map(str, doc.keys()))[:30],
                       'classification': 'search_hit_unreviewed_not_award'})
    return {'status': 'mapped_search_container' if container else 'unmapped_schema',
            'container': container, 'result_count': len(result), 'sample': result,
            'source_id': src.id, 'source_sha256': src.sha256,
            'warning': 'Search hits are not verified grant awards, contracts or payments. No beneficiary graph edges created.'}


def _validate_cellar_notice(raw: bytes, celex: str) -> dict:
    if b'<!DOCTYPE' in raw[:5000].upper() or b'<!ENTITY' in raw[:5000].upper():
        raise UpstreamError('DTD/ENTITY forbidden in legal XML')
    try:
        root = SafeET.fromstring(raw)
    except SafeET.ParseError as exc:
        raise UpstreamError('CELLAR response is not valid XML (possibly blocked)') from exc
    sample = raw[:2_000_000].decode('utf-8', errors='replace')
    if celex not in sample:
        raise UpstreamError('CELLAR metadata does not identify requested CELEX')
    return {'root': root.tag, 'celex': celex}


async def cellar_judgment(db: Session, celex: str, language='en', transport=None):
    """Capture true XML CELLAR notice and independently authenticated PDF if served.

    A CELLAR XML notice is *metadata only*. Missing PDF remains a partial result.
    """
    if not re.fullmatch(r'6\d{4}[A-Z]{1,3}\d{4}', celex):
        raise ValueError('Invalid EU case CELEX')
    if language not in ('en', 'fr', 'de', 'es', 'pt'):
        raise ValueError('Unsupported language')
    uri = CELLAR_CELEX + celex
    xml_raw, xml_url, mime = await _get_bytes(uri, params={'language': language}, transport=transport,
                                  accept='application/xml;notice=tree', max_bytes=8_000_000,
                                  cellar_redirects=True)
    notice = _validate_cellar_notice(xml_raw, celex)
    meta = capture(db, 'cellar_case_notice', f'{celex}:{language}', xml_url,
                   xml_raw, 'application/xml', status='retrieved_metadata_unreviewed')
    status = 'metadata_only'
    document = None
    blocked_reason = None
    try:
        pdf, final_url, content_type = await _get_bytes(uri, params={'language': language},
                           transport=transport, accept='application/pdf', max_bytes=12_000_000,
                           cellar_redirects=True)
        if content_type != 'application/pdf' or not pdf.startswith(b'%PDF-'):
            raise UpstreamError('CELLAR did not supply a PDF document for this CELEX/language')
        # Stronger than a generic PDF signature: the document will still need human CELEX check.
        doc = capture(db, 'cellar_case_pdf', f'{celex}:{language}', final_url,
                      pdf, 'application/pdf', status='retrieved_document_unreviewed')
        status = 'metadata_and_pdf_unreviewed'
        document = {'source_id': doc.id, 'sha256': doc.sha256, 'byte_size': len(pdf), 'url': final_url}
    except (UpstreamError, ValueError) as exc:
        blocked_reason = str(exc)[:180]
    return {'status': status, 'celex': celex, 'metadata': notice,
            'metadata_source_id': meta.id, 'metadata_sha256': meta.sha256,
            'document': document, 'document_unavailable_reason': blocked_reason,
            'warning': 'CELLAR metadata is not a judgment text. PDF bytes are unreviewed; court holdings require human legal verification.'}

CELLAR_SPARQL = 'https://publications.europa.eu/webapi/rdf/sparql'


def _cellar_query(celex: str, language: str) -> str:
    langs = {'en': 'ENG', 'fr':'FRA','de':'DEU','es':'SPA','pt':'POR'}
    return f'''PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX purl: <http://purl.org/dc/elements/1.1/>
SELECT DISTINCT ?item ?format ?langCode WHERE {{
  ?work owl:sameAs <http://publications.europa.eu/resource/celex/{celex}> .
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language ?lang .
  ?lang purl:identifier ?langCode .
  ?manif cdm:manifestation_manifests_expression ?expr ;
         cdm:manifestation_type ?format .
  ?item cdm:item_belongs_to_manifestation ?manif .
  FILTER(str(?langCode) = "{langs[language]}")
}} LIMIT 30'''


def _cellar_candidates(result: dict):
    payload = result.get('results')
    if not isinstance(payload, dict) or not isinstance(payload.get('bindings'), list):
        raise UpstreamError('Unknown CELLAR SPARQL JSON schema')
    candidates = []
    for row in payload['bindings'][:30]:
        if not isinstance(row, dict):
            continue
        item = row.get('item', {})
        fmt = row.get('format', {})
        if not isinstance(item,dict) or not isinstance(fmt,dict):
            continue
        uri, mime = item.get('value'), fmt.get('value')
        if not isinstance(uri,str) or not isinstance(mime,str):
            continue
        url = uri.replace('http://publications.europa.eu/', 'https://publications.europa.eu/',1)
        if not url.startswith('https://publications.europa.eu/resource/cellar/'):
            continue
        if any(marker in mime.lower() for marker in ('pdf', 'application/pdf')):
            validate_url(url)
            candidates.append(url)
    return candidates[:5]


async def cellar_sparql_case(db: Session, celex: str, language='en', transport=None):
    """Official SPARQL work->expression->manifestation discovery with document retrieval.

    No arbitrary SELECT is accepted. The query is templated from validated CELEX/lang.
    """
    if not re.fullmatch(r'6\d{4}[A-Z]{1,3}\d{4}', celex):
        raise ValueError('Invalid EU case CELEX')
    if language not in ('en','fr','de','es','pt'):
        raise ValueError('Unsupported language')
    query = _cellar_query(celex, language)
    original, endpoint, _ = await _get_bytes(CELLAR_SPARQL, params={'query':query},
          accept='application/sparql-results+json', transport=transport, max_bytes=3_000_000)
    obj = _json_object(original,expected=('results',))
    candidates = _cellar_candidates(obj)
    src = capture(db, 'cellar_sparql_notice', f'{celex}:{language}',endpoint,
                  original,'application/sparql-results+json',status='retrieved_metadata_unreviewed')
    document = None
    errors = []
    for uri in candidates:
        try:
            pdf,url,media = await _get_bytes(uri,accept='application/pdf',transport=transport,
                                max_bytes=12_000_000,cellar_redirects=True)
            if media != 'application/pdf' or not pdf.startswith(b'%PDF-'):
                raise UpstreamError('Candidate did not return a real PDF')
            doc = capture(db,'cellar_sparql_pdf',f'{celex}:{language}',url,pdf,
                          'application/pdf',status='retrieved_document_unreviewed')
            document = {'source_id':doc.id,'sha256':doc.sha256,'byte_size':len(pdf),'url':url}
            break
        except (ValueError,UpstreamError) as exc:
            errors.append(type(exc).__name__)
    return {'status':'metadata_and_pdf_unreviewed' if document else 'sparql_metadata_only',
            'celex':celex,'source_id':src.id,'source_sha256':src.sha256,
            'pdf_candidates':len(candidates),'document':document,
            'failed_candidates':len(errors),
            'warning':'SPARQL notice provides metadata, not judicial findings; downloaded PDF requires human authenticity and legal review.'}
