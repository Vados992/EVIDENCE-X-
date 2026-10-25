"""v0.2 bounded official data ingestion. No web scraping or unreviewed person-link creation.

Official documentation and limits: Funding & Tenders SEDIA Search API, CORDIS monthly
bulk exports, French DINUM Recherche Entreprises, EUR-Lex stable CELEX links,
Commission machine-readable declarations. Integration tests use MockTransport; live
connectivity requires an internet-connected deployment.
"""
import csv
import io
from itertools import chain
import json
import os
import re
import zipfile

from .xlsx_reader import search_xlsx
from decimal import Decimal
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .connectors import USER_AGENT, UpstreamError
from .db import Entity, RegistryIdentifier
from .evidence import append_audit, capture, encode, validate_url

FTS_SEARCH = 'https://api.tech.ec.europa.eu/search-api/prod/rest/search'
FTS_PIC = 'https://api.tech.ec.europa.eu/search-api/prod/rest/document'
FR_SEARCH = 'https://recherche-entreprises.api.gouv.fr/search'
CORDIS_BULK = 'https://cordis.europa.eu/data/cordis-HORIZONprojects-csv.zip'
COMMISSION_INTERESTS = ('https://commission.europa.eu/document/download/'
                        '39f8cf53-aece-42e8-9bec-3d84fed84ae9_en?filename=OneDrive_1_05-10-2026.zip')
MAX_JSON = 6_000_000
MAX_ARCHIVE = 44_000_000


def check_keyword(term, min_len=2, max_len=150):
    if not isinstance(term, str) or not min_len <= len(term.strip()) <= max_len or any(ord(x) < 32 for x in term):
        raise ValueError('Invalid search term')
    return term.strip()


async def fetch_official(url, *, method='GET', params=None, data=None, headers=None,
                         auth=None, limit=MAX_JSON, transport=None):
    validate_url(url)
    async with httpx.AsyncClient(timeout=httpx.Timeout(60), follow_redirects=False,
                                 headers={'User-Agent': USER_AGENT, **(headers or {})},
                                 auth=auth, transport=transport) as client:
        try:
            async with client.stream(method, url, params=params, data=data) as r:
                r.raise_for_status()
                if r.is_redirect:
                    raise UpstreamError('Redirects are disallowed (source must be an approved canonical URL)')
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > limit:
                        raise UpstreamError(f'Source exceeds limit {limit} bytes')
                return bytes(buf), str(r.request.url), r.headers.get('content-type', '').split(';')[0].lower()
        except httpx.HTTPError as e:
            raise UpstreamError(f'Official endpoint request failed: {type(e).__name__}: {str(e)[:140]}') from e


def parse_object(raw: bytes):
    try:
        result = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise UpstreamError('Expected official JSON response') from e
    if not isinstance(result, dict):
        raise UpstreamError('Official JSON root is not an object')
    return result


async def funding_tenders_search(db: Session, text: str, transport=None):
    """F&T official SEDIA POST: documented query encoded as form data, not JSON body."""
    term = check_keyword(text)
    query = {'bool': {'must': [{'terms': {'type': ['0', '1', '2', '8']}}]}}
    raw, url, typ = await fetch_official(FTS_SEARCH, method='POST',
                      params={'apiKey': 'SEDIA', 'text': term, 'language': 'en'},
                      data={'query': encode(query)}, transport=transport)
    content = parse_object(raw)
    source = capture(db, 'funding_tenders', f'search:{term}', url, raw, 'application/json')
    return {'source_id': source.id, 'sha256': source.sha256,
            'response_keys': sorted(content.keys()), 'preview': str(content)[:1200],
            'note': 'Search results are opportunities, organisations or projects, NOT proof of award or payment.'}


async def funding_tenders_pic(db: Session, pic: str, transport=None):
    if not re.fullmatch(r'\d{9}', pic):
        raise ValueError('PIC must contain exactly nine digits')
    raw, url, _ = await fetch_official(f'{FTS_PIC}/{pic}',
                params={'apiKey': 'SEDIA_PERSON'}, transport=transport)
    obj = parse_object(raw)
    src = capture(db, 'funding_tenders', f'pic:{pic}', url, raw, 'application/json')
    return {'source_id': src.id, 'sha256': src.sha256, 'pic': pic,
            'response_keys': sorted(obj.keys()), 'status': 'record_received_not_entity_matched'}


