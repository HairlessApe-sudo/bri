"""Offline validation via actual bounded CSV and isolated strict XLSX extractors."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from bri.ingestion.csv_intake import extract_bounded_csv
from bri.ingestion.xlsx_strict import extract_xlsx_strict
from bri.knowledge.metadata import parse_proposed_metadata

ROOT = Path(__file__).resolve().parent

def validate(root=ROOT):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_text())
    docs = manifest['documents']
    ids = {d['document_id'] for d in docs}
    assert len(docs) == len(ids) == len({d['sha256'] for d in docs}) == 16
    assert Counter(d['format'] for d in docs) == {'csv': 8, 'xlsx': 8}
    assert {p.relative_to(root).as_posix() for p in (root / 'documents').iterdir()} == {d['path'] for d in docs}
    fixture = json.loads((ROOT.parents[1] / 'tests/fixtures/synthetic_municipalities.json').read_text())
    units = {n['node_id'] for n in fixture['tenants'][0]['org_nodes']}
    report = []
    for doc in docs:
        raw = (root / doc['path']).read_bytes()
        assert len(raw) == doc['bytes'] < 50000
        assert hashlib.sha256(raw).hexdigest() == doc['sha256']
        assert doc['responsible_unit'] in units
        parse_proposed_metadata(doc['proposed_metadata_template'])  # shape only; NOT catalogue admission
        if doc['format'] == 'csv':
            result = extract_bounded_csv(raw)
            data = json.loads(result.text)
            headers, rows = data['headers'], data['rows']
            extracted = result.text.encode()
            location = {'physical_lines': [result.header_line_range[0], result.source_line_ranges[-1][1]]}
        else:
            result = extract_xlsx_strict(raw)
            data = json.loads(result.canonical_bytes)
            cells = [[c[1] for c in row] for row in data['rows']]
            headers, rows = cells[0], cells[1:]
            extracted = result.canonical_bytes
            location = {'worksheet': result.evidence.worksheet_title, 'range': result.evidence.worksheet_range}
        assert len(rows) >= 3 and len(headers) == 8
        for row in rows:
            assert row[0] == doc['document_id'] and len(row[2]) > 80
            assert set(row[3].split(';')) <= ids
            assert row[4] == doc['responsible_unit']
        report.append({'document_id': doc['document_id'], 'parser': 'extract_bounded_csv' if doc['format'] == 'csv' else 'extract_xlsx_strict', 'status': 'passed', 'rows': len(rows), 'extracted_bytes': len(extracted), 'extracted_sha256': hashlib.sha256(extracted).hexdigest(), **location})
    return {'documents': len(docs), 'formats': dict(Counter(d['format'] for d in docs)), 'parser_passed': len(report), 'catalogue_admission': 'not_checked_operator_mapping_required', 'hosted_ingestion': 'not_attempted', 'results': report}

if __name__ == '__main__':
    report = validate()
    (ROOT / 'validation-report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'results'}))
