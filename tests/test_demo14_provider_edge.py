"""DEMO-14: every customer-administration membership check allows only the exact provider edge."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ('0004_prepare_initial_customer_admins.sql', '0004_customer_admin_readback.sql', '0006_customer_lifecycle.sql',
         '0006_customer_lifecycle_readback.sql', '0008_administrator_suspension_recovery_readback.sql')
EDGE = ("NOT coalesce(m.roleid={x} AND m.member=(SELECT oid FROM pg_roles WHERE rolname='postgres')"
        " AND m.grantor=(SELECT oid FROM pg_roles WHERE rolname='supabase_admin')"
        " AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option,false)")


class ProviderEdge(unittest.TestCase):
    def test_each_membership_check_allows_only_the_exact_edge(self):
        for name in FILES:
            sql = (ROOT / 'db/iam_changes' / name).read_text()
            checks = re.findall(r'pg_auth_members[^;]*?false\)', sql, re.S)
            self.assertEqual(len(checks), 1, name)
            x = 'role_entry.oid' if name.startswith('0004_prepare') else 'admin_role::regrole'
            self.assertIn(EDGE.format(x=x), checks[0], name)
            self.assertNotIn('pg_auth_members WHERE member=', sql, name)

    def test_installer_login_check_uses_the_same_rule(self):
        self.assertIn(EDGE.format(x='r.oid'), re.sub(r'"\s*"', '', (ROOT / 'scripts/demo13/customer_admin_install.py').read_text()))


if __name__ == '__main__':
    unittest.main()
