"""The proposed NL-03/13/15 catalogue mapping is internally consistent and bound to the exact files."""
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'demo/noordlicht'
ID = re.compile(r'^[a-z0-9][a-z0-9_.-]{0,63}$')  # 0037 catalogue identifier constraint


class ProposedMapping(unittest.TestCase):
    def test_mapping_matches_manifest_files_and_catalogue_constraints(self):
        proposal = json.loads((ROOT / 'classification-mapping.proposed.json').read_text())
        manifest = {d['document_id']: d for d in json.loads((ROOT / 'manifest.json').read_text())['documents']}
        self.assertTrue(proposal['status'].startswith('proposed'))
        categories = {c['category_id'] for c in proposal['categories']}
        classes = {c['classification_id']: c for c in proposal['classifications']}
        for c in proposal['categories']:
            self.assertRegex(c['category_id'], ID); self.assertTrue(0 < len(c['label'].encode()) <= 160)
        for c in classes.values():
            self.assertRegex(c['classification_id'], ID); self.assertIn(c['category_id'], categories)
            self.assertTrue(0 < len(c['label'].encode()) <= 160); self.assertLessEqual(len(c['description'].encode()), 2048)
        self.assertEqual({m['document_id'] for m in proposal['mappings']}, {'NL-03', 'NL-13', 'NL-15'})
        for m in proposal['mappings']:
            doc = manifest[m['document_id']]
            self.assertEqual(doc['proposed_metadata_template']['primary_classification_id'], 'operator-mapping-required')
            self.assertEqual(m['classification_label'], doc['classification_label'])
            self.assertEqual(m['sha256'], doc['sha256'])
            self.assertEqual(hashlib.sha256((ROOT / doc['path']).read_bytes()).hexdigest(), doc['sha256'])
            self.assertIn(m['primary_classification_id'], classes)
            self.assertNotIn(m['primary_classification_id'], m['additional_classification_ids'])
            self.assertTrue(set(m['additional_classification_ids']) <= set(classes))


if __name__ == '__main__':
    unittest.main()
