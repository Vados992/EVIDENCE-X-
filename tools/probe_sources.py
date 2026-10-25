"""EVIDENCE-X official API compatibility verification (read-only, explicit execution).

Execute from an internet-connected operator/CI runner. This is NOT a full integration
certificate. HTTP success, schema compatibility and factual validation are separate.
It never stores credentials or reproduces an entire source response in its report.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from defusedxml import ElementTree as ET

import httpx

USER_AGENT = 'EVIDENCE-X/0.4-source-probe (+official-public-research; low-volume)'


@dataclass(frozen=True)
class SourceSpec:
    name: str
    url: str
    method: str = 'GET'
    params: dict | None = None
    body: dict | None = None
    parser: str = 'json'
    schema: str = ''
    headers: dict | None = None
    max_bytes: int = 3_000_000


SOURCES = (
    SourceSpec('GLEIF', 'https://api.gleif.org/api/v1/lei-records',
               params={'page[size]': '1'}, schema='gleif'),
    SourceSpec('French company registry', 'https://recherche-entreprises.api.gouv.fr/search',
               params={'q': 'LA POSTE', 'per_page': '1'}, schema='france'),
    SourceSpec('Spanish BORME index', 'https://www.boe.es/datosabiertos/api/borme/sumario/20240529',
               parser='xml', schema='borme', headers={'Accept':'application/xml'}),
    SourceSpec('Funding & Tenders PIC example',
               'https://api.tech.ec.europa.eu/search-api/prod/rest/document/999991722',
               params={'apiKey': 'SEDIA_PERSON'}, schema='funding_pic', max_bytes=16_000_000),
    SourceSpec('TED notice search', 'https://api.ted.europa.eu/v3/notices/search',
               method='POST', body={'query': 'publication-date>=20260101',
                                     'fields': ['publication-number', 'notice-title', 'publication-date'],
                                     'page': 1, 'limit': 1, 'scope': 'ALL', 'paginationMode': 'PAGE_NUMBER'},
               schema='ted'),
    SourceSpec('CORDIS public projects', 'https://cordis.europa.eu/projects',
               parser='html', schema='cordis_page'),
    SourceSpec('EUR-Lex primary judgment',
               'https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62023TJ0036',
               parser='html', schema='eurlex_page'),
    SourceSpec('European Court of Auditors report',
               'https://op.europa.eu/webpub/eca/special-reports/covid19-vaccines-19-2022/en/index.html',
               parser='html', schema='eca_page'),
)


def validate_shape(spec: SourceSpec, raw: bytes, content_type: str):
    """Conservative structural checks; not proof of completeness or authenticity."""
    if not raw:
        raise ValueError('Empty HTTP response')
    if spec.parser == 'xml':
        root = ET.fromstring(raw)
        if 'borme' not in root.tag.lower() and b'borme' not in raw[:6000].lower():
            raise ValueError('XML lacks expected BORME marker')
        return {'root': root.tag}
    if spec.parser == 'html':
        if not any(x in content_type for x in ('text/html', 'application/xhtml+xml')):
            raise ValueError('Expected an HTML primary source; got different content-type')
        if b'<html' not in raw[:10000].lower() and b'<!doctype html' not in raw[:10000].lower():
            raise ValueError('HTML document marker missing')
        lowered = raw.lower()
        if b'robot' in lowered and b'verify that' in lowered:
            raise ValueError('Provider served anti-bot verification rather than primary document')
        identity = {'cordis_page':(b'cordis', b'projects'),
                    'eurlex_page':(b'62023tj0036', b't-36/23'),
                    'eca_page':(b'vaccine procurement',b'special report')}.get(spec.schema)
        if identity and not any(token in lowered for token in identity):
            raise ValueError('HTML does not identify target primary document')
        return {'html_marker_present': True, 'document_identity_marker': True,
                'content_validation': 'manual_review_required'}
    if 'json' not in content_type:
        raise ValueError('Expected JSON content-type')
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError('JSON response must be an object')
    marker = spec.schema
    if marker == 'gleif':
        if not isinstance(payload.get('data'), list):
            raise ValueError('GLEIF response lacks data array')
    elif marker == 'france':
        if not isinstance(payload.get('results'), list):
            raise ValueError('FR search lacks results array')
    elif marker == 'ted':
        if not isinstance(payload.get('notices'), list):
            raise ValueError('TED search lacks notices array')
    elif marker == 'funding_pic':
        # Official PIC document response shape may evolve. Strictly verify it is
        # a nonempty object, but leave provider-specific decoding as unverified.
        if not payload:
            raise ValueError('Empty F&T JSON document object')
        return {'json_keys': sorted(payload.keys())[:15], 'content_validation': 'schema_review_required'}
    else:
        raise ValueError('No schema validator configured')
    return {'json_keys': sorted(payload.keys())[:15]}


async def probe(client: httpx.AsyncClient, spec: SourceSpec):
    started = datetime.now(timezone.utc).isoformat()
    safe_url = spec.url  # No secrets or arbitrary user-supplied URLs.
    entry = {'provider': spec.name, 'endpoint': safe_url, 'observed_utc': started,
             'network_checked': True, 'http_status': None, 'shape_verified': False,
             'status': 'not_checked', 'statement': 'Presence/absence of matching records NOT inferred'}
    try:
        response = await client.request(spec.method, spec.url, params=spec.params, json=spec.body,headers=spec.headers)
        entry['http_status'] = response.status_code
        entry['media_type'] = response.headers.get('content-type', '').split(';')[0].lower()
        # No redirects to unapproved destinations; no silent browser fallback.
        if response.is_redirect:
            entry['status'] = 'redirect_requires_review'
            return entry
        if response.status_code != 200:
            entry['status'] = 'http_error'
            return entry
        raw = response.content
        if len(raw) > spec.max_bytes:
            entry['response_size'] = len(raw)
            entry['status'] = 'response_too_large'
            return entry
        entry['response_size'] = len(raw)
        entry['response_sha256'] = hashlib.sha256(raw).hexdigest()
        try:
            entry['shape'] = validate_shape(spec, raw, entry['media_type'])
            entry['shape_verified'] = spec.schema != 'funding_pic'
            entry['status'] = ('compatible_shape' if entry['shape_verified'] else 'reachable_needs_schema_review')
        except (ValueError, ET.ParseError, json.JSONDecodeError) as exc:
            entry['status'] = 'shape_incompatible'
            entry['error_type'] = type(exc).__name__
        return entry
    except (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError) as exc:
        entry['status'] = 'network_unavailable'
        entry['error_type'] = type(exc).__name__
    except httpx.HTTPError as exc:
        entry['status'] = 'transport_error'
        entry['error_type'] = type(exc).__name__
    return entry


async def run_probes(specs=SOURCES, transport=None, timeout=18):
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, transport=transport,
            headers={'User-Agent': USER_AGENT, 'Accept': '*/*'}) as client:
        records = []
        for spec in specs:
            records.append(await probe(client, spec))
    return {'tool': 'EVIDENCE-X Live Source Probe v0.4',
            'started_utc': datetime.now(timezone.utc).isoformat(),
            'network_scope': 'runtime_with_network_access_only',
            'tests': records,
            'conclusion': 'Compatibility checks, NOT source authentication or findings of misconduct.'}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', default='validation/live-source-probe.json')
    p.add_argument('--strict', action='store_true', help='Exit nonzero unless all sources respond compatibly')
    args = p.parse_args()
    report = asyncio.run(run_probes())
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({x['provider']: x['status'] for x in report['tests']}, indent=2))
    print('Report:', target)
    if args.strict and any(x['status'] != 'compatible_shape' for x in report['tests']):
        raise SystemExit(2)


if __name__ == '__main__':
    main()
