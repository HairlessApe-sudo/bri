"""One-shot local processing command stays off unless trusted config opts in."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / 'scripts/demo04/processing_once.py'


class ProcessingCommandGateTests(unittest.TestCase):
    def run_command(self, **updates):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(('PG', 'BRI_DEMO04_', 'BRI_AUTH_', 'BRI_ENVIRONMENT'))}
        env.update(updates)
        return subprocess.run([sys.executable, str(ENTRY)], env=env, capture_output=True, text=True, timeout=10)

    def test_default_off_before_opening_storage_or_database(self):
        self.assertTrue(ENTRY.is_file(), 'Missing private processing command')
        result = self.run_command()
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout), {'status': 'disabled'})
        self.assertEqual(result.stderr, '')

    def test_native_aggregate_registers_new_private_postgres_modules(self):
        import ast
        tree = ast.parse((ROOT / 'scripts/db/verify_disposable.py').read_text())
        assignment = next(node for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == 'NATIVE' for target in node.targets))
        native = ast.literal_eval(assignment.value)
        self.assertIn('test_demo04_processing_postgres', native)
        self.assertIn('test_demo04_migration_compatibility_postgres', native)

    def test_hosted_configuration_cannot_enable_local_command(self):
        self.assertTrue(ENTRY.is_file(), 'Missing private processing command')
        result = self.run_command(BRI_DEMO04_LOCAL_PROCESSING_ENABLED='true', BRI_ENVIRONMENT='hosted-development')
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout), {'status': 'disabled'})


if __name__ == '__main__':
    unittest.main()
