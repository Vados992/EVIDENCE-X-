import io
import json
import zipfile

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, Entity, Source, RegistryIdentifier, MatchReview, Claim, ClaimSource
from app.evidence import capture, verify_audit
from app import official_v2 as official
from app.forensics import (add_financial, financial_paths, forensic_dossier, dossier_pdf,
                           normalized_name, suggest_matches, decide_match, claim_assessment)


@pytest.fixture
def db():
    engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as sess:
        yield sess


def source(db, ident='test'):
    return capture(db, 'eu_document', ident, 'https://eur-lex.europa.eu/eli/reg/test', b'Fixture primary document', 'text/plain')


def mock(response_bytes, expected_path=None, type='application/json'):
    def handler(req):
        assert req.url.scheme == 'https'
        if expected_path:
            assert req.url.path == expected_path
        return httpx.Response(200, content=response_bytes, headers={'Content-Type': type})
    return httpx.MockTransport(handler)


def zip_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for key, value in files.items():
            z.writestr(key, value)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_fr_registry_exact_and_idempotent(db):
    payload = json.dumps({'results': [{'siren': '356000000', 'nom_raison_sociale': 'LA POSTE'}]}).encode()
    transport = mock(payload, '/search')
    result = await official.france_company(db, '356000000', transport)
    repeat = await official.france_company(db, '356000000', transport)
    assert result['entity_id'] == repeat['entity_id']
    assert db.query(Entity).count() == 1
    assert db.query(RegistryIdentifier).one().namespace == 'SIREN'
    assert verify_audit(db)['ok']


@pytest.mark.asyncio
async def test_fr_no_exact_match_never_silently_creates_entity(db):
    with pytest.raises(official.UpstreamError):
        await official.france_company(db, '356000000', mock(b'{"results":[{"siren":"111111111"}]}'))
    assert db.query(Entity).count() == 0


@pytest.mark.asyncio
async def test_uk_registry_requires_key(db):
    with pytest.raises(ValueError, match='COMPANIES_HOUSE_API_KEY'):
        await official.uk_company(db, '12345678', api_key=None)
    payload = b'{"company_number":"12345678","company_name":"Example Ltd"}'
    data = await official.uk_company(db, '12345678', mock(payload), api_key='fixture-key')
    assert data['name'] == 'Example Ltd'
    assert db.query(RegistryIdentifier).one().country == 'GB'


@pytest.mark.asyncio
async def test_ft_search_and_pic_source_bytes_captured(db):
    calls = []
    def handler(request):
        calls.append(request)
        if request.url.path.endswith('/search'):
            assert request.method == 'POST'
            assert 'apiKey=SEDIA' in str(request.url)
            assert 'query=' in request.content.decode()
        else:
            assert request.url.path.endswith('/999991722')
        return httpx.Response(200, json={'results': [{'id': 1}]})
    t = httpx.MockTransport(handler)
    f = await official.funding_tenders_search(db, 'Pfizer', t)
    p = await official.funding_tenders_pic(db, '999991722', t)
    assert f['response_keys'] == ['results']
    assert p['pic'] == '999991722'
    assert db.query(Source).count() == 2
    assert all(s.sha256 for s in db.query(Source).all())
    assert verify_audit(db)['ok']


@pytest.mark.asyncio
async def test_eurlex_case_celex_validation_and_capture(db):
    with pytest.raises(ValueError):
        await official.eurlex_case(db, 'bad')
    value = b'<html><title>CELEX 62023TJ0036</title></html>'
    data = await official.eurlex_case(db, '62023TJ0036', transport=mock(value))
    assert data['sha256'] == db.get(Source, data['source_id']).sha256
    assert data['state'] == 'primary_document_captured_not_legal_conclusion'


@pytest.mark.asyncio
async def test_cordis_archive_csv_bounded_search(db):
    contents = zip_bytes({'project.csv': 'id,title\n101,Not relevant\n102,ORGENESIS immunology study\n',
                          'organization.csv': 'projectID,name,ecContribution\n102,Orgenesis Germany,2000\n'})
    obj = await official.cordis_search(db, 'Orgenesis', mock(contents))
    assert len(obj['matches']) == 2
    assert obj['sha256'] == db.get(Source, obj['source_id']).sha256
    assert obj['matches'][1]['record']['ecContribution'] == '2000'


@pytest.mark.asyncio
async def test_declarations_zip_search_and_zip_slip_rejected(db):
    contents = zip_bytes({'declarations.csv': 'official,company\nExample,Orgenesis\n'})
    out = await official.declarations_search(db, 'Orgenesis', mock(contents))
    assert len(out['matches']) == 1
    with pytest.raises(ValueError, match='path'):
        official._filtered_archive(zip_bytes({'../etc/passwd': 'data'}), 'data')
    with pytest.raises(official.UpstreamError):
        official._filtered_archive(b'NOT A ZIP', 'Orgenesis')