def _ensure_identifier(db: Session, entity: Entity, namespace: str, value: str, country: str, source_id: str):
    old = db.scalars(select(RegistryIdentifier).where(RegistryIdentifier.namespace == namespace,
                      RegistryIdentifier.value == value, RegistryIdentifier.country == country)).first()
    if old:
        if old.entity_id != entity.id:
            raise ValueError('Identifier assigned to another entity; investigate conflicting identity')
        return old
    record = RegistryIdentifier(entity_id=entity.id, namespace=namespace, value=value,
                                country=country, source_id=source_id)
    db.add(record)
    db.flush()
    append_audit(db, 'register_identifier', {'namespace': namespace, 'value': value,
                                              'entity': entity.id, 'source_id': source_id})
    return record


async def france_company(db: Session, siren: str, transport=None):
    if not re.fullmatch(r'\d{9}', siren):
        raise ValueError('SIREN must be exactly nine digits')
    raw, url, _ = await fetch_official(FR_SEARCH,
                                      params={'q': siren, 'page': '1', 'per_page': '5'}, transport=transport)
    data = parse_object(raw)
    matches = [x for x in data.get('results', []) if isinstance(x, dict) and x.get('siren') == siren]
    if len(matches) != 1:
        raise UpstreamError('No single exact SIREN match in official response; no automatic entity created')
    legal = matches[0].get('nom_raison_sociale') or matches[0].get('nom_complet')
    if not isinstance(legal, str) or not legal.strip():
        raise UpstreamError('Official record lacks a legal name')
    src = capture(db, 'fr_sirene', siren, url, raw, 'application/json')
    old = db.scalars(select(RegistryIdentifier).where(RegistryIdentifier.namespace == 'SIREN',
                        RegistryIdentifier.value == siren, RegistryIdentifier.country == 'FR')).first()
    if old:
        e = db.get(Entity, old.entity_id)
    else:
        e = Entity(name=legal.strip()[:500], kind='organisation', country='FR')
        db.add(e)
        db.flush()
    _ensure_identifier(db, e, 'SIREN', siren, 'FR', src.id)
    return {'entity_id': e.id, 'name': e.name, 'siren': siren, 'source_id': src.id,
            'note': 'Public register identity verified by SIREN; ownership NOT inferred.'}


async def france_search(name: str, transport=None):
    term = check_keyword(name)
    raw, _, _ = await fetch_official(FR_SEARCH, params={'q': term, 'page': 1, 'per_page': 10},
                                     transport=transport)
    result = parse_object(raw)
    return {'candidates': [{'siren': row.get('siren'), 'legal_name': row.get('nom_raison_sociale'),
                            'country': 'FR'} for row in result.get('results', [])[:10]],
            'note': 'Discovery only; similarity of names must not automatically merge entities.'}


async def uk_company(db: Session, company_number: str, transport=None, api_key=None):
    """UK Companies House public company profile; key is required by the provider."""
    if not re.fullmatch(r'[A-Za-z0-9]{2,8}', company_number):
        raise ValueError('Invalid company number')
    key = api_key or os.getenv('COMPANIES_HOUSE_API_KEY')
    if not key:
        raise ValueError('Set COMPANIES_HOUSE_API_KEY for access')
    code = company_number.upper()
    url = f'https://api.company-information.service.gov.uk/company/{code}'
    raw, effective, _ = await fetch_official(url, auth=(key, ''), transport=transport)
    item = parse_object(raw)
    if str(item.get('company_number', '')).upper() != code or not item.get('company_name'):
        raise UpstreamError('Company number mismatch or missing legal name')
    src = capture(db, 'uk_companies_house', code, effective, raw, 'application/json')
    old = db.scalars(select(RegistryIdentifier).where(RegistryIdentifier.namespace == 'COMPANIES_HOUSE',
                         RegistryIdentifier.value == code, RegistryIdentifier.country == 'GB')).first()
    if old:
        ent = db.get(Entity, old.entity_id)
    else:
        ent = Entity(name=str(item['company_name'])[:500], kind='organisation', country='GB')
        db.add(ent)
        db.flush()
    _ensure_identifier(db, ent, 'COMPANIES_HOUSE', code, 'GB', src.id)
    return {'entity_id': ent.id, 'name': ent.name, 'company_number': code, 'source_id': src.id}


