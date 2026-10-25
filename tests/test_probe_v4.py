import json
import httpx
import pytest
from tools.probe_sources import run_probes, SourceSpec


@pytest.mark.asyncio
async def test_live_probe_verifies_shape_not_facts():
    def handler(req):
        if req.url.path.endswith('/lei-records'):
            return httpx.Response(200, json={'data': [{'id': 'AAA'}], 'meta': {'pagination': {}}})
        return httpx.Response(200, json={'results': [{'siren': '123456789'}]})
    transport = httpx.MockTransport(handler)
    result = await run_probes(specs=(
        SourceSpec('GLEIF', 'https://api.gleif.org/api/v1/lei-records', schema='gleif'),
        SourceSpec('French company registry', 'https://recherche-entreprises.api.gouv.fr/search', schema='france')
    ), transport=transport)
    assert [x['status'] for x in result['tests']] == ['compatible_shape', 'compatible_shape']
    assert all(x['statement'].endswith('NOT inferred') for x in result['tests'])
    assert all(x['shape_verified'] for x in result['tests'])


@pytest.mark.asyncio
async def test_probe_wrong_schema_is_not_false_absence():
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={'items': []}))
    result = await run_probes((SourceSpec('GLEIF','https://api.gleif.org/api/v1/lei-records', schema='gleif'),), transport)
    assert result['tests'][0]['status'] == 'shape_incompatible'
    assert not result['tests'][0]['shape_verified']


@pytest.mark.asyncio
async def test_probe_unavailable_is_not_empty_dataset():
    def handler(req): raise httpx.ConnectError('offline',request=req)
    result = await run_probes((SourceSpec('GLEIF','https://api.gleif.org/api/v1/lei-records', schema='gleif'),), httpx.MockTransport(handler))
    assert result['tests'][0]['status'] == 'network_unavailable'
    assert result['tests'][0]['http_status'] is None
    assert 'response_sha256' not in result['tests'][0]

@pytest.mark.asyncio
async def test_borme_probe_explicit_xml_accept_and_response_contract():
    spec = next(item for item in __import__('tools.probe_sources', fromlist=['SOURCES']).SOURCES
                if item.schema == 'borme')
    assert spec.headers == {'Accept': 'application/xml'}
    observed = []
    def handler(req):
        observed.append(req.headers.get('accept'))
        return httpx.Response(200, headers={'content-type':'application/xml'},
            content=b'<?xml version="1.0"?><response><status><code>200</code></status><data><sumario><metadatos><publicacion>BORME</publicacion></metadatos></sumario></data></response>')
    results = await run_probes(specs=(spec,),transport=httpx.MockTransport(handler))
    assert results['tests'][0]['status']=='compatible_shape'
    assert observed == ['application/xml']


def test_pic_probe_has_bounded_16mb_limit():
    from tools.probe_sources import SOURCES
    sample=next(s for s in SOURCES if s.schema=='funding_pic')
    assert sample.max_bytes==16_000_000
