"""Reproducible controlled evaluation; never calls a dataset 'independent' by default."""
from __future__ import annotations
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime,timezone

from app.semantic_v13 import lexicon_extract


def _norm(row):
    value=row['value']
    return (row['predicate'],json.dumps(value,ensure_ascii=False,sort_keys=True))


def prf(tp:int,fp:int,fn:int)->dict:
    p=tp/(tp+fp) if tp+fp else 0.0
    r=tp/(tp+fn) if tp+fn else 0.0
    return {'tp':tp,'fp':fp,'fn':fn,'precision':round(p,4),'recall':round(r,4),
            'f1':round(2*p*r/(p+r),4) if p+r else 0.0}


def evaluate(dataset:dict)->dict:
    if dataset.get('dataset_class') not in {'SYNTHETIC_FROZEN_NOT_EXTERNALLY_VALIDATED',
                                            'EXTERNAL_HUMAN_LABELED_HOLDOUT'}:
        raise ValueError('Explicit dataset provenance classification required')
    if dataset['dataset_class']=='EXTERNAL_HUMAN_LABELED_HOLDOUT':
        if not dataset.get('annotation_protocol') or not dataset.get('independent_reviewer_id'):
            raise ValueError('Independent evaluation must identify annotation protocol and reviewer')
    cases=dataset['cases']
    if not 1<=len(cases)<=10000:raise ValueError('Bounded nonempty evaluation required')
    if len({c['id'] for c in cases})!=len(cases):raise ValueError('Duplicate benchmark case ids')
    result={};totals=Counter();languages=defaultdict(Counter)
    for case in cases:
        extracted=lexicon_extract(case['text'],'dataset:'+case['id'],dataset['scope_key'])
        observed=Counter(_norm(c) for c in extracted)
        gold=Counter(_norm(g) for g in case['expected'])
        tp=sum((observed & gold).values())
        fp=sum((observed-gold).values())
        fn=sum((gold-observed).values())
        totals.update({'tp':tp,'fp':fp,'fn':fn})
        languages[case['language']].update({'tp':tp,'fp':fp,'fn':fn,'cases':1})
        result[case['id']]={'language':case['language'],'expected':len(case['expected']),
            'observed':len(extracted),'metrics':prf(tp,fp,fn),
            'outputs':[{'predicate':x['predicate'],'value':x['value']} for x in extracted]}
    pair_tp=pair_fp=pair_fn=pair_tn=0
    for pair in dataset.get('pair_gold',[]):
        a,b=result[pair['left']]['outputs'],result[pair['right']]['outputs']
        # Only same predicate, comparable currency; temporal alignment is a
        # separate mandatory gate in real investigations.
        observed=any(x['predicate']==y['predicate'] and
                     x['value'].get('currency')==y['value'].get('currency') and
                     x['value']!=y['value'] for x in a for y in b)
        expected=bool(pair['opposition'])
        pair_tp+=int(observed and expected)
        pair_fp+=int(observed and not expected)
        pair_fn+=int(not observed and expected)
        pair_tn+=int(not observed and not expected)
    return {'dataset_id':dataset['dataset_id'],'dataset_class':dataset['dataset_class'],
        'n_documents':len(cases),'n_gold_extractions':sum(len(c['expected']) for c in cases),
        'extraction':prf(totals['tp'],totals['fp'],totals['fn']),
        'by_language':{l:{'cases':x['cases'],**prf(x['tp'],x['fp'],x['fn'])} for l,x in sorted(languages.items())},
        'disagreement_pair_eval':{**prf(pair_tp,pair_fp,pair_fn),'true_negative':pair_tn,
              'n_pairs':len(dataset.get('pair_gold',[])),
              'limitation':'Assumed shared time/scope in artificial fixture pairs only'},
        'cases':result,
        'limitations':['Synthetic holdout does NOT measure independent performance on real investigations',
          'Unstructured PDFs, tables, scans, multilingual legal terminology, and contextual amendments need expert labels',
          'SHA-256 and verbatim quotes check data provenance, NOT external truth or legal admissibility',
          'No baseline comparison to an independently evaluated multilingual model']}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',default='benchmarks/semantic_holdout_v13.json')
    parser.add_argument('--output',default='validation/semantic-holdout-v13.json')
    args=parser.parse_args()
    path=Path(args.dataset)
    ds=json.loads(path.read_text(encoding='utf-8'))
    result=evaluate(ds)
    result['dataset_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    result['evaluated_at_utc']=datetime.now(timezone.utc).isoformat()
    target=Path(args.output);target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k in ('dataset_id','n_documents','extraction','disagreement_pair_eval')},indent=2))

if __name__=='__main__':main()
