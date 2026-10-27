"""Read-only replay of pre-captured source bytes. Not a labelled accuracy evaluation.

Never fetches data or infers guilt. Operator supplies a ZIP of official originals.
The output identifies which files are processable and how many unreviewed leads are
produced; labels and expert source authentication are separate procedures.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import io
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app.db import Source
from app.semantic_v13 import source_segments,lexicon_extract

MEDIA={'.pdf':'application/pdf','.html':'text/html','.json':'application/json',
       '.txt':'text/plain','.xml':'application/xml'}


def inspect_archive(path:str,max_documents=25):
    results=[]
    with zipfile.ZipFile(path) as z:
        members=[x for x in z.infolist() if x.filename.startswith('originals/') and
           Path(x.filename).suffix.lower() in MEDIA and not x.is_dir()]
        for member in members[:max_documents]:
            # ZIP safety: never extract to disk; check uncompressed size in advance.
            if member.file_size > 6_000_000:
                results.append({'filename':member.filename,'status':'oversized_unprocessed','bytes':member.file_size})
                continue
            raw=z.read(member)
            src=Source(id='ephemeral:'+str(len(results)),payload=raw,
                       sha256=hashlib.sha256(raw).hexdigest(),media_type=MEDIA[Path(member.filename).suffix.lower()])
            row={'filename':member.filename,'sha256':src.sha256,'bytes':len(raw)}
            try:
                # Work through entire long PDFs in bounded windows, reporting gaps.
                if src.media_type=='application/pdf':
                    from pypdf import PdfReader
                    pages=len(PdfReader(io.BytesIO(src.payload),strict=False).pages)
                    windows=range(1,pages+1,25)
                else:
                    pages=None
                    windows=[1]
                leads=[];chars=0;processed=0
                for start in windows:
                    segments=source_segments(src,start_page=start,max_pages=25)
                    processed+=len(segments)
                    for part in segments:
                        chars+=len(part.text)
                        if len(leads)<60:
                            leads.extend(lexicon_extract(part.text,part.locator,'UNVERIFIED-RESEARCH-REPLAY'))
                row.update({'status':'parsed_original_bytes_unreviewed',
                            'text_chars':chars,'pdf_pages':pages,'pages_processed':processed,
                            'coverage_complete':(pages is None or processed==pages),
                            'unreviewed_candidate_count':len(leads[:60]),
                            'candidate_categories':sorted(set(x['predicate'] for x in leads)),
                            'warning':'NOT an assessment that generated text correctly represents the original legal/financial context'})
            except Exception as exc:
                row.update({'status':'blocked_or_incompatible','error_type':type(exc).__name__,
                            'reason':str(exc)[:140]})
            results.append(row)
    return {'source_archive_sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest(),
      'run_type':'REAL_ORIGINAL_BYTES_UNLABELLED_PARSING_SMOKE_ONLY',
      'source_documents':len(results),'parsed':sum(x['status']=='parsed_original_bytes_unreviewed' for x in results),
      'results':results,
      'limitations':['No source was verified for factual accuracy or court admissibility',
        'No human labels are supplied; extraction precision/recall cannot be measured for these documents',
        'PDFs without embedded text and documents above safety limits are not processed',
        'Unreviewed semantic candidates must never be published as findings']}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--archive',required=True)
    p.add_argument('--output',default='validation/real-corpus-v13.json')
    a=p.parse_args()
    result=inspect_archive(a.archive)
    result['generated_at_utc']=datetime.now(timezone.utc).isoformat()
    dst=Path(a.output);dst.parent.mkdir(parents=True,exist_ok=True)
    dst.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({'documents':result['source_documents'],'parsed':result['parsed'],
                      'states':{r['filename']:r['status'] for r in result['results']}},indent=2))

if __name__=='__main__':main()
