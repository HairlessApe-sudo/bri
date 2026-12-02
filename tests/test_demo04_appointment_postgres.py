"""Opt-in new private socket cluster; approved SQL files are read-only references.

No existing cluster/DSN/env/provider credential is read. No AM8/AM15 modules loaded.
"""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from typing import Any, ClassVar

from scripts.demo04 import owner_appointment as ceremony


@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'), 'requires existing private PostgreSQL binaries')
class AppointmentPostgres(unittest.TestCase):
    local: ClassVar[Any]

    @classmethod
    def setUpClass(cls):
        import test_security_lifecycle_postgres as fixture
        stage = tempfile.TemporaryDirectory(prefix='demo04-appointment-')
        cls.addClassCleanup(stage.cleanup)
        root = Path(stage.name)
        target = root/'db/migrations'
        target.mkdir(parents=True)
        source = Path(__file__).resolve().parents[1]
        for path in (source/'db/migrations').glob('*.sql'):
            if path.name < '0030_':
                (target/path.name).symlink_to(path)
        reference = Path('/home/black/.local/share/bri-dev-02-am8/db/identity_changes')
        for path in reference.glob('004[4-7]*.sql'):
            (target/path.name).symlink_to(path)
        with patch.object(fixture, 'ROOT', root):
            fixture.LifecyclePostgres.setUpClass.__func__(cls)
        with cls.local('test_owner') as db:
            db.execute('CREATE ROLE postgres LOGIN SUPERUSER')
            db.execute(f'CREATE ROLE {ceremony.EXECUTOR} LOGIN NOINHERIT CONNECTION LIMIT 1')

    def make(self):
        now = int(time.time())
        proof = {'issuer': ceremony.ISSUER, 'user': ceremony.USER,
                 'session': 'a82f2916-26f1-42c5-a430-78ee5aac4e49',
                 'password': now, 'totp': now, 'expires': now+300, 'token_sha256': 'c'*64}
        request = ceremony.make_request(proof, 'fictional-org', 'fictional-owner')
        return request, ceremony.packet(request, 'approve first platform appointment '+ceremony.digest(request))

    def run_sql(self, role, content):
        # Generated scripts contain their own BEGIN/COMMIT and are exercised as-is.
        with self.local(role, autocommit=True) as db:
            db.execute(content, prepare=False)

    def test_00_cancel_unused_permit_and_retire(self):
        request, files = self.make()
        import psycopg
        with self.local('postgres') as db:
            db.execute(f'ALTER ROLE {ceremony.EXECUTOR} NOLOGIN')
        with self.assertRaises(psycopg.Error):
            self.run_sql('postgres', files['owner-permit.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(), (0,))
            db.execute(f'ALTER ROLE {ceremony.EXECUTOR} LOGIN')
        self.run_sql('postgres', files['owner-permit.sql'])
        self.run_sql('postgres', files['cancel.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_consumed').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT rolcanlogin FROM pg_roles WHERE rolname=%s', (ceremony.EXECUTOR,)).fetchone(), (False,))
            # Private fixture only: restore its initial login for the next independent attempt.
            db.execute(f'ALTER ROLE {ceremony.EXECUTOR} LOGIN')

    def test_scoped_permit_atomic_audit_replay_and_retirement(self):
        import psycopg
        request, files = self.make()
        self.run_sql('postgres', files['owner-permit.sql'])
        # Fail after native principal/grant insertion, at the audit boundary.
        with self.local('postgres') as db:
            db.execute("CREATE FUNCTION public.fixture_audit_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'fictional audit failure'; END $$")
            db.execute("CREATE TRIGGER fixture_fail BEFORE INSERT ON bri.security_audit_events FOR EACH ROW WHEN (NEW.event_type='platform.am7.appoint') EXECUTE FUNCTION public.fixture_audit_failure()")
        with self.assertRaises(psycopg.Error):
            self.run_sql(ceremony.EXECUTOR, files['execute.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_principals').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.platform_superadmins').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_consumed').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(), (1,))
            db.execute('DROP TRIGGER fixture_fail ON bri.security_audit_events')
            db.execute('DROP FUNCTION public.fixture_audit_failure()')
        # Vary only the exact consent-bound payload. The approved command otherwise succeeds.
        wrong = files['execute.sql'].replace('"token_sha256":"'+'c'*64, '"token_sha256":"'+'d'*64)
        with self.assertRaises(psycopg.Error):
            self.run_sql(ceremony.EXECUTOR, wrong)
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.platform_superadmins').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_consumed').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(), (1,))
        self.run_sql(ceremony.EXECUTOR, files['execute.sql'])
        # Separate login sees the committed native grant/audit; reconciliation must retire LOGIN.
        self.run_sql('postgres', files['reconcile.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_consumed WHERE request_id=%s', (request['request_id'],)).fetchone(), (1,))
            self.assertEqual(db.execute("SELECT count(*) FROM bri.security_audit_events WHERE event_type='platform.am7.appoint'").fetchone(), (1,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(), (0,))
            self.assertEqual(db.execute('SELECT rolcanlogin FROM pg_roles WHERE rolname=%s', (ceremony.EXECUTOR,)).fetchone(), (False,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_tenant_memberships').fetchone(), (0,))
        with self.assertRaises(psycopg.Error):
            self.run_sql(ceremony.EXECUTOR, files['execute.sql'])
        with self.assertRaises(psycopg.Error):
            self.run_sql('postgres', files['cancel.sql'])


if __name__ == '__main__':
    unittest.main()
