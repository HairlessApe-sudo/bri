"""Isolated PG16, restricted logins and real POSIX-volume tracer bullets."""
import os
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

import psycopg
import test_csv_intake_postgres as csv_pg
import test_xlsx_intake_postgres as xlsx_pg

ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = ROOT / 'scripts/demo05/migrations/0049_hosted_ingestion_boundary.sql'


def install_boundary(cls, fmt):
    with cls.connect('postgres') as db:
        # The accepted fixtures explicitly enable old routines. New hosted
        # runtime must demonstrably NOT retain those fixture-only grants.
        routines = csv_pg.INTAKE + csv_pg.WORKER if fmt == 'csv' else xlsx_pg.SUBMITTER + xlsx_pg.WORKER
        existing_roles = ('bri_csv_intake', 'bri_csv_worker') if fmt == 'csv' else ('bri_xlsx_submitter','bri_xlsx_worker')
        for routine in routines:
            for role in existing_roles:
                db.execute(f'REVOKE ALL ON FUNCTION {routine} FROM {role}')
        for role in ('bri_csv_intake','bri_csv_worker','bri_xlsx_submitter','bri_xlsx_worker','bri_xlsx_reviewer','bri_csv_reader','bri_classification_catalogue'):
            if not db.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', (role,)).fetchone():
                db.execute(f'CREATE ROLE {role} LOGIN NOINHERIT')
                db.execute(f'GRANT USAGE ON SCHEMA bri TO {role}')
    with cls.connect('bri_migrator') as db:
        db.execute(PROPOSAL.read_text())


