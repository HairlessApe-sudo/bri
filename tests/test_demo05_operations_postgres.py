"""New wrapper rehearsal in a fresh private socket cluster, never hosted."""
import json
import os
import unittest
from scripts.demo05.operations.rollout import ROOT, build_plan
from scripts.demo05.operations.execution import rollout_sql

@unittest.skipUnless(os.getenv('BRI_TEST_PG_BIN'), 'requires existing private PostgreSQL binaries')
class OperationalSQL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_demo04_appointment_postgres import AppointmentPostgres
        AppointmentPostgres.setUpClass.__func__(cls)
        local = cls.local
        cls.local = staticmethod(lambda role, **kw: local(role,options='-c timezone=UTC',**kw))

    def test_owner_then_exact_rollout_and_replay_stop(self):
        from test_demo04_appointment_postgres import AppointmentPostgres
        from scripts.demo04 import owner_appointment as ceremony
        import psycopg
        request, files = AppointmentPostgres.make(self)
        run = lambda role, sql: AppointmentPostgres.run_sql(self, role, sql)
        manifest = json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text())
        ledger = [{'version':r['version'],'checksum':r['sha256']} for r in manifest['baseline']]
        sql = rollout_sql(build_plan(manifest,ledger))
        with self.assertRaises(psycopg.Error):
            run('bri_migrator',sql)
        run('postgres',files['owner-permit.sql'])
        run(ceremony.EXECUTOR,files['execute.sql'])
        run('postgres',files['reconcile.sql'])
        self.apply_cli(ledger)
        with self.local('postgres') as db:
            actual = [{'version':v,'checksum':c} for v,c in db.execute('SELECT version,checksum FROM bri.schema_migrations ORDER BY version').fetchall()]
            self.assertEqual(len(actual),45)
            self.assertEqual(build_plan(manifest,actual)['pending'],[])
            self.assertTrue(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()[0])
        with self.assertRaises(psycopg.Error):
            run('bri_migrator',sql)
        self.onboard_and_recover(actual)

    def apply_cli(self, ledger, extension=None):
        from scripts.demo05.operations import cli, recovery
        from pathlib import Path
        from unittest.mock import patch
        import tempfile,io
        from contextlib import redirect_stdout
        pg_bin = Path(os.environ['BRI_TEST_PG_BIN'])
        with self.local('postgres') as db:
            socket = db.info.host
        env = {k:v for k,v in os.environ.items() if not k.startswith('PG')}
        env.update(PGHOST=socket,PGUSER='postgres',PGDATABASE='postgres',PGPORT='5432')
        with tempfile.TemporaryDirectory(prefix='demo05-cli-') as td:
            root = Path(td)
            with patch.object(recovery,'service_environment',return_value=env):
                recovery.backup(root/'not-read','private-fixture',root/'backup',pg_bin)
            recovery.rehearse(root/'backup',pg_bin)
            with redirect_stdout(io.StringIO()):
                extra = ['--extension',str(extension)] if extension else []
                self.assertEqual(cli.main(['prepare-rollout','--ledger',str(root/'backup/ledger.json'),'--reference-root','/home/black/.local/share/bri-dev-02-am8','--backup',str(root/'backup'),'--out',str(root/'packet')]+extra),0)
            plan = json.loads((root/'packet/plan.json').read_text())
            apply_args = ['apply','--reference-root','/home/black/.local/share/bri-dev-02-am8','--packet',str(root/'packet'),'--service-file',str(root/'not-read'),'--service','private-fixture','--pg-bin',str(pg_bin)]
            with patch.object(cli,'interactive'),patch.object(cli,'service_environment',return_value={**env,'PGUSER':'bri_migrator'}),patch('builtins.input',return_value='no'),redirect_stdout(io.StringIO()):
                with self.assertRaises(ValueError):
                    cli.main(apply_args)
            with self.local('postgres') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM bri.schema_migrations').fetchone()[0],len(ledger))
            approval_digest = cli.rollout_approval(plan,json.loads((root/'packet/backup-binding.json').read_text()),(root/'packet/apply.sql').read_text())
            def fixture_run(argv, target_env):
                import subprocess
                result = subprocess.run(argv,env=target_env,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr.decode())
            with patch.object(cli,'interactive'),patch.object(cli,'service_environment',return_value={**env,'PGUSER':'bri_migrator'}),patch.object(cli,'run_private',fixture_run),patch('builtins.input',return_value='approve schema rollout '+approval_digest),redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(apply_args),0)

    def onboard_and_recover(self, actual):
        from test_demo04_appointment_postgres import AppointmentPostgres
        from scripts.demo04 import owner_appointment as ceremony
        from scripts.demo05.operations import customers
        from scripts.demo05.operations.rollout import ledger_digest, digest
        import psycopg,time
        from uuid import uuid4
        run = lambda role, sql: AppointmentPostgres.run_sql(self, role, sql)
        with self.local('postgres') as db:
            db.execute('CREATE ROLE bri_am7_noordlicht_executor LOGIN NOINHERIT CONNECTION LIMIT 1')
            for tenant, root in [('tenant-synth-noordlicht','org-noordlicht-root'),('tenant-synth-zilvermeer','org-zilvermeer-root')]:
                db.execute("INSERT INTO bri.tenants VALUES (%s,%s,'synthetic')",(tenant,tenant))
                db.execute("INSERT INTO bri.org_nodes VALUES (%s,%s,'municipality','Fictional root')",(tenant,root))
                db.execute('INSERT INTO bri.tenant_admin_policies(tenant_id) VALUES (%s)',(tenant,))
            db.execute('INSERT INTO bri.provider_event_source(issuer) VALUES (%s)',(ceremony.ISSUER,))
            silver_before = self.silver_snapshot(db)
        time.sleep(max(0,int(time.time())+1.02-time.time()))
        now = int(time.time())
        def proof(uid):
            return dict(issuer=ceremony.ISSUER,user=uid,session=str(uuid4()),password=now,totp=now,expires=now+300,token_sha256='e'*64)
        proofs = [proof(ceremony.USER),proof(str(uuid4())),proof(str(uuid4()))]
        with self.local('bri_app') as db:
            db.execute("SELECT set_config('bri.auth_user_id',%s,true)",(ceremony.USER,))
            self.assertIsNotNone(db.execute('SELECT bri.start_security_session(%s,%s,to_timestamp(%s),to_timestamp(%s),%s)',(ceremony.ISSUER,proofs[0]['session'],now,now,uuid4())).fetchone()[0])
        req = customers.make_request(proofs,'fictional-org','fictional-owner',ledger_digest(actual))
        packet = customers.packet(req,'approve Noordlicht native onboarding '+digest(req))
        run('postgres',packet['owner-permit.sql'])
        with self.local('postgres') as db:
            db.execute("CREATE FUNCTION public.demo05_audit_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'fixture audit failure'; END $$")
            db.execute("CREATE TRIGGER demo05_audit_failure BEFORE INSERT ON bri.security_audit_events FOR EACH ROW WHEN (NEW.event_type='platform.am7.onboard') EXECUTE FUNCTION public.demo05_audit_failure()")
        with self.assertRaises(psycopg.Error):
            run(customers.EXECUTOR,packet['execute.sql'])
        with self.local('postgres') as db:
            self.assertEqual(db.execute('SELECT count(*) FROM bri.client_activation').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_tenant_memberships').fetchone()[0],0)
            db.execute('DROP TRIGGER demo05_audit_failure ON bri.security_audit_events')
            db.execute('DROP FUNCTION public.demo05_audit_failure()')
        run(customers.EXECUTOR,packet['execute.sql'])
        run('postgres',packet['reconcile.sql'])
        with self.assertRaises(psycopg.Error):
            run(customers.EXECUTOR,packet['execute.sql'])
        with self.local('postgres') as db:
            self.assertEqual(self.silver_snapshot(db),silver_before)
            self.assertEqual(db.execute("SELECT count(*) FROM bri.governance_eligible WHERE tenant_id='tenant-synth-noordlicht'").fetchone()[0],2)
            self.assertEqual(db.execute('SELECT count(*) FROM bri.auth_role_assignments').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM bri.am7_permit').fetchone()[0],0)
        self.rehearse_dump(actual)

    def silver_snapshot(self, db):
        from psycopg import sql
        names = db.execute("SELECT table_name FROM information_schema.columns WHERE table_schema='bri' AND column_name='tenant_id' ORDER BY table_name").fetchall()
        return {name:db.execute(sql.SQL("SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]'::jsonb) FROM bri.{} t WHERE tenant_id='tenant-synth-zilvermeer'").format(sql.Identifier(name))).fetchone()[0] for name, in names}

    def rehearse_dump(self, ledger):
        from scripts.demo05.operations.recovery import backup, rehearse
        from scripts.demo04.owner_appointment import write_packet
        from scripts.demo05.operations.rollout import canonical, PROJECT
        from hashlib import sha256
        import tempfile,subprocess
        from pathlib import Path
        with tempfile.TemporaryDirectory(prefix='demo05-fixture-backup-') as td:
            directory = Path(td)/'backup'
            pg_bin = Path(os.environ['BRI_TEST_PG_BIN'])
            with self.local('postgres') as db:
                socket = db.info.host
            from unittest.mock import patch
            env = {k:v for k,v in os.environ.items() if not k.startswith('PG')}
            env.update(PGHOST=socket,PGUSER='postgres',PGDATABASE='postgres',PGPORT='5432')
            with patch('scripts.demo05.operations.recovery.service_environment',return_value=env):
                metadata = backup(Path(td)/'not-read','private-fixture',directory,pg_bin)
            self.assertEqual(metadata['ledger'],ledger)
            receipt = rehearse(directory,pg_bin)
            self.assertEqual(receipt['ledger'],ledger)
            self.assertTrue(receipt['isolated_restore'])
