"""Produce blinded, provenance-anchored **unlabeled** tasks for two reviewers.

No algorithm is allowed to self-annotate or claim independent evaluation success.
Original documents are read from approved local archives; source bytes are not
replaced, altered or committed to the public repository.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import zipfile
from pathlib import Path
from datetime import datetime, timezone
from html.parser import HTMLParser
from pypdf import PdfReader

LANG={
 'originals/DE_BUNDESTAG_20_5883.pdf':'de',
 'originals/PT_TDC_13_2023.pdf':'pt',
 'originals/PL_KAS_OFFICIAL_NOTICE_2026.html':'pl',
 'originals/PL_HEALTH_COURT_NOTICE_2026.html':'pl',
}

class VisibleText(HTMLParser):
    def __init__(self):super().__init__();self.buf=[];self.hide=0
    def handle_starttag(self,t,a):
        if t in ('style','script','noscript'):self.hide+=1
    def handle_endtag(self,t):
        if t in ('style','script','noscript') and self.hide:self.hide-=1
    def handle_data(self,s):
        if not self.hide:self.buf.append(s)


def tasks_from_zip(path:Path, *, max_excerpts_per_pdf=3)->list[dict]:
    output=[]
    with zipfile.ZipFile(path) as z:
        for name in sorted(n for n in z.namelist() if n.startswith('originals/')):
            if not name.lower().endswith(('.pdf','.html')):continue
            original=z.read(name)
            sha=hashlib.sha256(original).hexdigest()
            if name.lower().endswith('.pdf'):
                reader=PdfReader(io.BytesIO(original),strict=False)
                n=len(reader.pages)
                selected=sorted(set([0,n//2,n-1]))[:max_excerpts_per_pdf]
                pieces=[(f'pdf:page:{i+1}',reader.pages[i].extract_text() or '') for i in selected]
            else:
                parser=VisibleText();parser.feed(original.decode('utf-8',errors='replace'))
                pieces=[('html:visible_text',' '.join(' '.join(parser.buf).split()))]
            for locator,text in pieces:
                # only generate usable reviewer excerpts; omitted pages remain unreviewed.
                # The full selected-page text is retained in the restricted reviewer pack,
                # not committed to repository. Every task contains an exact hash.
                low_text = len(text.strip()) < 150
                output.append({'task_id':hashlib.sha256(f'{sha}|{locator}'.encode()).hexdigest()[:18],
                   'source_archive':path.name,'original_filename':name,'original_sha256':sha,
                   'language_hint_not_verified':LANG.get(name,'en'),
                   'locator':locator,'text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                   'extracted_text_not_human_checked':text[:16000],
                   'annotation':{'reviewer_id':None,'extraction_fidelity':'UNREVIEWED',
                     'entities':[],'financial_statements':[],
                     'contradictions':[],'reasoned_abstentions':[],
                     'uncertain_spans':[]},
                   'status':'IMAGE_LAYOUT_REVIEW_REQUIRED_NOT_TEXT_GOLD' if low_text
                         else 'AWAITING_HUMAN_ANNOTATION',
                   'low_text_requires_visual_fidelity_review':low_text})
    return output


def build(archives:list[Path],folder:Path):
    folder.mkdir(parents=True,exist_ok=True)
    all_tasks=[]
    for p in archives:all_tasks.extend(tasks_from_zip(p))
    full_manifest={'dataset_class':'UNLABELED_REAL_SOURCE_REVIEW_TASKS_NOT_INDEPENDENTLY_VALIDATED',
      'created_utc':datetime.now(timezone.utc).isoformat(),
      'annotation_protocol':'benchmarks/INDEPENDENT_ANNOTATION_PROTOCOL_V15.md',
      'blinding':'reviewers annotate without model outputs; separate reviewer packets',
      'task_count':len(all_tasks),
      'task_refs':[{'task_id':x['task_id'],'original_sha256':x['original_sha256'],
                    'text_sha256':x['text_sha256'],'locator':x['locator']} for x in all_tasks],
      'independent_annotators_completed':0,
      'expert_accuracy_estimated':False}
    (folder/'task-manifest.json').write_text(json.dumps(full_manifest,indent=2,ensure_ascii=False))
    for reviewer in ('reviewer_A','reviewer_B'):
        # independent private task packets, empty answers. Not gold labels.
        (folder/(reviewer+'_BLIND_UNLABELLED.json')).write_text(json.dumps({
           'reviewer_role':reviewer,'task_count':len(all_tasks),'tasks':all_tasks,
           'instruction':'Annotate independently, do not treat proposed fields as actual facts.'
        },ensure_ascii=False,indent=2),encoding='utf-8')
    return full_manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    a=parser.parse_args();print(json.dumps(build(a.archives,a.output_dir),indent=2)[:600])
if __name__=='__main__':main()
