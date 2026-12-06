"""Focused split-custody packet and real restricted-owner PostgreSQL regression."""
import copy
import json
import os
import time
import unittest
from typing import Any, ClassVar
from scripts.demo04 import owner_appointment as old
from scripts.demo06 import appointment_custody as split

def make() -> tuple[dict[str,Any],dict[str,str]]:
    now=int(time.time())
    proof=dict(issuer=old.ISSUER,user=old.USER,session='a82f2916-26f1-42c5-a430-78ee5aac4e49',password=now,totp=now,expires=now+300,token_sha256='c'*64)
    request=split.bind_request(old.make_request(proof,'fictional-org','fictional-owner'))
    return request,old.packet(request,'approve first platform appointment '+old.digest(request))

class PacketTests(unittest.TestCase):
    def test_exact_custody_bound_to_consent_and_no_schema_or_owner_grants(self):
        request,files=make()
        self.assertEqual(request['custody'],split.CUSTODY)
        self.assertEqual(len(files),9)
        self.assertEqual(files['execute.sql'],old._legacy_packet(request,'approve first platform appointment '+old.digest(request))['execute.sql'])
        for name in ('custodian-permit.sql','custodian-retire.sql','custodian-cancel.sql'):
            self.assertIn('SELECT bri.lock_user_provisioning_governance()',files[name])
            self.assertIn("session_user <> 'bri_migrator'",files[name])
        for name in ('owner-observe.sql','owner-final.sql','owner-cancel-final.sql'):
            self.assertIn('READ ONLY',files[name]);self.assertNotIn('lock_user_provisioning_governance',files[name])
        joined=''.join(files.values())
        self.assertNotRegex(joined,r'(?im)^\s*SET\s+ROLE\b')
        for token in ('CREATE FUNCTION','CREATE TABLE','GRANT ALL','TO postgres'):
            self.assertNotIn(token,joined)
        for key in ('permit_issuer','observer','role_administrator'):
            wrong=copy.deepcopy(request);wrong['custody'][key]='bri_app'
            with self.assertRaises(old.Denied):old.packet(wrong,'approve first platform appointment '+old.digest(wrong))
        for field,value in [('user','20000000-0000-4000-8000-000000000002'),('issuer','https://other.invalid/auth/v1')]:
            wrong=copy.deepcopy(request);wrong['payload']['platform'][field]=value
            with self.assertRaises(old.Denied):old.packet(wrong,'approve first platform appointment '+old.digest(wrong))
        wrong=copy.deepcopy(request);wrong['infrastructure_sha256']='a'*64
        with self.assertRaises(old.Denied):old.packet(wrong,'approve first platform appointment '+old.digest(wrong))

class SplitCliTest(unittest.TestCase):
    def test_existing_private_cli_emits_and_verifies_split_packet_without_storing_bearer(self):
        import io,tempfile,asyncio
        from pathlib import Path
        from contextlib import redirect_stdout
        from unittest.mock import patch
        import httpx
        import test_authentication as auth
        token=auth.make_token(sub=old.USER);real_native=old.native_proof
        async def signed_fixture(value,key):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req:auth.auth_server_response(req,user_id=old.USER))) as client:
                return await real_native(value,key,client=client)
        def human(prompt):
            if prompt.startswith('Type exactly'):return 'Dashboard Owner observed now'
            return prompt.removeprefix('Owner: type exactly ').removesuffix('\n> ')
        with tempfile.TemporaryDirectory() as root:
            out=Path(root)/'packet';stream=io.StringIO()
            with patch.object(old.sys.stdin,'isatty',return_value=True),patch.object(old.sys.stderr,'isatty',return_value=True),patch.object(old.getpass,'getpass',side_effect=[auth.PUBLISHABLE_KEY,token,'']),patch('builtins.input',side_effect=human),patch.object(old,'native_proof',signed_fixture),redirect_stdout(stream):
                self.assertEqual(old.main(['prepare','--custody','restricted-migrator','--organization','fictional-org','--owner','fictional-owner','--out',str(out)]),0)
            self.assertEqual(len(list(out.iterdir())),9)
            self.assertIn('custodian-permit.sql',stream.getvalue())
            self.assertNotIn('apply owner-permit.sql',stream.getvalue())
            self.assertEqual(json.loads((out/'request.json').read_text())['request']['custody'],split.CUSTODY)
            self.assertNotIn(token,stream.getvalue()+''.join(p.read_text() for p in out.iterdir()))
            with patch.object(old.sys.stdin,'isatty',return_value=True),patch.object(old.sys.stderr,'isatty',return_value=True),patch.object(old.getpass,'getpass',side_effect=[auth.PUBLISHABLE_KEY,token]),patch.object(old,'native_proof',signed_fixture),redirect_stdout(stream):
                self.assertEqual(old.main(['verify','--packet',str(out)]),0)