def test_match_queue_requires_review_and_distinct_origin(db):
    a, b = Entity(name='Test Corporation SA', country='FR', kind='organisation'), Entity(name='Test Corporation S.A.', country='FR', kind='organisation')
    db.add_all([a, b]); db.flush()
    suggestions = suggest_matches(db, a.id)
    assert len(suggestions) == 1
    ident = suggestions[0]['match_id']
    assert db.get(MatchReview, ident).state == 'pending'
    with pytest.raises(ValueError, match='evidence source'):
        decide_match(db, ident, 'same_legal_entity', None, 'Name alone appears nearly identical')
    src = source(db)
    out = decide_match(db, ident, 'same_legal_entity', src.id, 'Official registry identifies same SIREN registration')
    assert out['state'] == 'accepted'
    assert db.query(Entity).count() == 2  # never destructive auto merge
    assert verify_audit(db)['ok']


def test_financial_trails_do_not_conflate_awards_and_payments(db):
    a = Entity(name='Funding body', kind='authority')
    b = Entity(name='Prime contractor', kind='organisation')
    c = Entity(name='Subcontractor', kind='organisation')
    db.add_all([a, b, c]); db.flush()
    src = source(db)
    award = add_financial(db, a.id, b.id, '1000000.50', 'EUR', 'procurement_award', src.id, 'AWARD-01', 'Annex 1')
    payment = add_financial(db, b.id, c.id, '3000', 'EUR', 'actual_payment', src.id, 'INVOICE-9', 'p.7')
    assert add_financial(db, a.id, b.id, '1000000.50', 'EUR', 'procurement_award', src.id, 'AWARD-01', 'Annex 1').id == award.id
    paths = financial_paths(db, a.id, c.id)
    assert len(paths) == 1 and paths[0]['cash_transfers_only'] is False
    assert 'Consecutive records' in paths[0]['warning']
    with pytest.raises(ValueError):
        add_financial(db, a.id, b.id, '-1', 'EUR', 'actual_payment', src.id, 'X', 'p.1')
    with pytest.raises(ValueError):
        add_financial(db, a.id, b.id, '1.345', 'EUR', 'actual_payment', src.id, 'X2', 'p.1')
    assert financial_paths(db, c.id, a.id) == []  # directed, not symmetric


def test_claim_source_consistency_and_printable_dossier(db):
    e = Entity(name='Example entity', kind='organisation')
    db.add(e); db.flush()
    s1 = source(db, 'support')
    s2 = capture(db, 'court_document', 'contradiction', 'https://eur-lex.europa.eu/eli/reg/test', b'Contrary fixture', 'text/plain')
    c = Claim(text='Some disputed financial or political connection', subject_id=e.id)
    db.add(c); db.flush()
    db.add_all([ClaimSource(claim_id=c.id, source_id=s1.id, stance='supports', locator='p.3'),
                ClaimSource(claim_id=c.id, source_id=s2.id, stance='contradicts', locator='p.8')]); db.flush()
    assessment = claim_assessment(db, c.id)
    assert assessment['assessment'] == 'contested'
    document = forensic_dossier(db, e.id)
    assert document['snapshot_sha256'] and all(s['integrity_ok'] for s in document['sources'])
    output = dossier_pdf(document)
    assert output.startswith(b'%PDF-') and len(output) > 2500


def test_no_ssrf_by_national_connector():
    from app.evidence import validate_url
    with pytest.raises(ValueError):
        validate_url('https://recherche-entreprises.api.gouv.fr.evil.test/search')


def test_financial_record_review_is_auditable_non_destructive(db):
    from app.forensics import review_financial_record
    a = Entity(name='A', kind='authority')
    b = Entity(name='B', kind='organisation')
    db.add_all([a, b]); db.flush()
    src = source(db)
    rec = add_financial(db, a.id, b.id, '50', 'EUR', 'budget_allocation', src.id, 'R1', 'sec.5')
    with pytest.raises(ValueError, match='25'):
        review_financial_record(db, rec.id, 'reviewed', 'ok')
    updated = review_financial_record(db, rec.id, 'disputed', 'Source is unclear about transaction classification')
    assert updated['state'] == 'disputed'
    with pytest.raises(ValueError, match='already finalised'):
        review_financial_record(db, rec.id, 'reviewed', 'Another reviewer would like to override original review')
    assert verify_audit(db)['ok']
