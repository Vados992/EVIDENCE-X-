import io
import json
import zipfile

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db import Base, Entity, FinancialRecord, RegistryIdentifier, Source
from app.evidence import capture, verify_audit
from app.lineage_v6 import (normalize_identifier, normalize_identifiers,
    register_participation, beneficiary_candidates, review_beneficiary,
    propose_payment_link, review_payment_link, trace_documented_payments,
    beneficiary_dossier)
from app.courts_v6 import capture_court_document, verify_court_identity, download_court_pdf
from app.import_v6 import extract_cordis_beneficiaries
from app.connectors import UpstreamError

@pytest.fixture
def db():
    engine=create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def official(db, external_id='fixture'):
    # Synthetic fixture models an already-captured source, not a genuine record.
    s=capture(db,'eu_document',external_id,'https://op.europa.eu/resource/fixture',
              f'SYNTHETIC TEST {external_id}'.encode(),'text/plain')
    return s


def test_namespaced_exact_ids_and_checksum():
    assert normalize_identifier('pic',' 999991722 ') == ('PIC','999991722','ZZ')
    assert normalize_identifier('NIPC','509000000','PT') == ('NIPC','509000000','PT')
    with pytest.raises(ValueError,match='country'):normalize_identifier('VAT','1234567')
    with pytest.raises(ValueError):normalize_identifier('PIC','12345678')
    with pytest.raises(ValueError,match='checksum'):normalize_identifier('LEI','00000000000000000000')
    assert normalize_identifiers({'PIC':'999991722','VAT':'PT509000000'},'PT')[0]['scope'] in {'PT','ZZ'}


def test_participation_exact_id_candidate_requires_human_review(db):
    s=official(db)
    e=Entity(name='University Alpha',kind='organisation',country='PT');db.add(e);db.flush()
    db.add(RegistryIdentifier(entity_id=e.id,namespace='PIC',value='999991722',country='PT',source_id=s.id));db.flush()
    rec=register_participation(db,project_ref='101000001',participant_name='UNIVERSITY ALPHA',
             source_id=s.id,source_locator='organization.csv#2',country='PT',
             role='participant',identifiers={'PIC':'999991722'},
             funding_kind='ec_contribution',amount='10000.00',currency='EUR')
    assert rec.canonical_entity_id is None
    assert len(beneficiary_candidates(db,rec.id)) == 1
    dossier=beneficiary_dossier(db,'101000001')
    assert dossier['participants'][0]['amount']=='10000.00'
    assert dossier['participants'][0]['match_state']=='unresolved'
    assert dossier['status']=='recorded_source_assertions_not_payments'
    with pytest.raises(ValueError,match='candidate'):
        review_beneficiary(db,rec.id,'fake','accept','Exact official identifier is supported by source.','reviewer')
    review_beneficiary(db,rec.id,e.id,'accept',
         'The underlying registry PIC corresponds to the legal entity at the registered jurisdiction.','reviewer')
    assert beneficiary_dossier(db,'101000001')['participants'][0]['entity_id']==e.id
    assert verify_audit(db)['ok']


def test_conflicting_same_locator_and_funding_mislabel(db):
    s=official(db)
    kwargs=dict(project_ref='10',participant_name='A Corp',source_id=s.id,
                source_locator='organization.csv#2',country='FR',identifiers={'PIC':'999991722'})
    item=register_participation(db,**kwargs)
    assert register_participation(db,**kwargs).id==item.id
    with pytest.raises(ValueError,match='Conflicting'):
        register_participation(db,**{**kwargs,'participant_name':'B Corp'})
    with pytest.raises(ValueError,match='Unsupported funding instrument'):
        register_participation(db,**{**kwargs,'source_locator':'organization.csv#3','funding_kind':'actual_payment',
                                           'amount':'100','currency':'EUR'})


def _payment(db,source,a,b,amount,ref,inst='actual_payment',day='2026-01-01',review='reviewed'):
    rec=FinancialRecord(from_id=a.id,to_id=b.id,amount=amount,currency='EUR',instrument=inst,
                        source_id=source.id,source_locator='page#3',reference=ref,effective_date=day,
                        review_state=review)
    db.add(rec);db.flush();return rec


def test_cash_chain_requires_per_hop_documentary_review(db):
    s=official(db)
    a,b,c=[Entity(name=n,kind='organisation') for n in ['A','B','C']]
    db.add_all((a,b,c));db.flush()
    ab=_payment(db,s,a,b,'100','cash-1')
    bc=_payment(db,s,b,c,'75','cash-2',day='2026-01-02')
    assert trace_documented_payments(db,a.id,c.id)['status']=='NO_DOCUMENTED_PAYMENT_CONTINUITY'
    link=propose_payment_link(db,ab.id,bc.id,s.id,'page#12','corroborated-cash-reference')
    assert trace_documented_payments(db,a.id,c.id)['paths']==[]
    review_payment_link(db,link.id,'support',
          'The authentic receipts were checked together and a trace reference links the two payment records.','reviewer')
    report=trace_documented_payments(db,a.id,c.id)
    assert report['status']=='documented_path_found'
    assert len(report['paths'][0]['continuity_evidence'])==1
    assert len(report['paths'][0]['source_sha256'])==1
    assert report['paths'][0]['payment_records'][0]['amount']=='100.00'
    assert verify_audit(db)['ok']


