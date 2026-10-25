"""Bounded, non-executing OOXML XLSX row reader for machine-readable EU archives.

No spreadsheet calculation, external links, macros or formula evaluation; values
are extracted from document XML only. This is an ingestion parser, not a workbook
editor. Rejects archives that exceed strict row, member and size limits.
"""
import io
import posixpath
import re
import zipfile
from defusedxml import ElementTree as ET

X = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
P = '{http://schemas.openxmlformats.org/package/2006/relationships}'


def search_xlsx(blob: bytes, needle: str, name: str, max_hits: int = 30):
    if len(blob) > 20_000_000:
        return []
    with zipfile.ZipFile(io.BytesIO(blob)) as workbook:
        infos = workbook.infolist()
        if len(infos) > 150 or sum(x.file_size for x in infos) > 80_000_000:
            raise ValueError('XLSX package exceeds import limits')
        entries = set(workbook.namelist())
        def content(path, limit=15_000_000):
            if path not in entries or workbook.getinfo(path).file_size > limit:
                raise ValueError('Missing or oversized XML part')
            return ET.fromstring(workbook.read(path))
        strings = []
        if 'xl/sharedStrings.xml' in entries:
            tree = content('xl/sharedStrings.xml')
            for si in tree.findall(X + 'si'):
                strings.append(''.join(x.text or '' for x in si.iter(X + 't')))
                if len(strings) > 250_000:
                    raise ValueError('Shared string count exceeds cap')
        book = content('xl/workbook.xml')
        relationships = {}
        if 'xl/_rels/workbook.xml.rels' in entries:
            rels = content('xl/_rels/workbook.xml.rels')
            for rel in rels.findall(P + 'Relationship'):
                target = rel.attrib.get('Target','')
                if '://' in target or target.startswith('..'):
                    continue
                resolved = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
                if resolved.startswith('xl/worksheets/'):
                    relationships[rel.attrib['Id']] = resolved
        found = []
        for ix, sheet in enumerate(book.findall('.//' + X + 'sheet')[:25], 1):
            path = relationships.get(sheet.attrib.get(R + 'id',''), f'xl/worksheets/sheet{ix}.xml')
            if path not in entries:
                continue
            rows = content(path, 65_000_000).findall('.//' + X + 'row')
            for row in rows[:200_000]:
                values = []
                for cell in row.findall(X + 'c')[:100]:
                    val = cell.find(X + 'v')
                    text = val.text if val is not None else None
                    if cell.attrib.get('t') == 's' and text is not None:
                        index = int(text)
                        text = strings[index] if 0 <= index < len(strings) else ''
                    elif cell.attrib.get('t') == 'inlineStr':
                        text = ''.join(x.text or '' for x in cell.iter(X + 't'))
                    if text is not None:
                        values.append(str(text)[:500])
                if needle.casefold() in ' '.join(values).casefold():
                    found.append({'file': name, 'sheet': sheet.attrib.get('name', f'Sheet{ix}')[:100],
                                  'row': int(row.attrib.get('r', '0')), 'record': values[:30]})
                    if len(found) >= max_hits:
                        return found
        return found
