import io
import json
import zipfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.archive import build_packet, verify_packet
from app.db import Base, Entity, Source
from app.evidence import capture
from app.forensics import add_financial
from app.official_v2 import _filtered_archive


@pytest.fixture
def db():
    engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def make_db_case(db):
    a = Entity(name='Public Agency', kind='authority')
    b = Entity(name='Research Company', kind='organisation')
    db.add_all([a, b]); db.flush()
    s = capture(db, 'court_document', 'source-document-1',
                'https://eur-lex.europa.eu/legal-content/EN/TXT/',
                b'Court sample evidence: no criminal findings here', 'text/plain')
    add_financial(db, a.id, b.id, '1000.00', 'EUR', 'grant_award',
                  s.id, 'GR-5', 'section 2')
    return a, b, s


def test_packet_includes_raw_source_and_pdf_and_verifies(db):
    a, b, s = make_db_case(db)
    packet = build_packet(db, b.id)
    with zipfile.ZipFile(io.BytesIO(packet)) as z:
        assert z.read(f'evidence/{s.id}.bin') == s.payload
        assert z.read('dossier.pdf').startswith(b'%PDF-')
        assert z.read('dossier.json').startswith(b'{')
        assert 'packet-manifest.json' in z.namelist()
        assert z.read('packet-manifest.json').startswith(b'{')
    checked = verify_packet(packet)
    assert checked['ok'] is True and checked['files_checked'] == 3
    assert checked['subject_id'] == b.id


def test_archive_validation_rejects_tampered_raw_record(db):
    _, b, s = make_db_case(db)
    packet = build_packet(db, b.id)
    files = {}
    with zipfile.ZipFile(io.BytesIO(packet)) as z:
        for name in z.namelist():
            files[name] = z.read(name)
    files[f'evidence/{s.id}.bin'] = b'forged content'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    with pytest.raises(ValueError, match='checksum'):
        verify_packet(buf.getvalue())


def test_packet_refuses_database_modified_bytes(db):
    _, b, s = make_db_case(db)
    s.payload = b'changed after capture'
    db.flush()
    with pytest.raises(ValueError, match='integrity mismatch'):
        build_packet(db, b.id)


def test_xlsx_machine_readable_declaration_filter():
    # Tiny valid OOXML fixture without a third-party spreadsheet writer.
    xml = {'xl/workbook.xml': b'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="Declarations" sheetId="1"/></sheets></workbook>',
           'xl/worksheets/sheet1.xml': b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c t="inlineStr"><is><t>official</t></is></c></row><row r="2"><c t="inlineStr"><is><t>An Example</t></is></c><c t="inlineStr"><is><t>ORGENESIS</t></is></c><c t="inlineStr"><is><t>Medical Director</t></is></c></row></sheetData></worksheet>'}
    wbbytes = io.BytesIO()
    with zipfile.ZipFile(wbbytes, 'w', zipfile.ZIP_DEFLATED) as sheetzip:
        for name, body in xml.items():
            sheetzip.writestr(name, body)
    zipdata = io.BytesIO()
    with zipfile.ZipFile(zipdata, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('commissioner-interests.xlsx', wbbytes.getvalue())
    rows = _filtered_archive(zipdata.getvalue(), 'Orgenesis')
    assert len(rows) == 1
    assert rows[0]['row'] == 2
    assert rows[0]['sheet'] == 'Declarations'
