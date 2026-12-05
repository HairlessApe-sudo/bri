"""Keep new private SQL suites out of the core database connection adapter."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    'test_demo05_hosted_postgres', 'test_demo05_hosted_xlsx',
    'test_demo05_hosted_worker', 'test_demo05_hosted_storage',
    'test_demo05_hosted_metadata', 'test_demo05_operations_postgres',
    'test_demo05_journey_postgres',
}

class PrivateSuiteRegistration(unittest.TestCase):
    def test_changed_private_suites_have_explicit_native_optin(self):
        module = ast.parse((ROOT / 'scripts/db/verify_disposable.py').read_text())
        value = next(node.value for node in module.body if isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == 'NATIVE' for target in node.targets))
        names = ast.literal_eval(value)
        self.assertFalse(REQUIRED - names, sorted(REQUIRED - names))
        self.assertFalse(any('a19_3' in name or 'am15' in name for name in names))

if __name__ == '__main__':
    unittest.main()
