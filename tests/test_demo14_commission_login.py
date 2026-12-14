"""DEMO-14 A3 regression: the committed-login marker must be detected after psql's COMMIT prompt.

psql -f prints a \\prompt text to stdout without a newline, so the old marker landed on the prompt line
("...rolls back): ROLE COMMITTED") and the exact-line check reported a rollback after a real commit.
Runs the login SQL from commission.sh against a disposable PostgreSQL whose bootstrap superuser is
supabase_admin and whose postgres role is a non-superuser CREATEROLE (the hosted provider model).
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'scripts/demo14/commission.sh').read_text()
BIN = Path(os.environ.get('BRI_TEST_PG_BIN', '/usr/lib/postgresql/16/bin'))
OLD_LOG_LINE = 'Type COMMIT to keep the role (anything else rolls back): ROLE COMMITTED'


def login_sql():
    sql = re.search(r"cat > \"\$STATE/login.sql\" <<'SQL'\n(.*?)\nSQL\n", SCRIPT, re.S).group(1)
    # \password needs a terminal; the test sets no password (role creation and readback are unchanged).
    return sql.replace('\\password bri_customer_admin_api', 'ALTER ROLE bri_customer_admin_api PASSWORD NULL;')


def readback_sql():
    return re.search(r"-c 'BEGIN TRANSACTION READ ONLY' -c \"\n(.*?)\" \\\n", SCRIPT, re.S).group(1)


@unittest.skipUnless((BIN / 'initdb').exists() and shutil.which('runuser'), 'PostgreSQL binaries required')
class LoginOutcome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); shutil.chown(self.tmp, 'postgres')
        run = lambda *a: subprocess.run(['runuser', '-u', 'postgres', '--', *a], check=True, capture_output=True)
        run(str(BIN / 'initdb'), '-D', f'{self.tmp}/d', '-U', 'supabase_admin', '-A', 'trust')
        run(str(BIN / 'pg_ctl'), '-D', f'{self.tmp}/d', '-l', f'{self.tmp}/log', '-o', f"-k {self.tmp} -c listen_addresses=''", '-w', 'start')
        self.addCleanup(lambda: run(str(BIN / 'pg_ctl'), '-D', f'{self.tmp}/d', '-m', 'immediate', '-w', 'stop'))
        self.psql('supabase_admin', '-c', 'CREATE ROLE postgres LOGIN CREATEROLE NOSUPERUSER')
        self.sql = Path(self.tmp) / 'login.sql'; self.sql.write_text(login_sql())

    def psql(self, user, *args, stdin=''):
        return subprocess.run([str(BIN / 'psql'), '-h', self.tmp, '-U', user, '-d', 'postgres', '-X', *args],
                              input=stdin, capture_output=True, text=True)

    def readback(self):
        out = self.psql('postgres', '-q', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '-c', 'BEGIN TRANSACTION READ ONLY',
                        '-c', readback_sql(), '-c', 'ROLLBACK')
        return out.stdout.strip()

    def test_commit_marker_is_on_its_own_line_and_readback_matches(self):
        self.assertEqual(self.readback(), 'f|f|f')
        out = self.psql('postgres', '-q', '-f', str(self.sql), stdin='COMMIT\n')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('BRI_LOGIN_OUTCOME=COMMITTED', out.stdout.splitlines())       # grep -qx equivalent
        self.assertTrue(any(l.startswith('Type COMMIT') for l in out.stdout.splitlines()))
        self.assertEqual(self.readback(), 't|t|t')

    def test_anything_else_rolls_back_and_nothing_persists(self):
        out = self.psql('postgres', '-q', '-f', str(self.sql), stdin='no\n')
        self.assertIn('BRI_LOGIN_OUTCOME=ROLLED_BACK', out.stdout.splitlines())
        self.assertNotIn('BRI_LOGIN_OUTCOME=COMMITTED', out.stdout)
        self.assertEqual(self.readback(), 'f|f|f')

    def test_extra_membership_fails_the_readback(self):
        self.psql('postgres', '-q', '-f', str(self.sql), stdin='COMMIT\n')
        self.psql('supabase_admin', '-c', 'CREATE ROLE extra NOLOGIN; GRANT extra TO bri_customer_admin_api')
        self.assertEqual(self.readback(), 't|t|f')


class ReconcileEvidence(unittest.TestCase):
    PATTERN = re.compile(r'(^|: )(ROLE COMMITTED|BRI_LOGIN_OUTCOME=COMMITTED)$')

    def test_the_exact_A3_log_line_is_recognised_as_a_commit(self):
        self.assertIn("grep -qE '(^|: )(ROLE COMMITTED|BRI_LOGIN_OUTCOME=COMMITTED)$'", SCRIPT)
        self.assertTrue(self.PATTERN.search(OLD_LOG_LINE))
        self.assertTrue(self.PATTERN.search('BRI_LOGIN_OUTCOME=COMMITTED'))

    def test_rollbacks_are_not_recognised(self):
        for line in ('ROLE NOT CREATED (rolled back)', 'BRI_LOGIN_OUTCOME=ROLLED_BACK',
                     'Type COMMIT to keep the role (anything else rolls back): ROLE NOT CREATED (rolled back)'):
            self.assertFalse(self.PATTERN.search(line), line)

    def test_reconcile_is_read_only_and_requires_database_evidence(self):
        block = SCRIPT[SCRIPT.index('reconcile-login)\n'):SCRIPT.index('preflight)\n  need login')]
        self.assertNotRegex(block, r'(?i)\b(CREATE|ALTER|DROP|GRANT|REVOKE)\b')
        self.assertIn("[ \"$readback\" = 't|t|t' ]", block)
        self.assertIn('need baseline', block)


if __name__ == '__main__':
    unittest.main()
