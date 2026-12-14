"""DEMO-14 A5: one exact provider-object exemption in every relation scan, and nowhere else."""
import re
import unittest
from pathlib import Path

from scripts.demo13.customer_admin_install import PROVIDER_PUBLIC_EXEMPTION as EX

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'db/iam_changes'
EXPECTED = {'0004_customer_admin_readback.sql': 3, '0006_customer_lifecycle.sql': 1,
            '0006_customer_lifecycle_readback.sql': 1, '0008_administrator_suspension_recovery_readback.sql': 1}


class ProviderPublicObjects(unittest.TestCase):
    def test_exemption_is_byte_identical_and_attached_to_every_relation_scan(self):
        for path in sorted(D.glob('*.sql')):
            sql = path.read_text()
            scans = sql.count("c.relkind IN ('r','p','v','m','f')")
            self.assertEqual(sql.count(EX), EXPECTED.get(path.name, 0), path.name)
            self.assertEqual(scans, EXPECTED.get(path.name, 0), path.name)

    def test_exemption_has_no_schema_list_and_keeps_every_condition(self):
        for needed in ("n.nspname !~ '^bri'", "NOT has_schema_privilege(admin_role,n.oid,'USAGE')",
                       "d.deptype='e'", 'aclexplode(c.relacl)', 'aclexplode(a.attacl)'):
            self.assertIn(needed, EX)
        self.assertNotIn("'extensions'", EX)
        self.assertNotRegex(EX, r"nspname\s*(NOT\s+)?IN")

    def test_function_scans_unchanged(self):
        for name in EXPECTED:
            self.assertIn("AND has_schema_privilege(admin_role,n.oid,'USAGE') AND has_function_privilege(admin_role,p.oid,'EXECUTE'))",
                          (D / name).read_text())


if __name__ == '__main__':
    unittest.main()