@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'),'requires isolated private PostgreSQL')
class RestrictedCustodyPostgres(unittest.TestCase):
    local: ClassVar[Any]
    @classmethod
    def setUpClass(cls):
        import test_demo04_appointment_postgres as fixture
        fixture.AppointmentPostgres.setUpClass.__func__(cls)
        with cls.local('test_owner') as db:
            db.execute('CREATE ROLE provider_fixture_bootstrap LOGIN SUPERUSER')
        # Model the provider grantor with the actual bootstrap OID, using role
        # DDL as the existing hosted-boundary fixtures do (never catalog writes).
        with cls.local('provider_fixture_bootstrap') as db:
            db.execute('ALTER ROLE test_owner RENAME TO supabase_admin')
            db.execute('CREATE ROLE test_owner LOGIN SUPERUSER')
            for role in ('bri_migrator',old.EXECUTOR):
                db.execute(f'GRANT {role} TO postgres WITH ADMIN TRUE, INHERIT FALSE, SET FALSE GRANTED BY supabase_admin')
            db.execute('GRANT pg_read_all_data,pg_signal_backend TO postgres')
            db.execute('ALTER ROLE postgres NOSUPERUSER BYPASSRLS CREATEROLE INHERIT')
    def run_sql(self,role,sql):
        with self.local(role,autocommit=True) as db:db.execute(sql,prepare=False)
    def test_00_reproduces_legacy_owner_failure_without_writes(self):
        import psycopg
        r,_=make();legacy=old._legacy_packet(r,'approve first platform appointment '+old.digest(r))
        with self.local('postgres') as db:
            self.assertEqual(db.execute("SELECT rolsuper,has_function_privilege(current_user,'bri.lock_user_provisioning_governance()','EXECUTE'),has_table_privilege(current_user,'bri.client_governance_fence','UPDATE'),has_table_privilege(current_user,'bri.am7_permit','INSERT') FROM pg_roles WHERE rolname=current_user").fetchone(),(False,False,False,False))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):self.run_sql('postgres',legacy['owner-permit.sql'])
        with self.local('postgres') as db:self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(),(0,))
    def test_05_owner_closes_real_active_session_without_cached_activity_false_failure(self):
        _,f=make();holder=self.local(old.EXECUTOR,autocommit=True)
        try:
            holder.execute('SELECT 1')
            self.run_sql('postgres',f['owner-disable.sql'])
        finally:
            holder.close()
        with self.local('postgres') as db:
            self.assertEqual(db.execute("SELECT rolcanlogin,(SELECT count(*) FROM pg_stat_activity WHERE usename=r.rolname) FROM pg_roles r WHERE rolname=%s",(old.EXECUTOR,)).fetchone(),(False,0))
        with self.local('test_owner') as db:db.execute(f'ALTER ROLE {old.EXECUTOR} LOGIN')
    def test_10_exact_custodian_drift_and_wrong_login_deny_before_permit(self):
        import psycopg
        _,f=make()
        with self.assertRaises(psycopg.Error):self.run_sql('postgres',f['custodian-permit.sql'])
        with self.local('test_owner') as db:db.execute('ALTER ROLE bri_migrator INHERIT')
        try:
            with self.assertRaises(psycopg.Error):self.run_sql('bri_migrator',f['custodian-permit.sql'])
        finally:
            with self.local('test_owner') as db:db.execute('ALTER ROLE bri_migrator NOINHERIT')
        with self.local('postgres') as db:self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(),(0,))
    def test_20_unused_cancel_under_real_fence_and_external_role_retirement(self):
        _,f=make()
        self.run_sql('bri_migrator',f['custodian-permit.sql'])
        self.run_sql('postgres',f['owner-disable.sql'])
        self.run_sql('bri_migrator',f['custodian-cancel.sql'])
        self.run_sql('postgres',f['owner-cancel-final.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(),(0,))
            self.assertEqual(db.execute("SELECT rolcanlogin,has_schema_privilege(oid,'bri','USAGE'),has_function_privilege(oid,'bri.am7_execute(uuid,jsonb)','EXECUTE') FROM pg_roles WHERE rolname=%s",(old.EXECUTOR,)).fetchone(),(False,False,False))
        with self.local('test_owner') as db:db.execute(f'ALTER ROLE {old.EXECUTOR} LOGIN')
    def test_90_atomic_execution_owner_observation_custodian_retirement_replay(self):
        import psycopg
        r,f=make();self.run_sql('bri_migrator',f['custodian-permit.sql'])
        with self.local('test_owner') as db:
            db.execute("CREATE FUNCTION public.fixture_custody_audit_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'fixture audit failure'; END $$")
            db.execute("CREATE TRIGGER fixture_fail BEFORE INSERT ON bri.security_audit_events FOR EACH ROW WHEN (NEW.event_type='platform.am7.appoint') EXECUTE FUNCTION public.fixture_custody_audit_failure()")
        with self.assertRaises(psycopg.Error):self.run_sql(old.EXECUTOR,f['execute.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.platform_superadmins').fetchone(),(0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_consumed').fetchone(),(0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone(),(1,))
        with self.assertRaises(psycopg.Error):self.run_sql('bri_migrator',f['custodian-retire.sql'])
        with self.local('test_owner') as db:
            db.execute('DROP TRIGGER fixture_fail ON bri.security_audit_events');db.execute('DROP FUNCTION public.fixture_custody_audit_failure()')
        wrong=f['execute.sql'].replace('"token_sha256":"'+'c'*64,'"token_sha256":"'+'d'*64)
        with self.assertRaises(psycopg.Error):self.run_sql(old.EXECUTOR,wrong)
        self.run_sql(old.EXECUTOR,f['execute.sql'])
        # Simulate lost success acknowledgement: never repeat execution; close login and read receipt.
        self.run_sql('postgres',f['owner-disable.sql'])
        self.run_sql('postgres',f['owner-observe.sql'])
        with self.local('bri_migrator') as db:
            self.assertEqual(db.execute("SELECT count(*) FROM bri.security_audit_events WHERE event_type='platform.am7.appoint'").fetchone(),(0,))
        self.run_sql('bri_migrator',f['custodian-retire.sql'])
        self.run_sql('postgres',f['owner-final.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute("SELECT count(*) FROM bri.security_audit_events WHERE event_type='platform.am7.appoint'").fetchone(),(1,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_consumed WHERE request_id=%s',(r['request_id'],)).fetchone(),(1,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_tenant_memberships').fetchone(),(0,))
            self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_role_assignments').fetchone(),(0,))
        for role,name in [('bri_migrator','custodian-permit.sql'),('bri_migrator','custodian-cancel.sql'),(old.EXECUTOR,'execute.sql')]:
            with self.assertRaises(psycopg.Error):self.run_sql(role,f[name])

if __name__=='__main__':unittest.main()
