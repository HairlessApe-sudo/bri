import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'demo/noordlicht'

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f'{name}.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class DocumentPackTests(unittest.TestCase):
    def test_actual_ingestion_parsers_and_manifest(self):
        report = load('validate_pack').validate()
        self.assertEqual(report['parser_passed'], 16)
        self.assertEqual(report['formats'], {'csv': 8, 'xlsx': 8})

    def test_reproducible_artifacts_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            load('generate_pack').build(target)
            expected = json.loads((ROOT / 'manifest.json').read_text())
            self.assertEqual(json.loads((target / 'manifest.json').read_text()), expected)
            for doc in expected['documents']:
                self.assertEqual((target / doc['path']).read_bytes(), (ROOT / doc['path']).read_bytes())

    def test_missing_document_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            load('generate_pack').build(target)
            (target / 'documents/nl-01.csv').unlink()
            with self.assertRaises(AssertionError):
                load('validate_pack').validate(target)
