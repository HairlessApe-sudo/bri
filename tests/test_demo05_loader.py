"""Deterministic loader safety and HTTP contract tests; no hosted traffic."""
import importlib.util
from pathlib import Path
import unittest
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]

def loader():
    path = ROOT / 'scripts/demo05/load_demo.py'
    assert path.exists(), 'DEMO05 loader implementation is missing'
    spec = importlib.util.spec_from_file_location('demo05_loader', path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class PackTests(unittest.TestCase):
    def test_https_target_and_explicit_bound_approval(self):
        m = loader()
        target = {'project': m.PROJECT, 'environment': 'hosted-development', 'tenant': m.TENANT,
                  'origin': 'https://demo.example.invalid', 'actor': '00000000-0000-4000-8000-000000000001',
                  'nodes': {}, 'classifications': {}}
        approval = m.approval_phrase(target)
        self.assertTrue(approval.startswith('SUBMIT-NOORDLICHT-16:'))
        m.validate_target(target, approval)
        with self.assertRaises(m.Refused):
            m.validate_target(target, '')
        for field, value in [('project', 'other'), ('tenant', 'other'), ('origin', 'http://example.invalid'),
                             ('environment', 'production'), ('environment', 'development'),
                             ('origin', 'https://user:pass@example.invalid'), ('origin', 'https://example.invalid/path')]:
            changed = {**target, field: value}
            with self.assertRaises(m.Refused):
                m.validate_target(changed, m.approval_phrase(changed))
        changed = {**target, 'environment': 'production'}
        with self.assertRaises(m.Refused):
            m.validate_target(changed, approval)

    def test_isolated_adapter_cannot_target_https_deployment(self):
        m = loader()
        target = {'project': m.PROJECT, 'environment': 'hosted-development', 'tenant': m.TENANT,
                  'origin': 'https://demo.example.invalid', 'actor': '00000000-0000-4000-8000-000000000001',
                  'nodes': {}, 'classifications': {}}
        with self.assertRaises(m.Refused):
            m.validate_target(target, m.approval_phrase(target), isolated_test=True)
        target['actor'] = '00000000-0000-0000-0000-000000000000'
        with self.assertRaises(m.Refused):
            m.validate_target(target, m.approval_phrase(target))

    def test_original_pack_is_exactly_sixteen_and_hash_checked(self):
        m = loader()
        pack = m.read_pack(ROOT / 'demo/noordlicht')
        self.assertEqual(len(pack), 16)
        self.assertEqual([d['document_id'] for d, body in pack], [f'NL-{i:02}' for i in range(1, 17)])
        self.assertEqual(sum(d['format'] == 'csv' for d, body in pack), 8)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'pack'
            shutil.copytree(ROOT / 'demo/noordlicht', path)
            (path / 'documents/nl-01.csv').write_bytes(b'changed')
            with self.assertRaisesRegex(m.Refused, 'original'):
                m.read_pack(path)

    def test_cli_has_no_credential_arguments_and_offline_approval_requires_private_mapping(self):
        import subprocess
        import sys
        import os
        import json
        m = loader()
        env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src')}
        command = [sys.executable, str(ROOT / 'scripts/demo05/load_demo.py')]
        help_result = subprocess.run(command + ['--help'], capture_output=True, text=True, env=env)
        self.assertEqual(help_result.returncode, 0)
        self.assertIn('--print-approval', help_result.stdout)
        self.assertNotIn('--token', help_result.stdout)
        self.assertNotIn('--password', help_result.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            mapping = Path(tmp) / 'mapping.json'
            target = {'project': m.PROJECT, 'environment': 'hosted-development', 'tenant': m.TENANT,
                      'origin': 'https://demo.example.invalid', 'actor': '00000000-0000-4000-8000-000000000001',
                      'nodes': {}, 'classifications': {}}
            mapping.write_text(json.dumps(target))
            mapping.chmod(0o600)
            result = subprocess.run(command + ['--mapping', str(mapping), '--print-approval'],
                                    capture_output=True, text=True, env=env)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), m.approval_phrase(target))
            mapping.chmod(0o644)
            result = subprocess.run(command + ['--mapping', str(mapping), '--print-approval'],
                                    capture_output=True, text=True, env=env)
            self.assertNotEqual(result.returncode, 0)
