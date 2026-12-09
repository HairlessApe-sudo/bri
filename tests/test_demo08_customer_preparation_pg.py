"""Synthetic, Unix-socket-only PostgreSQL coverage for initial preparation."""
import os
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import test_privileged_approvals_pg as fixture

ROOT = Path(__file__).resolve().parents[1]
from test_remote_auth_api import ISSUER
CALL = 'SELECT bri.prepare_initial_customer_admins(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)'


@unittest.skipUnless(os.getenv('BRI_APPROVAL_PG_BIN'), 'requires isolated PostgreSQL 16 binaries')
class CustomerPreparation(unittest.TestCase):
    connect = classmethod(fixture.ApprovalDatabase.connect.__func__)

    @classmethod
    def setUpClass(cls):
        fixture.ApprovalDatabase.setUpClass.__func__(cls)
        with cls.connect('postgres') as db:
            db.execute('CREATE ROLE bri_customer_admin_api LOGIN NOINHERIT')
            db.execute('CREATE SCHEMA auth; CREATE TABLE auth.users (id uuid PRIMARY KEY,email text, raw_app_meta_data jsonb,is_anonymous boolean,deleted_at timestamptz,banned_until timestamptz) ; ALTER TABLE auth.users ADD COLUMN email_confirmed_at timestamptz')
            db.execute((ROOT/'db/iam_changes/0001_owner_identity_reader.sql').read_text())
            db.execute('INSERT INTO bri.provider_event_source(issuer) VALUES (%s)', (ISSUER,))
        from scripts.demo08.customer_iam_install import artifacts, install
        with cls.connect('postgres', autocommit=True) as owner, cls.connect('bri_migrator', autocommit=True) as migrator:
            # Force an effective ACL failure in the real installer transaction.
            owner.execute('GRANT SELECT ON bri.tenants TO bri_customer_admin_api')
            with unittest.TestCase().assertRaisesRegex(psycopg.errors.RaiseException, 'effective ACL'):
                install(owner, migrator, artifacts())
            self_test = unittest.TestCase()
            self_test.assertEqual(owner.execute("SELECT to_regprocedure('bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)') IS NULL").fetchone(), (True,))
            self_test.assertEqual(owner.execute("SELECT to_regprocedure('bri_iam_owner.customer_identity_matches(uuid,text)') IS NOT NULL").fetchone(), (True,))
            with self_test.assertRaisesRegex(RuntimeError, 'Existing or partial'):
                install(owner, migrator, artifacts())
            # Fixture reconciliation only: remove the isolated reader and injected privilege.
            owner.execute('DROP FUNCTION bri_iam_owner.customer_identity_matches(uuid,text); REVOKE SELECT ON bri.tenants FROM bri_customer_admin_api')
            install(owner, migrator, artifacts())
            with self_test.assertRaisesRegex(RuntimeError, 'Existing or partial'):
                install(owner, migrator, artifacts())
        signature = 'bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)'
        with cls.connect('bri_app') as db:
            assert db.execute('SELECT has_function_privilege(current_user,%s,\'EXECUTE\')', (signature,)).fetchone() == (False,)


    def setUp(self):
        self.tenant = 'tenant-'+uuid4().hex
        self.actor, self.uid, self.sid, self.first, self.second, self.request = [uuid4() for _ in range(6)]
        with self.connect('postgres') as db:
            db.execute("INSERT INTO bri.tenants VALUES (%s,'Synthetic','test')", (self.tenant,))
            db.execute('INSERT INTO bri.tenant_admin_policies(tenant_id) VALUES (%s)', (self.tenant,))
            db.execute("INSERT INTO bri.auth_principals(principal_id,status) VALUES (%s,'active')", (self.actor,))
            db.execute("INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject) VALUES (%s,%s,%s,%s,'native',%s,%s)", (self.uid,self.actor,ISSUER,str(self.uid),ISSUER,str(self.uid)))
            db.execute('INSERT INTO bri.platform_superadmins(principal_id) VALUES (%s)', (self.actor,))
            db.execute("INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name) VALUES (%s,'root','root','Root')",(self.tenant,))
            db.execute("INSERT INTO bri.app_roles VALUES (%s,'customer-admin-management','Customer administration')",(self.tenant,))
            db.execute("INSERT INTO bri.role_permissions VALUES (%s,'customer-admin-management','platform:client_admin:manage')",(self.tenant,))
            db.execute("INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status) VALUES (%s,%s,'platform_superadmin','active')",(self.tenant,self.actor))
            db.execute("INSERT INTO bri.auth_role_assignments(tenant_id,principal_id,role_id,scope_node_id) VALUES (%s,%s,'customer-admin-management','root')",(self.tenant,self.actor))
            db.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (self.uid,self.actor,self.sid))
            for uid, mail in ((self.first,'first@example.invalid'),(self.second,'second@example.invalid')):
                db.execute("INSERT INTO auth.users(id,email,raw_app_meta_data,is_anonymous,deleted_at,banned_until) VALUES (%s,%s,'{\"provider\":\"email\"}',false,NULL,NULL)", (uid,mail))

    def prepare(self, *, mailbox='second@example.invalid', sid=None, tenant=None, totp=True):
        with self.connect('bri_customer_admin_api') as db:
            return db.execute(CALL,(tenant or self.tenant,self.uid,sid or self.sid,ISSUER,
                datetime.now(UTC)-timedelta(seconds=1) if totp else None,
                self.first,'first@example.invalid',self.second,mailbox,self.request)).fetchone()[0]

    def test_denials_atomic_preparation_and_no_access(self):
        for args, error in [({'totp':False},psycopg.errors.InsufficientPrivilege),
                            ({'sid':uuid4()},psycopg.errors.InsufficientPrivilege),
                            ({'tenant':'missing'},psycopg.errors.InsufficientPrivilege),
                            ({'mailbox':'wrong@example.invalid'},psycopg.errors.UniqueViolation)]:
            with self.subTest(args=args), self.assertRaises(error):
                self.prepare(**args)
        with self.connect('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_identity_links WHERE auth_user_id IN (%s,%s)',(self.first,self.second)).fetchone(),(0,))
        result = self.prepare()
        self.assertEqual(len(set(result)),2)
        with self.connect('postgres') as db:
            self.assertEqual(db.execute("SELECT count(*) FROM bri.auth_tenant_memberships m JOIN bri.auth_principals p USING(principal_id) WHERE m.tenant_id=%s AND m.status='pending' AND p.status='pending' AND m.membership_type='admin'",(self.tenant,)).fetchone(),(2,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.governance_eligible WHERE tenant_id=%s',(self.tenant,)).fetchone(),(0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.security_audit_events WHERE request_id=%s AND tenant_id=%s AND actor_principal_id=%s',(self.request,self.tenant,self.actor)).fetchone(),(2,))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.prepare()

    def test_http_success_writes_exact_verified_request_to_disposable_database(self):
        from dataclasses import replace
        from unittest.mock import patch
        from test_remote_auth_api import make_app
        from bri.api.customer_administration import psycopg as adapter_pg
        client, verifier, _ = make_app()
        identity = replace(verifier.identity, auth_user_id=str(self.uid), session_id=str(self.sid))
        object.__setattr__(identity, 'totp_authenticated_at', int(datetime.now(UTC).timestamp())-1)
        verifier.identity = identity
        dsn = f'postgresql://bri_customer_admin_api@db.{identity.issuer.split("//")[1].split(".")[0]}.supabase.co:5432/postgres?sslmode=verify-full'
        def local_connect(value, **kwargs):
            self.assertEqual(value, dsn)
            return self.connect('bri_customer_admin_api')
        with patch.dict(os.environ, {'BRI_CUSTOMER_ADMIN_DATABASE_URL': dsn}), patch.object(adapter_pg,'connect',side_effect=local_connect):
            response = client.post(f'/v1/platform/customers/{self.tenant}/initial-administrators',
                headers={'Authorization':'Bearer valid-supabase-token'}, json={
                    'first': {'provider_user_id':str(self.first),'mailbox':'first@example.invalid'},
                    'second': {'provider_user_id':str(self.second),'mailbox':'second@example.invalid'}})
        self.assertEqual(response.status_code,201,response.text)
        with self.connect('postgres') as db:
            rows = db.execute("SELECT subject_principal_id::text FROM bri.security_audit_events WHERE tenant_id=%s AND actor_principal_id=%s AND event_type='platform.client_admin.prepared' AND request_id=%s",(self.tenant,self.actor,response.headers['x-request-id'])).fetchall()
            self.assertEqual({row[0] for row in rows},set(response.json()['principal_ids']))


    def test_existing_customer_without_exact_permission_is_denied(self):
        other = 'tenant-'+uuid4().hex
        with self.connect('postgres') as db:
            db.execute("INSERT INTO bri.tenants VALUES (%s,'Other','test')", (other,))
            db.execute('INSERT INTO bri.tenant_admin_policies(tenant_id) VALUES (%s)', (other,))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.prepare(tenant=other)

    def test_scoped_permission_cannot_be_promoted_to_root(self):
        with self.connect('postgres') as db:
            db.execute("INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name,parent_node_id) VALUES (%s,'child','team','Team','root')",(self.tenant,))
            db.execute("UPDATE bri.auth_role_assignments SET scope_node_id='child' WHERE tenant_id=%s AND principal_id=%s",(self.tenant,self.actor))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.prepare()
        with self.assertRaisesRegex(psycopg.errors.InsufficientPrivilege, 'root topology is protected'):
            with self.connect('bri_app') as db:
                db.execute("SELECT set_config('bri.tenant_id',%s,true)",(self.tenant,))
                db.execute("UPDATE bri.org_nodes SET node_type='root',parent_node_id=NULL WHERE tenant_id=%s AND node_id='child'",(self.tenant,))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.prepare()

    def test_concurrent_duplicate_prepares_only_one_pair(self):
        from concurrent.futures import ThreadPoolExecutor
        def attempt(_):
            try:
                return self.prepare()
            except psycopg.errors.InsufficientPrivilege:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, range(2)))
        self.assertEqual(sum(r is not None for r in results), 1)
        with self.connect('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.security_audit_events WHERE request_id=%s',(self.request,)).fetchone(),(2,))

    def test_rollback_after_second_membership_insert(self):
        with self.connect('postgres') as db:
            db.execute("""CREATE FUNCTION bri.test_fail_second_audit() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN IF NEW.event_type='platform.client_admin.prepared' AND
                    (SELECT count(*) FROM bri.auth_tenant_memberships WHERE tenant_id=NEW.tenant_id AND membership_type='admin')=2
                THEN RAISE EXCEPTION 'synthetic write failure'; END IF; RETURN NEW; END $$;
                CREATE TRIGGER test_fail_second_audit BEFORE INSERT ON bri.security_audit_events
                FOR EACH ROW EXECUTE FUNCTION bri.test_fail_second_audit();""")
        try:
            with self.assertRaises(psycopg.errors.RaiseException):
                self.prepare()
            with self.connect('postgres') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_identity_links WHERE auth_user_id IN (%s,%s)',(self.first,self.second)).fetchone(),(0,))
                self.assertEqual(db.execute("SELECT count(*) FROM bri.auth_tenant_memberships WHERE tenant_id=%s AND membership_type='admin'",(self.tenant,)).fetchone(),(0,))
                self.assertEqual(db.execute('SELECT count(*) FROM bri.security_audit_events WHERE request_id=%s',(self.request,)).fetchone(),(0,))
        finally:
            with self.connect('postgres') as db:
                db.execute('DROP TRIGGER test_fail_second_audit ON bri.security_audit_events; DROP FUNCTION bri.test_fail_second_audit()')

    def test_logout_commits_before_waiting_preparation_checks_session(self):
        from concurrent.futures import ThreadPoolExecutor
        from time import monotonic, sleep
        with self.connect('postgres') as logout, ThreadPoolExecutor(max_workers=1) as pool:
            logout.execute('SELECT bri.lock_session_guard(%s)', (self.actor,))
            fut = pool.submit(self.prepare)
            try:
                waiting = False
                end = monotonic()+4
                while monotonic()<end:
                    logout.execute('SELECT pg_stat_clear_snapshot()')
                    waiting = logout.execute("SELECT EXISTS(SELECT FROM pg_stat_activity WHERE usename='bri_customer_admin_api' AND wait_event_type='Lock' AND query LIKE 'SELECT bri.prepare_initial_customer_admins%')").fetchone()[0]
                    if waiting:
                        break
                    sleep(.02)
                self.assertTrue(waiting, 'preparation did not wait for the logout guard')
                logout.execute('UPDATE bri.auth_sessions SET revoked_at=clock_timestamp() WHERE session_id=%s',(self.sid,))
                logout.commit()
            finally:
                logout.rollback()
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                fut.result(timeout=5)

    def test_revoked_session_and_missing_platform_grant_are_denied(self):
        with self.connect('postgres') as db:
            db.execute('UPDATE bri.platform_superadmins SET status=%s WHERE principal_id=%s', ('suspended',self.actor))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.prepare()
        with self.connect('postgres') as db:
            db.execute('UPDATE bri.platform_superadmins SET status=%s WHERE principal_id=%s', ('active',self.actor))
            db.execute('UPDATE bri.auth_sessions SET revoked_at=clock_timestamp() WHERE session_id=%s',(self.sid,))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.prepare()
        with self.connect('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.security_audit_events WHERE request_id=%s',(self.request,)).fetchone(),(0,))
