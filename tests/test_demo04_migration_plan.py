"""Offline exact-ledger planning never authorizes or connects to a database."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MigrationPlanTests(unittest.TestCase):
    def test_exact_baseline_produces_ordered_pending_lane_but_no_hosted_enablement(self):
        path = ROOT / 'scripts/demo04/migration_plan.py'
        self.assertTrue(path.is_file(), 'Missing fail-closed migration planner')
        spec = importlib.util.spec_from_file_location('demo04_plan', path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.mod = mod
        manifest = mod.load_manifest(ROOT / 'architecture/demo04-migration-manifest.json')
        ledger = [{"version": row['version'], "checksum": row['sha256']} for row in manifest['baseline']]
        plan = mod.plan_ledger(manifest, ledger)
        self.assertEqual(plan['pending'], [row['version'] for row in manifest['prerequisites'] + manifest['lane']])
        self.assertFalse(plan['hosted_apply_authorized'])
        self.assertIn('am7-prefix-incompatible', plan['blockers'])

    def test_partial_prefix_resumes_only_exact_next_file(self):
        self.test_exact_baseline_produces_ordered_pending_lane_but_no_hosted_enablement()
        manifest = self.mod.load_manifest(ROOT / 'architecture/demo04-migration-manifest.json')
        ledger = [{'version': row['version'], 'checksum': row['sha256']}
                  for row in manifest['baseline'] + manifest['prerequisites'] + manifest['lane'][:2]]
        plan = self.mod.plan_ledger(manifest, ledger)
        self.assertEqual(plan['completed_lane'], [row['version'] for row in manifest['lane'][:2]])
        self.assertEqual(plan['pending'][0], '0032_csv_reporting_reader')
        self.assertFalse(plan['hosted_apply_authorized'])

    def test_drift_missing_unknown_duplicate_and_hole_are_rejected(self):
        self.test_exact_baseline_produces_ordered_pending_lane_but_no_hosted_enablement()
        manifest = self.mod.load_manifest(ROOT / 'architecture/demo04-migration-manifest.json')
        ledger = [{'version': row['version'], 'checksum': row['sha256']} for row in manifest['baseline']]
        variants = [ledger[:-1], ledger + [ledger[0]], ledger + [{'version': '0041_forbidden', 'checksum': '0' * 64}],
                    [dict(row, checksum='0' * 64) if i == 0 else row for i, row in enumerate(ledger)],
                    ledger + [{'version': manifest['lane'][1]['version'], 'checksum': manifest['lane'][1]['sha256']}]]
        for variant in variants:
            with self.subTest(ledger_size=len(variant)), self.assertRaises(ValueError):
                self.mod.plan_ledger(manifest, variant)

    def test_source_verification_requires_exact_bytes_and_supplemental_reference(self):
        import tempfile
        self.test_exact_baseline_produces_ordered_pending_lane_but_no_hosted_enablement()
        manifest = self.mod.load_manifest(ROOT / 'architecture/demo04-migration-manifest.json')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                self.mod.verify_sources(manifest, ROOT, Path(tmp))
        tiny = {'baseline': [], 'lane': [manifest['lane'][0]]}
        self.mod.verify_sources(tiny, ROOT, ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / manifest['lane'][0]['path']
            p.parent.mkdir(parents=True)
            p.write_text('-- checksum drift')
            with self.assertRaises(ValueError):
                self.mod.verify_sources(tiny, Path(tmp), ROOT)


if __name__ == '__main__':
    unittest.main()