def test_no_grants_fx_or_unreviewed_payments_are_continuity(db):
    s=official(db)
    a,b,c=[Entity(name=n,kind='organisation') for n in ['A','B','C']]
    db.add_all([a,b,c]);db.flush()
    first=_payment(db,s,a,b,'100','award',inst='grant_award')
    second=_payment(db,s,b,c,'90','cash')
    with pytest.raises(ValueError,match='actual payments'):
        propose_payment_link(db,first.id,second.id,s.id,'page#3','reference-1234')
    first.instrument='actual_payment';first.currency='USD'
    with pytest.raises(ValueError,match='cross-currency'):
        propose_payment_link(db,first.id,second.id,s.id,'page#3','reference-1234')
    first.currency='EUR';first.effective_date='2026-06-01';second.effective_date='2026-02-01'
    with pytest.raises(ValueError,match='chronology'):
        propose_payment_link(db,first.id,second.id,s.id,'page#3','reference-1234')


def test_cordis_official_zip_exact_project_id(db):
    buff=io.BytesIO()
    with zipfile.ZipFile(buff,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('project.csv','id;title\n101000001;Project One\n101000002;Other Project\n')
        z.writestr('organization.csv',
          'projectID;name;pic;country;role;ecContribution\n'
          '101000001;Alpha Research;999991722;PT;participant;123456.78\n'
          '101000002;Other Corp;999991711;FR;participant;1000\n')
    src=capture(db,'cordis_bulk_horizon_v5','horizon:monthly-export',
             'https://cordis.europa.eu/data/cordis-HORIZONprojects-csv.zip',buff.getvalue(),'application/zip')
    res=extract_cordis_beneficiaries(db,src.id,'101000001')
    assert res['record_count']==1
    assert res['participants'][0]['contribution']=='123456.78'
    assert beneficiary_dossier(db,'101000002')['participants']==[]

@pytest.mark.asyncio
async def test_guarded_court_original_and_review(db):
    pdf=b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n'
    def reply(request):
        if request.url.host=='publications.europa.eu':
            return httpx.Response(302,headers={'location':'https://op.europa.eu/resource/case.pdf'})
        return httpx.Response(200,headers={'content-type':'application/pdf'},content=pdf)
    transport=httpx.MockTransport(reply)
    r=await capture_court_document(db,'62023TJ0036','en',
           'https://publications.europa.eu/resource/celex/62023TJ0036',transport=transport)
    assert r['status']=='awaiting_human_verification'
    assert db.get(Source,r['source_id']).payload==pdf
    reviewed=verify_court_identity(db,r['document_id'],'confirmed','reviewer',
          'Document identifier was independently checked against the official CELEX metadata and exact source URL.')
    assert reviewed['review_state']=='identity_reviewed_confirmed'
    assert verify_audit(db)['ok']

@pytest.mark.asyncio
async def test_court_blocked_does_not_capture(db):
    def blocked(_):return httpx.Response(200,headers={'content-type':'text/html'},content=b'<html>Captcha</html>')
    with pytest.raises(UpstreamError):
        await capture_court_document(db,'62023TJ0036','en',
                'https://publications.europa.eu/resource/celex/62023TJ0036',transport=httpx.MockTransport(blocked))
    assert db.query(Source).count()==0

@pytest.mark.asyncio
async def test_offdomain_redirect_rejected(db):
    def redirect(_):return httpx.Response(302,headers={'location':'https://evil.example.com/case.pdf'})
    with pytest.raises(UpstreamError,match='outside trusted'):
        await capture_court_document(db,'62023TJ0036','en',
                'https://publications.europa.eu/resource/celex/62023TJ0036',transport=httpx.MockTransport(redirect))

@pytest.mark.asyncio
async def test_celex_automatic_resolution_metadata_only_does_not_invent_pdf(db):
    from app.courts_v6 import resolve_official_court_celex, CourtDocument
    def handler(request):
        return httpx.Response(200,json={'results':{'bindings': []}},headers={'content-type':'application/sparql-results+json'})
    result=await resolve_official_court_celex(db,'62023TJ0036',transport=httpx.MockTransport(handler))
    assert result['status']=='metadata_only_no_official_pdf'
    assert db.query(CourtDocument).count()==0
    assert db.query(Source).count()==1

@pytest.mark.asyncio
async def test_celex_automatic_resolution_complete_official_candidate(db):
    from app.courts_v6 import resolve_official_court_celex, CourtDocument
    pdf=b'%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n'
    def handler(request):
        if request.url.path.endswith('/sparql'):
            return httpx.Response(200, json={'results': {'bindings': [{'item':{'value':
                'http://publications.europa.eu/resource/cellar/example123'},
                'format':{'value':'application/pdf'}}]}},
                headers={'content-type':'application/sparql-results+json'})
        return httpx.Response(200,content=pdf,headers={'content-type':'application/pdf'})
    result=await resolve_official_court_celex(db,'62023TJ0036',transport=httpx.MockTransport(handler))
    assert result['status']=='pdf_captured_pending_identity_review'
    assert db.query(CourtDocument).count()==1
    assert db.get(Source,result['source_id']).payload==pdf
    assert verify_audit(db)['ok']

def test_integrity_mismatch_never_reports_verified_financial_path(db):
    s=official(db)
    a,b=[Entity(name=n,kind='organisation') for n in ['Origin','Recipient']]
    db.add_all([a,b]);db.flush()
    payment=_payment(db,s,a,b,'250','payment-1')
    assert trace_documented_payments(db,a.id,b.id)['status']=='documented_path_found'
    s.payload=b'ALTERED EVIDENCE, NOT THE CUSTODIED ORIGINAL'
    out=trace_documented_payments(db,a.id,b.id)
    assert out['status']=='SOURCE_INTEGRITY_FAILURE'
    assert out['paths'][0]['status']=='integrity_failure'


def test_german_register_ids_must_include_local_court_scope():
    with pytest.raises(ValueError,match='court'):
        normalize_identifier('HRB','HRB12345','DE')
    assert normalize_identifier('HRB','BerlinCharlottenburg/HRB12345','DE')[2]=='DE'
