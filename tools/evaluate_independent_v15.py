"""Measurement harness for *separately annotated* evidence extraction.

No dataset is certified as independently reviewed by simply choosing a flag.
Real gold requires two distinct reviewers, preserved source bytes and explicit
annotation-protocol metadata; third-party verification remains a separate step.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

ALLOWED_CLASSES={'synthetic_demo','external_dual_annotator_pending_audit'}
SUPPORTED={'payment_status','contract_amount','grant_allocation'}


def _key(item):
    return (item['predicate'],json.dumps(item['value'],sort_keys=True,ensure_ascii=False),item['quote'])


def _scores(tp,fp,fn):
    p=tp/(tp+fp) if (tp+fp) else 0.0
    r=tp/(tp+fn) if (tp+fn) else 0.0
    return {'tp':tp,'fp':fp,'fn':fn,'precision':round(p,4),'recall':round(r,4),
            'f1':round((2*p*r/(p+r)) if p+r else 0.0,4)}


def _check_item(item,text):
    if not isinstance(item,dict) or item.get('predicate') not in SUPPORTED:
        raise ValueError('Unsupported annotation predicate')
    if not isinstance(item.get('quote'),str) or item['quote'] not in text or len(item['quote'])<18:
        raise ValueError('Gold quote not literally anchored to extracted text')
    if not isinstance(item.get('value'),dict):
        raise ValueError('Gold value must be a structured object')
    if item['predicate']=='payment_status' and item['value'] not in ({'value':'paid'},{'value':'unpaid'}):
        raise ValueError('Payment status not a validated category')
    if item['predicate']!='payment_status' and (set(item['value'])!={'value','currency'} or
        not isinstance(item['value']['value'],str) or not isinstance(item['value']['currency'],str)):
        raise ValueError('Invalid amount annotation')
    return _key(item)


def evaluate(dataset:dict, *,extractor=None,corpus_root:Path|None=None) -> dict:
    if dataset.get('dataset_class') not in ALLOWED_CLASSES:
        raise ValueError('Dataset provenance classification required')
    real=dataset['dataset_class']=='external_dual_annotator_pending_audit'
    if real and (not dataset.get('annotation_protocol') or
                 not dataset.get('annotation_organization') or
                 not dataset.get('collection_description')):
        raise ValueError('External validation must name protocol, organization and collection')
    if extractor is None:
        from app.semantic_v13 import lexicon_extract
        extractor=lexicon_extract
    docs=dataset.get('documents')
    if not isinstance(docs,list) or not 1<=len(docs)<=10000:
        raise ValueError('Require 1–10000 documents')
    if len({d.get('id') for d in docs})!=len(docs):
        raise ValueError('Duplicate document identifiers')
    total=defaultdict(lambda:{'tp':0,'fp':0,'fn':0,'documents':0,'abstained':0})
    annotation_disagreements=[]
    incomplete=[]
    examples=[]
    for d in docs:
        text=d.get('text','')
        if not isinstance(text,str) or not 18<=len(text)<=350000:
            raise ValueError('Invalid bounded extracted text')
        if hashlib.sha256(text.encode('utf-8')).hexdigest()!=d.get('text_sha256'):
            raise ValueError('Extracted text hash mismatch')
        if not isinstance(d.get('scope_key'),str) or not d['scope_key']:
            raise ValueError('Exact document reference required')
        anns=d.get('annotations',[])
        if len(anns)!=2 or len({a.get('reviewer_id') for a in anns})!=2:
            raise ValueError('Two separate annotator IDs required')
        if real:
            src=d.get('source_file','')
            if not corpus_root or not src:
                raise ValueError('Real-document evaluation requires preserved original bytes')
            root=corpus_root.resolve()
            source=(root/src).resolve()
            if not source.is_relative_to(root) or not source.is_file():
                raise ValueError('Source file absent or outside corpus directory')
            if hashlib.sha256(source.read_bytes()).hexdigest()!=d.get('original_sha256'):
                raise ValueError('Original document SHA-256 mismatch')
            if not d.get('original_source_url') or not d.get('text_locator_reviewed_by'):
                raise ValueError('External provenance and human text-extraction review required')
            if d['text_locator_reviewed_by'] in {a['reviewer_id'] for a in anns}:
                raise ValueError('Text extraction review should be separate from gold annotation')
        pair=[]
        for a in anns:
            if not isinstance(a.get('items'),list):raise ValueError('Gold items must be a list')
            pair.append(set(_check_item(item,text) for item in a['items']))
        agreed=pair[0]&pair[1]
        if pair[0]!=pair[1]:
            annotation_disagreements.append({'document_id':d['id'],
               'annotator_1_only':len(pair[0]-agreed),'annotator_2_only':len(pair[1]-agreed),
               'state':'REQUIRES_THIRD_REVIEWER_NO_SILENT_ADJUDICATION'})
            # Do not score unadjudicated label disagreements as model errors.
            incomplete.append(d['id']);continue
        predicted=extractor(text,'benchmark:'+str(d['id']),d['scope_key'])
        pred=set(_check_item(x,text) for x in predicted)
        tp=len(agreed&pred);fp=len(pred-agreed);fn=len(agreed-pred)
        lang=d.get('language','und')
        if not isinstance(lang,str) or len(lang)>5:raise ValueError('Invalid language code')
        for key in ['ALL',lang]:
            total[key]['tp']+=tp;total[key]['fp']+=fp;total[key]['fn']+=fn
            total[key]['documents']+=1
            total[key]['abstained']+=int(not pred)
        examples.append({'document_id':d['id'],'language':lang,
                         'tp':tp,'fp':fp,'fn':fn,'predicted':len(pred),'gold':len(agreed)})
    allsc=total.get('ALL',{})
    return {'dataset_id':dataset.get('dataset_id','unnamed'),
            'dataset_class':dataset['dataset_class'],
            'label_assurance':'UNVERIFIED_SELF_REPORTED_EXTERNAL_ANNOTATION_METADATA' if real
                   else 'SYNTHETIC_DEMO_NOT_GENERALIZABLE',
            'external_independent_validation_completed':False,
            'number_of_documents':len(docs),
            'scored_documents':allsc.get('documents',0),
            'excluded_for_annotation_disagreement':incomplete,
            'annotation_disagreements':annotation_disagreements,
            'global':{**_scores(allsc.get('tp',0),allsc.get('fp',0),allsc.get('fn',0)),
                      'abstention_documents':allsc.get('abstained',0)},
            'by_language':{k:{**_scores(v['tp'],v['fp'],v['fn']),
                         'documents':v['documents'],'abstentions':v['abstained']}
                           for k,v in total.items() if k!='ALL'},
            'per_document':examples,
            'limitations':[
                'Two annotator IDs and retained bytes do not establish external independence.',
                'Unadjudicated annotation disagreements excluded; report exclusions alongside metrics.',
                'Metrics address constrained extraction, not legal meaning, causal inference or guilt.',
                'Results cannot be generalized from tiny, curated or synthetic datasets.',
                'A separate blinded real-document annotation and audit is required.'
            ]}


def main():
    p=argparse.ArgumentParser(description='Evaluate with provenance and independent-review guardrails')
    p.add_argument('dataset',type=Path)
    p.add_argument('--corpus-root',type=Path)
    p.add_argument('--output',type=Path,default=Path('validation/v15-evaluation.json'))
    args=p.parse_args()
    report=evaluate(json.loads(args.dataset.read_text('utf-8')),corpus_root=args.corpus_root)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'evaluation_file':str(args.output),'n':report['scored_documents'],
                      'scores':report['global'],'assurance':report['label_assurance']},ensure_ascii=False))

if __name__=='__main__':main()
