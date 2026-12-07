"""Isolated first-install bootstrap; no provider credentials or hosted writes."""
import os
import unittest
from pathlib import Path
from typing import ClassVar, Any
import psycopg

ROOT=Path(__file__).resolve().parents[1]
USER='0b7ebbdb-dadd-4ede-91df-4cc5243aac80'
PROJECT='bwqdyibvuecgthtatrtv'

class AdmissionTests(unittest.TestCase):
    def test_native_identity_without_roles_or_memberships_cannot_start_session(self):
        from test_remote_auth_api import make_app,AUTH_USER_ID
        from bri.access.policy import Principal
        from unittest.mock import patch
        client,_,db=make_app(principal=Principal(AUTH_USER_ID,frozenset(),()))
        with patch.object(db,'start_auth_session',wraps=db.start_auth_session) as start:
            response=client.post('/v1/auth/session',headers={'Authorization':'Bearer valid-supabase-token'})
            self.assertEqual(response.status_code,403)
            self.assertEqual(response.headers['x-bri-auth-outcome'],'account-ineligible')
            start.assert_not_called()

@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'),'private isolated PostgreSQL required')
class BootstrapPostgres(unittest.TestCase):
    local: ClassVar[Any]
    @classmethod
    def setUpClass(cls):
        from test_demo06_appointment_custody import RestrictedCustodyPostgres
        RestrictedCustodyPostgres.setUpClass.__func__(cls)
        with cls.local('test_owner') as c:
            c.execute('GRANT CREATE ON DATABASE postgres TO postgres')
            c.execute("CREATE SCHEMA auth; CREATE TABLE auth.users(id uuid PRIMARY KEY,email text,email_confirmed_at timestamptz,raw_app_meta_data jsonb,is_anonymous boolean DEFAULT false,deleted_at timestamptz,banned_until timestamptz)")
            c.execute("INSERT INTO auth.users(id,email,email_confirmed_at,raw_app_meta_data) VALUES(%s,'ray@blackravenstudios.nl',clock_timestamp(),'{\"provider\":\"email\"}')",(USER,))
        with cls.local('postgres') as c:
            c.execute((ROOT/'db/iam_changes/0001_owner_identity_reader.sql').read_text(),prepare=False)
        with cls.local('bri_migrator') as c:
            c.execute("SELECT set_config('bri.iam_package_digest',%s,true)",('a'*64,))
            c.execute((ROOT/'db/iam_changes/0002_platform_bootstrap.sql').read_text(),prepare=False)
    def test_00_wrong_installation_provider_and_unauthorized_caller_deny(self):
        with self.local('postgres') as c:
            installation=c.execute('SELECT installation_id FROM bri.iam_installation').fetchone()[0]
        for role,args in [('bri_app',(installation,PROJECT,'development',USER,'ray@blackravenstudios.nl')),('bri_migrator',(installation,PROJECT,'development',USER,'ray@blackravenstudios.nl')),('postgres',('00000000-0000-4000-8000-000000000001',PROJECT,'development',USER,'ray@blackravenstudios.nl')),('postgres',(installation,'other-project','development',USER,'ray@blackravenstudios.nl')),('postgres',(installation,PROJECT,'production',USER,'ray@blackravenstudios.nl')),('postgres',(installation,PROJECT,'development',USER,'wrong@example.invalid'))]:
            with self.local(role) as c:
                with self.assertRaises(psycopg.Error):
                    c.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',args)
        with self.local('postgres') as c:
            self.assertEqual(c.execute('SELECT count(*) FROM bri.platform_superadmins').fetchone(),(0,))
    def test_10_audit_failure_rolls_back_identity_grant_and_retirement(self):
        with self.local('test_owner') as c:
            c.execute("CREATE FUNCTION public.iam_fail() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'fixture audit failure'; END $$")
            c.execute('CREATE TRIGGER iam_fail BEFORE INSERT ON bri.iam_bootstrap_audit FOR EACH ROW EXECUTE FUNCTION public.iam_fail()')
        try:
            with self.local('postgres') as c:
                installation=c.execute('SELECT installation_id FROM bri.iam_installation').fetchone()[0]
                with self.assertRaises(psycopg.Error):
                    c.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',(installation,PROJECT,'development',USER,'ray@blackravenstudios.nl'))
            with self.local('postgres') as c:
                self.assertEqual(c.execute('SELECT count(*) FROM bri.auth_identity_links').fetchone(),(0,))
                self.assertTrue(c.execute("SELECT has_function_privilege('postgres','bri.bootstrap_platform_admin(uuid,text,text,uuid,text)','EXECUTE')").fetchone()[0])
        finally:
            with self.local('test_owner') as c:c.execute('DROP TRIGGER iam_fail ON bri.iam_bootstrap_audit; DROP FUNCTION public.iam_fail()')
    def test_20_suspended_identity_is_not_silently_adopted(self):
        from uuid import uuid4
        uid='00000000-0000-4000-8000-000000000002'
        with self.local('test_owner') as c:
            principal=uuid4()
            c.execute("INSERT INTO auth.users(id,email,email_confirmed_at,raw_app_meta_data) VALUES(%s,'suspended@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}')",(uid,))
            c.execute("INSERT INTO bri.auth_principals(principal_id,status) VALUES(%s,'suspended')",(principal,))
            c.execute("INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject) VALUES(%s,%s,%s,%s,'native',%s,%s)",(uid,principal,'https://'+PROJECT+'.supabase.co/auth/v1',uid,'https://'+PROJECT+'.supabase.co/auth/v1',uid))
        with self.local('postgres') as c:
            installation=c.execute('SELECT installation_id FROM bri.iam_installation').fetchone()[0]
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                c.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',(installation,PROJECT,'development',uid,'suspended@example.invalid'))
        # Preserve its native references and immutable audit until disposable teardown.
    def test_25_exact_active_unassigned_identity_can_be_reconciled(self):
        from uuid import uuid4
        uid='00000000-0000-4000-8000-000000000003';principal=uuid4();issuer='https://'+PROJECT+'.supabase.co/auth/v1'
        with self.local('test_owner') as c:
            c.execute("INSERT INTO auth.users(id,email,email_confirmed_at,raw_app_meta_data) VALUES(%s,'existing@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}')",(uid,))
            c.execute("INSERT INTO bri.auth_principals(principal_id,status) VALUES(%s,'active')",(principal,))
            c.execute("INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject) VALUES(%s,%s,%s,%s,'native',%s,%s)",(uid,principal,issuer,uid,issuer,uid))
        with self.local('postgres') as c:
            installation=c.execute('SELECT installation_id FROM bri.iam_installation').fetchone()[0]
            self.assertEqual(c.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',(installation,PROJECT,'development',uid,'existing@example.invalid')).fetchone()[0],principal)
            c.rollback()  # Qualification only: native assignment/audit/retirement all roll back.
        with self.local('postgres') as c:self.assertEqual(c.execute('SELECT count(*) FROM bri.platform_superadmins').fetchone(),(0,))
    def test_90_first_bootstrap_without_target_session_is_single_use(self):
        from concurrent.futures import ThreadPoolExecutor
        from queue import Queue
        import time
        pids=Queue();pool=ThreadPoolExecutor(max_workers=1)
        self.addCleanup(pool.shutdown,wait=True,cancel_futures=True)
        def duplicate(installation):
            with self.local('postgres',autocommit=True) as other:
                other.execute("SET statement_timeout='5s'")
                pids.put(other.info.backend_pid)
                try:
                    other.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',(installation,PROJECT,'development',USER,'ray@blackravenstudios.nl'))
                except psycopg.errors.InsufficientPrivilege:return 'denied'
                return 'unexpected-success'
        with self.local('postgres') as c:
            self.assertEqual(c.execute('SELECT count(*) FROM bri.auth_sessions').fetchone(),(0,))
            installation=c.execute('SELECT installation_id FROM bri.iam_installation').fetchone()[0]
            result=c.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',(installation,PROJECT,'development',USER,'ray@blackravenstudios.nl')).fetchone()[0]
            competing=pool.submit(duplicate,installation);pid=pids.get(timeout=2)
            with self.local('test_owner',autocommit=True) as observer:
                for _ in range(100):
                    observer.execute('SELECT pg_stat_clear_snapshot()')
                    if observer.execute('SELECT %s=ANY(pg_blocking_pids(%s))',(c.info.backend_pid,pid)).fetchone()[0]:break
                    time.sleep(.02)
                else:self.fail('Concurrent bootstrap never demonstrably blocked on the first transaction')
            self.assertEqual(c.execute('SELECT count(*) FROM bri.platform_superadmins WHERE principal_id=%s AND status=\'active\'',(result,)).fetchone(),(1,))
            self.assertEqual(c.execute('SELECT count(*) FROM bri.auth_sessions').fetchone(),(0,))
            self.assertEqual(c.execute('SELECT count(*) FROM bri.auth_tenant_memberships').fetchone(),(0,))
            self.assertEqual(c.execute('SELECT count(*) FROM bri.iam_bootstrap_audit WHERE infrastructure_actor=\'postgres\' AND principal_id=%s',(result,)).fetchone(),(1,))
        self.assertEqual(competing.result(timeout=5),'denied');pool.shutdown()
        with self.local('postgres') as c:
            self.assertFalse(c.execute("SELECT has_function_privilege('postgres','bri.bootstrap_platform_admin(uuid,text,text,uuid,text)','EXECUTE')").fetchone()[0])
            with self.assertRaises(psycopg.Error):
                c.execute('SELECT bri.bootstrap_platform_admin(%s,%s,%s,%s,%s)',(installation,PROJECT,'development',USER,'ray@blackravenstudios.nl'))
    def test_95_normal_signed_mfa_admission_uses_real_restricted_database(self):
        import time
        import httpx
        from fastapi.testclient import TestClient
        from bri.api.app import ApiSettings,create_app
        from bri.api.authentication import SupabaseTokenVerifier
        from bri.api.database import Database
        from test_authentication import make_token,auth_server_response,PUBLISHABLE_KEY
        outer=self
        class LocalDatabase(Database):
            def _connect(self):return outer.local('bri_app',options='-c timezone=UTC')
        db=LocalDatabase('https://'+PROJECT+'.supabase.co','isolated-only')
        unassigned_id='00000000-0000-4000-8000-000000000003'
        unassigned_token=make_token(sub=unassigned_id)
        provider=httpx.AsyncClient(transport=httpx.MockTransport(lambda req:auth_server_response(req,user_id=unassigned_id if req.headers.get('authorization')=='Bearer '+unassigned_token else USER)))
        verifier=SupabaseTokenVerifier('https://'+PROJECT+'.supabase.co',PUBLISHABLE_KEY,client=provider)
        settings=ApiSettings(environment='hosted-development',auth_mode='supabase',dev_auth_enabled=False,supabase_url='https://'+PROJECT+'.supabase.co',supabase_publishable_key=PUBLISHABLE_KEY)
        with TestClient(create_app(settings=settings,database=db,token_verifier=verifier)) as client:
            unassigned=client.post('/v1/auth/session',headers={'Authorization':'Bearer '+unassigned_token})
            self.assertEqual(unassigned.status_code,403)
            self.assertEqual(unassigned.headers['x-bri-auth-outcome'],'account-ineligible')
            with self.local('postgres') as observer:self.assertEqual(observer.execute('SELECT count(*) FROM bri.auth_sessions WHERE auth_user_id=%s',(unassigned_id,)).fetchone(),(0,))
            time.sleep(1.05)
            headers={'Authorization':'Bearer '+make_token(sub=USER)}
            response=client.post('/v1/auth/session',headers=headers)
            self.assertEqual(response.status_code,201,response.text)
            workspace=client.get('/v1/me/workspace',headers=headers)
            self.assertEqual(workspace.status_code,200,workspace.text)
            self.assertEqual(workspace.json()['workspace'],'platform')
            context=client.get('/v1/me/workspaces',headers=headers)
            self.assertEqual(context.status_code,200,context.text)
            self.assertEqual(context.json()['authorization'],{'platform_administrator':True,'customers':[]})
            self.assertEqual(client.get('/v1/me/tenants',headers=headers).json(),{'tenant_ids':[]})
            principal=db.resolve_authenticated_principal(USER,'https://'+PROJECT+'.supabase.co/auth/v1',USER)
            assert principal is not None
            self.assertTrue(principal.platform_superadmin)
            self.assertFalse(principal.tenant_ids)
            self.assertEqual(client.post('/v1/auth/session',headers={'Authorization':'Bearer '+make_token(sub=USER,aal='aal1')}).status_code,401)
            self.assertEqual(client.get('/v1/me/workspace',headers={'Authorization':'Bearer '+make_token(sub=USER,session_id='00000000-0000-4000-8000-000000000001')}).status_code,401)
            with self.local('test_owner') as c:c.execute("UPDATE bri.platform_superadmins SET status='revoked' WHERE principal_id=%s",(principal.subject_id,))
            revoked=client.get('/v1/me/workspace',headers=headers)
            self.assertEqual(revoked.status_code,401)
            self.assertEqual(revoked.headers['x-bri-auth-outcome'],'session-inactive')
            with self.local('test_owner') as c:c.execute("UPDATE bri.auth_principals SET status='suspended' WHERE principal_id=%s",(principal.subject_id,))
            self.assertEqual(client.get('/v1/me/workspace',headers=headers).status_code,403)
        import asyncio
        asyncio.run(provider.aclose())

if __name__=='__main__':unittest.main()
