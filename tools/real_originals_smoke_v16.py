"""Read-only coverage audit for *actual* preserved Pfizer official-source ZIPs.

Produces no autonomous factual conclusions, annotations, guilt attribution or OCR.
Use on authorized local archives; output intentionally omits source text.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from app.eie_pagination_v16 import original_pdf_observations


def _source_map(z:zipfile.ZipFile)->dict:
    names=set(z.namelist())
    if 'manifest.json' in names:
        data=json.loads(z.read('manifest.json'))
        return {x['file']:x['sha256'] for x in data.get('documents',[]) if 'sha256' in x}
    if 'validation/primary-source-receipt.json' in names:
        data=json.loads(z.read('validation/primary-source-receipt.json'))
        # The local bundle maps under originals/<source_id>.pdf and the official
        # file manifests include exact SHA-256. Do not infer hashes from the URL.
        result={}
        for record in data.get('files',[]):
            if isinstance(record,dict):
                name=record.get('archive_path') or record.get('path') or record.get('file')
                sha=record.get('sha256')
                if name and sha:result[name]=sha
        for record in data.get('source_observations',[]):
            if record.get('state')=='captured_identity_tokens_match':
                sid=record.get('id')
                if sid and record.get('sha256'):
                    ext='.pdf' if record.get('kind','').endswith('pdf') else '.html'
                    result.setdefault('originals/'+sid+ext,record['sha256'])
        return result
    raise ValueError('No approved source receipt in archive')


def audit_archive(path:Path)->dict:
    report={'archive':path.name,'archive_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'result_type':'REAL_ORIGINAL_PDF_PARSING_NOT_INDEPENDENT_GOLD_VALIDATION',
            'documents':[],'pdf_document_count':0,'pdf_pages_visited':0,'pdf_pages_low_text':0,
            'authenticity_verified_by_independent_expert':False,
            'semantic_precision_recall_measured':False}
    with zipfile.ZipFile(path) as z:
        expected=_source_map(z)
        for entry in sorted(n for n in z.namelist() if n.startswith('originals/') and n.lower().endswith('.pdf')):
            raw=z.read(entry)
            observed=hashlib.sha256(raw).hexdigest()
            expected_sha=expected.get(entry)
            row={'file':entry,'bytes':len(raw),'sha256':observed,
                 'manifest_sha256_matches':expected_sha==observed if expected_sha else False}
            if not expected_sha:
                row['state']='MISSING_PRIOR_HASH';report['documents'].append(row);continue
            if observed!=expected_sha:
                row['state']='SOURCE_INTEGRITY_FAILURE';report['documents'].append(row);continue
            try:
                pages=original_pdf_observations(raw,expected_sha256=expected_sha)
                row.update({'state':'PAGE_COVERAGE_AUDITED_NOT_FACT_VALIDATED',
                  'pages_visited':pages['pages_visited'],'total_pages':pages['total_pages'],
                  'low_text_pages':pages['low_text_page_numbers'],
                  'page_text_sha256':[p['sha256'] for p in pages['page_observations']],
                  'total_extracted_chars':sum(p['characters'] for p in pages['page_observations']),
                  'needs_ocr_or_visual_review':bool(pages['low_text_page_numbers'])})
                report['pdf_document_count']+=1
                report['pdf_pages_visited']+=pages['pages_visited']
                report['pdf_pages_low_text']+=len(pages['low_text_page_numbers'])
            except Exception as exc:
                row['state']='PDF_PARSING_FAILED'
                row['error_type']=type(exc).__name__
            report['documents'].append(row)
    report['all_pdf_original_hashes_pass']=all(x['manifest_sha256_matches'] for x in report['documents'])
    report['all_pdf_page_coverage_pass']=all(x['state']=='PAGE_COVERAGE_AUDITED_NOT_FACT_VALIDATED' for x in report['documents'])
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    a=parser.parse_args()
    result={'schema':'evidence-x-real-document-parsing-smoke-v16',
            'run_utc':datetime.now(timezone.utc).isoformat(),
            'independent_human_validation_completed':False,
            'archives':[audit_archive(x) for x in a.archives]}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    for x in result['archives']:
        print(x['archive'],x['pdf_document_count'],x['pdf_pages_visited'],
              'pages',x['pdf_pages_low_text'],'low text pages','integrity',x['all_pdf_original_hashes_pass'])

if __name__=='__main__':main()
