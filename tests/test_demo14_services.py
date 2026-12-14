"""DEMO-14 service discovery/configuration: exact migrator identity, no secrets in output."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from scripts.demo14 import services as S

REF = 'bwqdyibvuecgthtatrtv'
POOL = 'aws-1-eu-west-1.pooler.supabase.com'
DIRECT = f'db.{REF}.supabase.co'
SECRET = 'p:a\\ss w0rd-SECRET'


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ca = self.dir / 'ca.crt'; self.ca.write_text('ca'); os.chmod(self.ca, 0o600)
        self.passfile = self.dir / 'pgpass'; self.passfile.write_text(f'{POOL}:5432:postgres:postgres.{REF}:ownerpw\n')
        os.chmod(self.passfile, 0o600)
        self.env_local = self.dir / '.env.local'
        self.env_local.write_text(f'OTHER=1\nBRI_MIGRATION_ROLE_DATABASE_URL=postgresql://bri_migrator:{quote(SECRET)}@{DIRECT}:5432/postgres\n')
        self.svc = self.dir / 'pg_service.conf'
        self.write(self.section('bri-demo04-owner', POOL, f'postgres.{REF}'))

    def section(self, name, host, user):
        return (f'[{name}]\nhost={host}\nport=5432\ndbname=postgres\nuser={user}\nsslmode=verify-full\n'
                f'sslrootcert={self.ca}\npassfile={self.passfile}\n')

    def write(self, *sections):
        self.svc.write_text('\n'.join(sections)); os.chmod(self.svc, 0o600)


class Resolve(Fixture):
    def test_pooler_and_direct_migrator_users_are_recognised(self):
        for host, user in ((POOL, f'bri_migrator.{REF}'), (DIRECT, 'bri_migrator')):
            self.write(self.section('bri-demo04-owner', POOL, f'postgres.{REF}'), self.section('mig', host, user))
            self.assertEqual(S.resolve(self.svc, 'bri-demo04-owner'), 'mig')

    def test_none_lists_sections_without_secrets(self):
        with self.assertRaisesRegex(S.ServiceError, r'found 0 .*configure the migrator service'):
            S.resolve(self.svc, 'bri-demo04-owner')

    def test_wrong_project_reference_or_host_is_refused(self):
        for host, user in ((POOL, 'bri_migrator.otherprojectref'), (POOL, 'bri_migrator'),
                           (DIRECT, f'bri_migrator.{REF}'), ('db.other.supabase.co', 'bri_migrator')):
            self.write(self.section('bri-demo04-owner', POOL, f'postgres.{REF}'), self.section('mig', host, user))
            with self.subTest(host=host, user=user), self.assertRaisesRegex(S.ServiceError, 'wrong project or host'):
                S.resolve(self.svc, 'bri-demo04-owner')

    def test_ambiguous_matches_require_an_explicit_choice(self):
        self.write(self.section('bri-demo04-owner', POOL, f'postgres.{REF}'),
                   self.section('mig-a', POOL, f'bri_migrator.{REF}'), self.section('mig-b', DIRECT, 'bri_migrator'))
        with self.assertRaisesRegex(S.ServiceError, 'found 2.*BRI_MIGRATOR_SERVICE'):
            S.resolve(self.svc, 'bri-demo04-owner')
        with patch.dict(os.environ, {'BRI_MIGRATOR_SERVICE': 'mig-b'}):
            self.assertEqual(S.resolve(self.svc, 'bri-demo04-owner'), 'mig-b')
        with patch.dict(os.environ, {'BRI_MIGRATOR_SERVICE': 'bri-demo04-owner'}), \
                self.assertRaisesRegex(S.ServiceError, 'not a qualified migrator'):
            S.resolve(self.svc, 'bri-demo04-owner')

    def test_existing_validation_still_applies(self):
        os.chmod(self.svc, 0o644)
        with self.assertRaises(ValueError):
            S.resolve(self.svc, 'bri-demo04-owner')


class Configure(Fixture):
    def test_dry_run_writes_nothing_and_shows_no_secret(self):
        before = (self.svc.read_text(), self.passfile.read_text())
        lines = S.configure(self.svc, 'bri-demo04-owner', 'bri-demo05-migrator', False, self.env_local)
        self.assertEqual((self.svc.read_text(), self.passfile.read_text()), before)
        self.assertIn(f'user=bri_migrator.{REF}', lines)
        self.assertNotIn('SECRET', '\n'.join(lines))

    def test_apply_mirrors_owner_endpoint_and_reuses_the_existing_password(self):
        lines = S.configure(self.svc, 'bri-demo04-owner', 'bri-demo05-migrator', True, self.env_local)
        self.assertNotIn('SECRET', '\n'.join(lines))
        self.assertEqual(S.resolve(self.svc, 'bri-demo04-owner'), 'bri-demo05-migrator')
        entry = self.passfile.read_text().splitlines()[-1]
        self.assertEqual(entry, f'{POOL}:5432:postgres:bri_migrator.{REF}:' + SECRET.replace('\\', '\\\\').replace(':', '\\:'))
        for path in (self.svc, self.passfile, *self.dir.glob('*.before-demo14-*')):
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600, path)
        self.assertEqual(len(list(self.dir.glob('*.before-demo14-*'))), 2)
        with self.assertRaisesRegex(S.ServiceError, 'already exists'):
            S.configure(self.svc, 'bri-demo04-owner', 'another', True, self.env_local)

    def test_refuses_an_unqualified_source_identity(self):
        self.env_local.write_text(f'BRI_MIGRATION_ROLE_DATABASE_URL=postgresql://postgres:x@{DIRECT}:5432/postgres\n')
        with self.assertRaisesRegex(S.ServiceError, 'not the qualified migrator'):
            S.configure(self.svc, 'bri-demo04-owner', 'bri-demo05-migrator', True, self.env_local)
        self.assertNotIn('bri-demo05-migrator', self.svc.read_text())

    def test_cli_errors_go_to_stderr_without_secrets(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = S.main(['resolve', str(self.svc), 'bri-demo04-owner'])
        self.assertEqual(code, 1)
        self.assertIn('STOP: expected exactly one bri_migrator service, found 0', err.getvalue())
        self.assertNotIn('ownerpw', out.getvalue() + err.getvalue())


if __name__ == '__main__':
    unittest.main()