async def eurlex_case(db: Session, celex: str, language='EN', transport=None):
    if not re.fullmatch(r'6\d{4}[A-Z]{1,3}\d{4}', celex):
        raise ValueError('Expected EU court CELEX, e.g. 62023TJ0036')
    if language not in ('EN', 'FR', 'DE', 'ES', 'PT'):
        raise ValueError('Unsupported language')
    url = f'https://eur-lex.europa.eu/legal-content/{language}/TXT/'
    raw, effective, media = await fetch_official(url, params={'uri': f'CELEX:{celex}'},
                                                 limit=8_000_000, transport=transport)
    if b'CELEX' not in raw and celex.encode() not in raw:
        raise UpstreamError('Court response does not contain requested CELEX; manual examination needed')
    src = capture(db, 'eurlex_case', celex, effective, raw,
                  media if media in ('text/html', 'application/xhtml+xml') else 'text/html')
    return {'source_id': src.id, 'sha256': src.sha256, 'celex': celex,
            'state': 'primary_document_captured_not_legal_conclusion'}


def _archive_members(raw: bytes):
    try:
        f = zipfile.ZipFile(io.BytesIO(raw))
        infos = f.infolist()
        if len(infos) > 350 or sum(i.file_size for i in infos) > 180_000_000:
            raise ValueError('Archive expanded size/file count exceeds limits')
        if any(i.file_size > 85_000_000 or i.flag_bits & 1 for i in infos):
            raise ValueError('Large/encrypted archive entry unsupported')
        if any(i.filename.startswith('/') or '..' in i.filename.split('/') for i in infos):
            raise ValueError('Untrusted archive member path')
        return f, infos
    except (zipfile.BadZipFile, OSError) as e:
        raise UpstreamError('Official source did not return a valid ZIP') from e


def _filtered_archive(raw: bytes, term: str, max_items=30):
    """Index limited matching lines without executing or extracting arbitrary files."""
    needle = term.casefold()
    zip_obj, infos = _archive_members(raw)
    matched = []
    with zip_obj:
        for info in infos:
            if not info.filename.lower().endswith(('.csv', '.json', '.xml', '.txt', '.xlsx')):
                continue
            if info.file_size > 85_000_000 or len(matched) >= max_items:
                continue
            with zip_obj.open(info) as member:
                if info.filename.lower().endswith('.csv'):
                    wrapper = io.TextIOWrapper(member, encoding='utf-8-sig', errors='replace', newline='')
                    header = wrapper.readline()
                    if not header:
                        continue
                    delim = ';' if header.count(';') > header.count(',') else ','
                    reader = csv.DictReader(chain((header,), wrapper), delimiter=delim)
                    for lineno, row in enumerate(reader, 2):
                        if needle in ' '.join(str(x) for x in row.values()).casefold():
                            matched.append({'file': info.filename, 'row': lineno,
                                            'record': {str(k)[:80]: str(v)[:600] for k, v in row.items()}})
                            if len(matched) >= max_items:
                                break
                elif info.filename.lower().endswith('.xlsx'):
                    try:
                        matched.extend(search_xlsx(member.read(), needle, info.filename, max_items - len(matched)))
                    except (OSError, ValueError, zipfile.BadZipFile) as exc:
                        raise UpstreamError('Malformed XLSX within official archive') from exc
                else:
                    # Stream bounded chunks without requiring XML parsing; data remains a lead only.
                    line_no = 0
                    for rawline in member:
                        line_no += 1
                        if needle.encode('utf-8') in rawline.lower():
                            matched.append({'file': info.filename, 'row': line_no,
                                            'preview': rawline[:900].decode('utf-8', errors='replace')})
                            if len(matched) >= max_items:
                                break
    return matched


async def cordis_search(db: Session, organisation: str, transport=None):
    term = check_keyword(organisation, 3, 120)
    raw, url, _ = await fetch_official(CORDIS_BULK, limit=MAX_ARCHIVE, transport=transport)
    matches = _filtered_archive(raw, term)
    src = capture(db, 'cordis_bulk_horizon', 'horizon:monthly-export', url, raw, 'application/zip')
    from .reconcile_v3 import import_cordis_matches
    imported = import_cordis_matches(db, src.id, matches)
    return {'source_id': src.id, 'sha256': src.sha256, 'matches': matches,
            'canonical_records_imported': imported,
            'interpretation': 'CORDIS values may report commitments/allocations, not cash transfers; no links auto-established.'}


async def declarations_search(db: Session, search_term: str, transport=None):
    term = check_keyword(search_term, 3, 120)
    raw, url, _ = await fetch_official(COMMISSION_INTERESTS, limit=MAX_ARCHIVE, transport=transport)
    hits = _filtered_archive(raw, term)
    src = capture(db, 'ec_machine_declarations', '2026-10-05', url, raw, 'application/zip')
    return {'source_id': src.id, 'sha256': src.sha256, 'matches': hits,
            'warning': 'Text matches are discovery leads, not proof of a legal conflict of interest.'}
