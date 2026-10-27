"""Validation harness tests: engineered examples, no measured accuracy on real data."""
import hashlib
import json
from pathlib import Path
import pytest
from tools.evaluate_independent_v15 import evaluate


def synthetic_example():
    return json.loads((Path(__file__).parents[1]/'benchmarks/synthetic_example_v15.json').read_text('utf-8'))


def fixture_extractor(text,locator,scope):
    value={'value':'unpaid'} if 'not paid' in text else {'value':'paid'}
    return [{'predicate':'payment_status','value':value,'quote':text}] if 'paid' in text or 'pagada' in text else []


def test_synthetic_metrics_explicitly_not_external():
    result=evaluate(synthetic_example(),extractor=fixture_extractor)
    assert result['external_independent_validation_completed'] is False
    assert result['dataset_class']=='synthetic_demo'
    assert result['scored_documents']==4
    assert result['global']['tp']==3
    assert result['global']['fn']==0
    assert result['global']['fp']==0


def test_gold_quote_must_match_original_text():
    data=synthetic_example();data['documents'][0]['annotations'][0]['items'][0]['quote']='Invoice paid elsewhere.'
    with pytest.raises(ValueError,match='literal'):
        evaluate(data,extractor=fixture_extractor)


def test_unadjudicated_annotations_excluded_not_hidden():
    data=synthetic_example();data['documents'][0]['annotations'][0]['items']=[]
    report=evaluate(data,extractor=fixture_extractor)
    assert report['scored_documents']==3
    assert len(report['annotation_disagreements'])==1


def test_wrong_source_hash_is_rejected():
    data=synthetic_example();data['documents'][0]['text_sha256']='0'*64
    with pytest.raises(ValueError,match='hash mismatch'):
        evaluate(data,extractor=fixture_extractor)


def test_external_evaluation_requires_real_retained_bytes(tmp_path):
    data=synthetic_example();data.update({'dataset_class':'external_dual_annotator_pending_audit',
       'annotation_protocol':'blind-labeling-v1','annotation_organization':'independent group',
       'collection_description':'representative public audit corpus'})
    with pytest.raises(ValueError,match='preserved original bytes'):
        evaluate(data,extractor=fixture_extractor,corpus_root=tmp_path)


def test_path_traversal_rejected_for_real_corpus(tmp_path):
    data=synthetic_example();data.update({'dataset_class':'external_dual_annotator_pending_audit',
       'annotation_protocol':'protocol','annotation_organization':'group',
       'collection_description':'public audit corpus'})
    for d in data['documents']:
        d.update({'source_file':'../outside.pdf','original_sha256':'0'*64,
                  'original_source_url':'https://op.europa.eu/sample',
                  'text_locator_reviewed_by':'third_party'})
    with pytest.raises(ValueError,match='outside corpus'):
        evaluate(data,extractor=fixture_extractor,corpus_root=tmp_path)
