"""Explicit opt-in external API compatibility probe; read-only and no allegations.

Run on a server with internet access: python tools/probe_sources.py
Never claims coverage or data absence when a provider is unavailable.
"""
import asyncio
import json
from datetime import date

import httpx

SOURCES=[
    ('GLEIF', 'GET', 'https://api.gleif.org/api/v1/lei-records', {'page[size]':'1'}),
    ('France RNE search', 'GET', 'https://recherche-entreprises.api.gouv.fr/search', {'q':'LA POSTE','per_page':'1'}),
    ('EU BORME index', 'GET', 'https://www.boe.es/datosabiertos/api/borme/sumario/20261023', {}),
    ('EU F&T public PIC', 'GET', 'https://api.tech.ec.europa.eu/search-api/prod/rest/document/999991722', {'apiKey':'SEDIA_PERSON'}),
]

async def main():
    report=[]
    async with httpx.AsyncClient(timeout=10,follow_redirects=False,headers={'User-Agent':'EVIDENCE-X/0.3 smoke-check'}) as client:
        for name, method, url, params in SOURCES:
            try:
                r=await client.request(method,url,params=params)
                report.append({'provider':name,'http_status':r.status_code,
                               'content_type':r.headers.get('content-type'),
                               'sample_bytes':len(r.content[:256]),'schema_verified':False,
                               'result':'HTTP connectivity only; inspect response shape before enabling import'})
            except httpx.HTTPError as e:
                report.append({'provider':name,'result':'unavailable','exception_type':type(e).__name__,
                               'schema_verified':False})
    print(json.dumps({'checked_on':str(date.today()),'sources':report},indent=2))

if __name__=='__main__':
    asyncio.run(main())