@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'), 'requires isolated PostgreSQL 16')
class HostedCsvSqlTests(unittest.TestCase):
    connect = csv_pg.CsvIntakePostgresTests.__dict__['connect']
    setUp = csv_pg.CsvIntakePostgresTests.setUp

    @classmethod
    def setUpClass(cls):
        csv_pg.CsvIntakePostgresTests.setUpClass.__func__(cls)
        install_boundary(cls, 'csv')

    def tearDown(self):
        with self.connect('bri_migrator') as db:
            db.execute('DELETE FROM bri.hosted_worker_tenants WHERE tenant_id IN (%s,%s)',(self.tenant,self.foreign))

    def test_role_check_rejects_lookalike_provider_membership_when_provider_grantor_is_absent(self):
        from bri.api.database import DatabaseUnavailable
        from bri.hosted_ingestion.repository import Commands
        with self.connect('postgres') as db:
            self.assertEqual(db.execute("SELECT 1 FROM pg_roles WHERE rolname='supabase_admin'").fetchone(),None)
            db.execute('GRANT bri_csv_worker TO postgres WITH ADMIN TRUE, INHERIT FALSE, SET FALSE')
        try:
            with self.assertRaises(DatabaseUnavailable):
                Commands(lambda:self.connect('bri_csv_worker'),'bri_csv_worker').call('next_job',('csv',))
        finally:
            with self.connect('postgres') as db:
                db.execute('REVOKE bri_csv_worker FROM postgres')

    def test_runtime_refuses_old_fixture_execute_even_when_role_flags_are_restricted(self):
        from bri.api.database import DatabaseUnavailable
        from bri.hosted_ingestion.repository import Commands
        with self.connect('postgres') as db:
            db.execute('GRANT EXECUTE ON FUNCTION bri.csv_claim(uuid,uuid) TO bri_csv_worker')
        try:
            with self.assertRaises(DatabaseUnavailable):
                Commands(lambda:self.connect('bri_csv_worker'),'bri_csv_worker').call('next_job',('csv',))
        finally:
            with self.connect('postgres') as db:
                db.execute('REVOKE EXECUTE ON FUNCTION bri.csv_claim(uuid,uuid) FROM bri_csv_worker')

    def test_native_signed_http_reservation_volume_and_status(self):
        import httpx
        from bri.api.authentication import SupabaseTokenVerifier
        from bri.hosted_ingestion.app import create_app
        from bri.hosted_ingestion.storage import PrivateVolume
        from test_authentication import make_token, auth_server_response
        from test_csv_intake_api import StagedCsvPostgres
        _, uid, sid = self.actors[2]
        client_auth = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: auth_server_response(req,user_id=str(uid))), trust_env=False)
        verifier = SupabaseTokenVerifier('https://bwqdyibvuecgthtatrtv.supabase.co','synthetic',client=client_auth)
        headers = {'Authorization': 'Bearer ' + make_token(sub=str(uid),session_id=str(sid)),
                   'Content-Type':'text/csv','X-Node-ID':'team','Idempotency-Key':str(uuid4())}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for fmt in ('csv','xlsx'):
                (root/fmt).mkdir(mode=0o700)
            volume=PrivateVolume(root,approved=True)
            app = create_app(enabled=True, identity_scope=lambda:self.connect('bri_app'),
                csv_scope=lambda:self.connect('bri_csv_intake'),
                xlsx_scope=lambda:self.connect('bri_xlsx_submitter'),
                verifier=verifier, volume=volume)
            with StagedCsvPostgres.loopback_reader(self,app) as client:
                response = client.post('/v1/sources/csv',headers=headers,content=b'a\nb\n')
                self.assertEqual(response.status_code,202,response.text)
                data=response.json()
                self.assertEqual(set(data),{'id','state'})
                self.assertEqual(data['state'],'ready')
                self.assertEqual(client.post('/v1/sources/csv',headers=headers,content=b'a\nb\n').json(),data)
                self.assertEqual(client.get('/v1/sources/csv/'+data['id'],headers={'Authorization':headers['Authorization']}).json(),data)
                self.assertEqual(client.post('/v1/sources/csv',headers={**headers,'X-Tenant-ID':self.foreign},content=b'a\nb\n').status_code,400)
                self.assertEqual(client.get('/v1/worker/dispatch').status_code,404)
                self.assertEqual(client.get('/v1/originals/'+data['id']).status_code,404)
                with self.connect('bri_migrator') as db:
                    db.execute("INSERT INTO bri.hosted_worker_tenants VALUES ('bri_csv_worker',%s)",(self.tenant,))
                from test_demo05_hosted_xlsx import run_isolated_worker
                self.assertEqual(run_isolated_worker(self,'csv',directory),{'status':'completed'})
                self.assertEqual(client.get('/v1/sources/csv/'+data['id'],headers={'Authorization':headers['Authorization']}).json(),
                                 {'id':data['id'],'state':'proposed'})
                retry_headers={**headers,'Idempotency-Key':str(uuid4())}
                with self.connect('postgres') as db:
                    db.execute("""CREATE FUNCTION bri.demo05_fail_ready() RETURNS trigger LANGUAGE plpgsql AS $$
                       BEGIN IF NEW.event='ready' THEN RAISE EXCEPTION 'synthetic ready audit failure'; END IF;
                       RETURN NEW; END $$;
                       CREATE CONSTRAINT TRIGGER demo05_ready_failure AFTER INSERT ON bri.csv_audit_events
                       DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION bri.demo05_fail_ready()""")
                try:
                    failed=client.post('/v1/sources/csv',headers=retry_headers,content=b'a\nb\n')
                    self.assertEqual(failed.status_code,503,failed.text)
                    self.assertEqual(failed.json(),{'detail':'Intake unavailable'})
                    with self.connect('postgres') as db:
                        reserved=db.execute('SELECT job_id,state,object_key FROM bri.csv_jobs WHERE request_key=%s',
                                            (UUID(retry_headers['Idempotency-Key']),)).fetchone()
                        self.assertEqual(reserved[1],'creating')
                    # Ambiguous storage/ready failures retain original for exact-key recovery.
                    self.assertEqual(volume.csv.read_verified(self.tenant,str(reserved[2]),sha256(b'a\nb\n').hexdigest(),4),b'a\nb\n')
                finally:
                    with self.connect('postgres') as db:
                        db.execute('DROP TRIGGER demo05_ready_failure ON bri.csv_audit_events; DROP FUNCTION bri.demo05_fail_ready()')
                recovered=client.post('/v1/sources/csv',headers=retry_headers,content=b'a\nb\n')
                self.assertEqual(recovered.status_code,202,recovered.text)
                self.assertEqual(recovered.json(),{'id':str(reserved[0]),'state':'ready'})
                with self.connect('postgres') as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM bri.csv_jobs WHERE request_key=%s',
                                    (UUID(retry_headers['Idempotency-Key']),)).fetchone(),(1,))
                storage_headers={**headers,'Idempotency-Key':str(uuid4())}
                (root/'csv').chmod(0o000)
                try:
                    storage_failure=client.post('/v1/sources/csv',headers=storage_headers,content=b'a\nb\n')
                    self.assertEqual(storage_failure.status_code,503,storage_failure.text)
                    with self.connect('postgres') as db:
                        storage_job=db.execute('SELECT job_id,state FROM bri.csv_jobs WHERE request_key=%s',
                            (UUID(storage_headers['Idempotency-Key']),)).fetchone()
                        self.assertEqual(storage_job[1],'creating')
                finally:
                    (root/'csv').chmod(0o700)
                storage_recovered=client.post('/v1/sources/csv',headers=storage_headers,content=b'a\nb\n')
                self.assertEqual(storage_recovered.status_code,202,storage_recovered.text)
                self.assertEqual(storage_recovered.json(),{'id':str(storage_job[0]),'state':'ready'})

    def test_worker_selector_and_claim_deny_unenrolled_foreign_tenant(self):
        from bri.hosted_ingestion.repository import Commands
        actor,uid,sid=self.foreign_actors[2]
        intake=Commands(lambda:self.connect('bri_csv_intake'),'bri_csv_intake')
        worker=Commands(lambda:self.connect('bri_csv_worker'),'bri_csv_worker')
        row=intake.call('csv_submit',(self.foreign,actor,sid,csv_pg.ISSUER,'team',uuid4(),
                         sha256(b'a\nb\n').hexdigest(),len(b'a\nb\n'),uuid4()),tenant=self.foreign,uid=str(uid))
        job=row[0]
        intake.call('csv_mark_ready',(self.foreign,actor,sid,csv_pg.ISSUER,job,uuid4()),tenant=self.foreign,uid=str(uid))
        with self.connect('bri_migrator') as db:
            db.execute("INSERT INTO bri.hosted_worker_tenants VALUES ('bri_csv_worker',%s)",(self.tenant,))
        # Other tests have operator enrollments in this cluster; revoke those in
        # this disposable fixture so this assertion covers exact selected scope.
            db.execute("DELETE FROM bri.hosted_worker_tenants WHERE tenant_id<>%s",(self.tenant,))
        self.assertEqual(worker.call('next_job',('csv',)),(None,))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            worker.call('csv_claim',(job,uuid4()))
        with self.connect('postgres') as db:
            self.assertEqual(db.execute('SELECT state,attempt FROM bri.csv_jobs WHERE job_id=%s',(job,)).fetchone(),('ready',0))

    def test_scoped_wrapper_volume_and_worker_complete_without_old_execute(self):
        from bri.hosted_ingestion.repository import Commands
        from bri.hosted_ingestion.storage import PrivateVolume
        from bri.hosted_ingestion.worker import Worker
        actor, uid, sid = self.actors[2]
        intake = Commands(lambda: self.connect('bri_csv_intake'), 'bri_csv_intake')
        worker = Commands(lambda: self.connect('bri_csv_worker'), 'bri_csv_worker')
        with self.connect('bri_csv_intake') as db:
            self.assertEqual(db.execute("SELECT has_function_privilege(current_user,'bri.csv_submit(text,uuid,uuid,text,text,uuid,text,integer,uuid)','EXECUTE')").fetchone(), (False,))
        raw = b'field\nfictional\n'
        args = (self.tenant, actor, sid, csv_pg.ISSUER, 'team', uuid4(), sha256(raw).hexdigest(), len(raw), uuid4())
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for fmt in ('csv','xlsx'):
                (root / fmt).mkdir(mode=0o700)
            volume = PrivateVolume(root, approved=True)
            row = intake.call('csv_submit', args, tenant=self.tenant, uid=str(uid))
            job, state, key = row
            self.assertEqual(state, 'creating')
            # Missing/partial object is never marked ready by the worker.
            self.assertEqual(Worker(volume, worker, 'csv').once(), 'idle')
            volume.csv.install(self.tenant, str(key), raw)
            ready = intake.call('csv_mark_ready', (self.tenant, actor, sid, csv_pg.ISSUER, job, uuid4()), tenant=self.tenant, uid=str(uid))
            self.assertEqual(ready, ('ready',))
            # Enrollment is operator-owned and exact tenant, absent means no jobs.
            self.assertEqual(Worker(volume, worker, 'csv').once(), 'idle')
            with self.connect('bri_migrator') as db:
                db.execute("INSERT INTO bri.hosted_worker_tenants VALUES ('bri_csv_worker',%s)", (self.tenant,))
            from test_demo05_hosted_xlsx import run_isolated_worker
            self.assertEqual(run_isolated_worker(self,'csv',directory), {'status':'completed'})
            self.assertEqual(Worker(volume, worker, 'csv').once(), 'idle')
            self.assertEqual(volume.csv.read_verified(self.tenant, str(key), sha256(raw).hexdigest(),len(raw)), raw)
            # A committed claim survives controller loss. Until its lease expires
            # another process cannot claim; after expiry it receives a new fence.
            next_args=(*args[:5],uuid4(),*args[6:])
            second,_,second_key=intake.call('csv_submit',next_args,tenant=self.tenant,uid=str(uid))
            volume.csv.install(self.tenant,str(second_key),raw)
            intake.call('csv_mark_ready',(self.tenant,actor,sid,csv_pg.ISSUER,second,uuid4()),tenant=self.tenant,uid=str(uid))
            claim=worker.call('csv_claim',(second,uuid4()))
            self.assertEqual(claim[-1],1)
            self.assertEqual(run_isolated_worker(self,'csv',directory),{'status':'idle'})
            with self.connect('postgres') as db:
                db.execute("UPDATE bri.csv_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE job_id=%s",(second,))
            self.assertEqual(run_isolated_worker(self,'csv',directory),{'status':'completed'})
            with self.connect('postgres') as db:
                self.assertEqual(db.execute('SELECT state,attempt FROM bri.csv_jobs WHERE job_id=%s',(second,)).fetchone(),('proposed',2))
            # Old parser output cannot overwrite completion or append lineage.
            from bri.ingestion.csv_intake import extract_bounded_csv
            extracted=extract_bounded_csv(raw)
            self.assertEqual(worker.call('csv_complete',(second,1,extracted.text,extracted.extracted_sha256,
                              extracted.first_line,extracted.last_line,uuid4())),('stale',))
        with self.connect('postgres') as db:
            self.assertEqual(db.execute('SELECT state,attempt FROM bri.csv_jobs WHERE job_id=%s',(job,)).fetchone(),('proposed',1))
            for table in ('validated_knowledge','knowledge_record_access','knowledge_version_access'):
                self.assertEqual(db.execute(f'SELECT count(*) FROM bri.{table} WHERE tenant_id=%s',(self.tenant,)).fetchone(),(0,))
        with self.connect('bri_csv_worker') as db:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute('SELECT * FROM bri.hosted_worker_tenants')
            db.rollback()
            self.assertEqual(db.execute("SELECT has_function_privilege(current_user,'bri.csv_claim(uuid,uuid)','EXECUTE')").fetchone(),(False,))
