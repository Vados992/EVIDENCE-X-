"""Read-only real-source contract probes. A green CI job is NOT a green provider result.

Exports machine-readable observations, never allegations. CORDIS bulk is opt-in because
monthly ZIP is large; schedule at low frequency and respect provider terms.
"""
from __future__ import annotations
import argparse
import csv
import io
import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from app.structured_v5 import (_get_bytes, _json_object, _ft_items, _validate_cellar_notice,
                               FTS_SEARCH, CORDIS_BULK, CELLAR_CELEX, CELLAR_SPARQL,
                               _cellar_query, _cellar_candidates, _archive_members, _parse_cordis_csv)


async def probe(transport=None, include_cordis=False):
    observations=[]
    async def step(name, operation):
        try:
            obj = await operation()
            observations.append({'provider':name, **obj})
        except Exception as exc:
            observations.append({'provider':name, 'state':'blocked_or_incompatible',
                                 'exception':type(exc).__name__, 'reason':str(exc)[:160]})
    async def fts():
        query={'bool':{'must':[{'terms':{'type':['0','1','2','8']}}]}}
        raw,url,media=await _get_bytes(FTS_SEARCH, transport=transport, method='POST',
                    params={'apiKey':'SEDIA','text':'health','language':'en'},
                    data={'query':json.dumps(query,separators=(',',':'))},
                    max_bytes=16_000_000)
        data=_json_object(raw)
        container,records=_ft_items(data)
        return {'state':'mapped_container' if container else 'reachable_unknown_schema',
                'http':200, 'bytes':len(raw), 'sha256':hashlib.sha256(raw).hexdigest(),
                'media_type':media,'root_keys':sorted(data.keys())[:35],
                'container':container,'count_preview':len(records),
                'first_result_keys':sorted(records[0].keys())[:45] if records and isinstance(records[0],dict) else [],
                'first_result_content_keys':sorted(records[0]['content'].keys())[:40]
                    if records and isinstance(records[0],dict) and isinstance(records[0].get('content'),dict) else [],
                'url':url}
    async def cellar():
        celex='62023TJ0036'
        raw,url,media=await _get_bytes(CELLAR_CELEX+celex,params={'language':'en'},
                  accept='application/xml;notice=tree', max_bytes=8_000_000,
                  cellar_redirects=True,transport=transport)
        notice=_validate_cellar_notice(raw,celex)
        return {'state':'metadata_xml_only_not_judgment','http':200,'bytes':len(raw),
                'sha256':hashlib.sha256(raw).hexdigest(),'media_type':media,'xml_root':notice['root'],'url':url}
    async def cellar_sparql():
        celex='62023TJ0036'
        raw,url,media=await _get_bytes(CELLAR_SPARQL,params={'query':_cellar_query(celex,'en')},
                  accept='application/sparql-results+json', max_bytes=3_000_000,transport=transport)
        parsed=_json_object(raw,expected=('results',))
        candidates=_cellar_candidates(parsed)
        doc_status='not_available'
        doc_hash=None
        if candidates:
            try:
                doc, doc_url, doc_media=await _get_bytes(candidates[0],accept='application/pdf',
                        max_bytes=12_000_000,cellar_redirects=True,transport=transport)
                if doc_media == 'application/pdf' and doc.startswith(b'%PDF-'):
                    doc_status='pdf_bytes_observed_unreviewed'
                    doc_hash=hashlib.sha256(doc).hexdigest()
                else:
                    doc_status='candidate_non_pdf_response'
            except Exception as exc:
                doc_status='pdf_fetch_blocked_'+type(exc).__name__
        return {'state':'structured_metadata_not_judgment', 'http':200,
                'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),
                'media_type':media, 'pdf_candidates':len(candidates),
                'pdf_test_state':doc_status,'pdf_sha256_if_captured':doc_hash, 'url':url}
    async def cordis():
        raw,url,media=await _get_bytes(CORDIS_BULK,transport=transport,
                  accept='application/zip',max_bytes=44_000_000)
        if not raw.startswith(b'PK\x03\x04'):
            raise ValueError('No valid ZIP returned')
        z, members=_archive_members(raw)
        csv_headers={}
        first_project_id=None
        with z:
            names=[entry.filename for entry in members if entry.filename.lower().endswith('.csv')][:12]
            for member in members:
                if member.filename.lower() not in ('project.csv','organization.csv'):
                    continue
                with z.open(member) as fh:
                    reader=csv.DictReader(io.TextIOWrapper(fh,encoding='utf-8-sig',errors='replace'))
                    csv_headers[member.filename]=reader.fieldnames[:35] if reader.fieldnames else []
                    if member.filename.lower()=='project.csv':
                        first=next(reader,{})
                        first_project_id=str(first.get('id') or '').strip()
        exact_id_matches=None
        if first_project_id and first_project_id.isdecimal():
            matches,truncated=_parse_cordis_csv(raw,first_project_id,max_rows=20)
            exact_id_matches={'count':len(matches),'truncated':truncated}
        return {'state':'zip_structure_checked_no_entity_claims','http':200,'bytes':len(raw),
                'sha256':hashlib.sha256(raw).hexdigest(),'media_type':media,
                'csv_members_sample':names,'csv_headers':csv_headers,
                'first_project_id_exact_match_test':exact_id_matches,'url':url}
    await step('Funding & Tenders SEDIA public search', fts)
    await step('CELLAR CELEX 62023TJ0036 XML notice',cellar)
    await step('CELLAR SPARQL CELEX 62023TJ0036',cellar_sparql)
    if include_cordis:
        await step('CORDIS Horizon monthly structured export',cordis)
    else:
        observations.append({'provider':'CORDIS Horizon monthly structured export',
                             'state':'skipped_opt_in_required'})
    return {'created_utc':datetime.now(timezone.utc).isoformat(),
            'scope':'official_public_endpoint_contract_observations_not_factual_findings',
            'observations':observations,
            'warning':'A successful HTTP response does not authenticate document contents or prove a financial connection.'}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output', default='validation/structured-provider-probe.json')
    parser.add_argument('--include-cordis',action='store_true')
    args=parser.parse_args()
    result=asyncio.run(probe(include_cordis=args.include_cordis))
    p=Path(args.output);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'output':str(p),'states':{x['provider']:x['state'] for x in result['observations']}}))


if __name__=='__main__':main()
