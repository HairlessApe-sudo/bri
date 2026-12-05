"""Opt-in real PG17 application-only archive recovery against a named frozen47 SQL snapshot.

No hosted configuration/credentials or current actively changing backend SQL is read.
"""
import contextlib
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.demo05.operations import recovery
from scripts.demo05.operations.execution import PG17_BIN, pg_environment
from scripts.demo05.operations.rollout import MANIFEST_SHA256, PROJECT

@unittest.skipUnless(os.getenv('DEMO05_PG17_APP_TEST')=='1','explicit private PG17 app snapshot qualification only')
class ApplicationArchive17(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from scripts.db import migrate
        if any(k.startswith('PG') for k in os.environ):
            raise RuntimeError('Unset inherited PostgreSQL overrides before private qualification')
        snapshot_value = os.environ.get('DEMO05_PG17_APP_SNAPSHOT')
        if not snapshot_value:
            raise RuntimeError('Name an exact frozen47 SQL snapshot; do not chase current backend bytes')
        snapshot = Path(snapshot_value).resolve()
        raw = (snapshot/'architecture/demo04-migration-manifest.json').read_bytes()
        if sha256(raw).hexdigest() != MANIFEST_SHA256:
            raise RuntimeError('Frozen original manifest drift')
        manifest = json.loads(raw)
        extension = json.loads((snapshot/'scripts/demo05/hosted-extension.json').read_text())
        reference = Path('/home/black/.local/share/bri-dev-02-am8')
        rows = manifest['baseline']+manifest['prerequisites']+manifest['lane']+extension['append']
        if len(rows) != 47:
            raise RuntimeError('Exactly47 frozen application migrations required')
        sources = {}
        for row in rows:
            root = reference if row.get('source')=='supplemental-reference' else snapshot
            path = root/row['path']
            if sha256(path.read_bytes()).hexdigest() != row['sha256']:
                raise RuntimeError('Frozen SQL source drift')
            sources[row['version']] = path
        stage = tempfile.TemporaryDirectory(prefix='demo05-app17-')
        cls.addClassCleanup(stage.cleanup)
        cls.root = Path(stage.name)
        data,socket = cls.root/'data',cls.root/'socket'
        socket.mkdir(mode=0o700)
        cls.env = pg_environment(PG17_BIN,{'PATH':os.defpath,'HOME':str(cls.root),'LC_ALL':'C.UTF-8'})
        def ctl(program,*args):
            result = subprocess.run([str(PG17_BIN/program),*args],env=cls.env,capture_output=True,check=False)
            if result.returncode:
                raise RuntimeError('Private17 fixture tool failed: '+program+' '+result.stderr.decode(errors='replace'))
        ctl('initdb','-D',str(data),'-U','postgres','--auth-local=trust','--auth-host=reject','--no-locale','-E','UTF8')
        ctl('pg_ctl','-D',str(data),'-l',str(cls.root/'server.log'),'-o',f"-k {socket} -h '' -p 5432 -c unix_socket_permissions=0700 -c timezone=UTC -c jit=off",'-w','start')
        cls.addClassCleanup(ctl,'pg_ctl','-D',str(data),'-m','immediate','-w','stop')
        real_connect = psycopg.connect
        def local(role='postgres',**kwargs):
            return real_connect(host=str(socket),port=5432,user=role,dbname='postgres',passfile=str(cls.root/'no-passfile'),
                                sslmode='disable',gssencmode='disable',options='-c timezone=UTC',**kwargs)
        cls.local = staticmethod(local)
        with local(autocommit=True) as db:
            assert db.execute("SELECT current_setting('server_version_num')::integer/10000,inet_server_addr(),current_setting('listen_addresses')").fetchone()==(17,None,'')
            db.execute('CREATE ROLE bri_migrator LOGIN NOINHERIT CONNECTION LIMIT 2; CREATE ROLE bri_app LOGIN NOINHERIT; CREATE SCHEMA bri AUTHORIZATION bri_migrator')
        staged = cls.root/'db/migrations'
        staged.mkdir(parents=True)
        for row in manifest['baseline']:
            (staged/(row['version']+'.sql')).symlink_to(sources[row['version']])
        dsn = f'postgresql://bri_migrator@db.{PROJECT}.supabase.co:5432/postgres'
        def restricted(supplied,**kwargs):
            assert supplied==dsn
            return local('bri_migrator',**kwargs)
        with patch.object(migrate,'ROOT',cls.root),patch.object(migrate,'env_values',return_value={
            'BRI_ENVIRONMENT':'local','SUPABASE_URL':f'https://{PROJECT}.supabase.co','BRI_MIGRATION_ROLE_DATABASE_URL':dsn}), \
             patch.object(migrate.psycopg,'connect',restricted),contextlib.redirect_stdout(io.StringIO()) as output:
            if migrate.main():
                raise RuntimeError('Private17 baseline replay failed: '+output.getvalue())
        with local(autocommit=True) as db:
            for role in ('bri_csv_intake','bri_csv_worker','bri_xlsx_submitter','bri_xlsx_worker','bri_classification_catalogue','bri_csv_reader','bri_xlsx_reader','bri_xlsx_reviewer'):
                db.execute(f'CREATE ROLE {role} LOGIN NOINHERIT NOBYPASSRLS')
        with local('bri_migrator',autocommit=True) as db:
            for row in manifest['prerequisites']+manifest['lane']+extension['append']:
                with db.transaction():
                    db.execute(sources[row['version']].read_text(),prepare=False)
                    db.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)',(row['version'],row['sha256']))
                    assert db.execute('SELECT bri.am7_prefix_matches(true)').fetchone()==(True,)
        with local(autocommit=True) as db:
            db.execute("CREATE TABLE bri.demo05_archive_probe(id integer PRIMARY KEY,value text NOT NULL); INSERT INTO bri.demo05_archive_probe VALUES(1,'private app recovery probe')")
            for schema in ('auth','storage','extensions'):
                db.execute(f"CREATE SCHEMA {schema}; CREATE TABLE {schema}.provider_only_probe(id integer PRIMARY KEY); INSERT INTO {schema}.provider_only_probe VALUES(1)")
            db.execute('CREATE TABLE public.provider_only_probe(id integer PRIMARY KEY); INSERT INTO public.provider_only_probe VALUES(1)')
            cls.ledger = [dict(version=v,checksum=c) for v,c in db.execute('SELECT version,checksum FROM bri.schema_migrations ORDER BY version').fetchall()]
            assert len(cls.ledger)==47
            assert db.execute(recovery.EXTERNAL_DEPENDENCIES_SQL).fetchone()==([],)
        cls.source_env = {**cls.env,'PGHOST':str(socket),'PGPORT':'5432','PGUSER':'postgres','PGDATABASE':'postgres'}

    def test_application_archive_restores47_and_app_data_without_provider_schemas(self):
        import psycopg
        out = self.root/'positive-backup'
        with patch.object(recovery,'service_environment',return_value=self.source_env):
            metadata = recovery.backup(self.root/'not-read','private17',out,PG17_BIN)
        self.assertEqual(metadata['server_major'],17)
        self.assertEqual(metadata['archive_scope'],recovery.APPLICATION_ARCHIVE_SCOPE)
        inventory = subprocess.run([str(PG17_BIN/'pg_restore'),'--list',str(out/'backup.dump')],env=self.env,capture_output=True,check=False)
        self.assertEqual(inventory.returncode,0)
        self.assertIn(b'demo05_archive_probe',inventory.stdout)
        self.assertNotIn(b'provider_only_probe',inventory.stdout)
        observed = []
        real_connect = psycopg.connect
        def observe(**kwargs):
            db = real_connect(**kwargs)
            try:
                if kwargs.get('dbname')=='recovery':
                    self.assertEqual(db.execute('SELECT * FROM bri.demo05_archive_probe').fetchall(),[(1,'private app recovery probe')])
                    self.assertEqual(db.execute('SELECT bri.am7_prefix_matches(true)').fetchone(),(True,))
                    self.assertEqual(db.execute("SELECT EXISTS(SELECT FROM pg_namespace WHERE nspname IN ('auth','storage','extensions')),to_regclass('public.provider_only_probe')").fetchone(),(False,None))
                    observed.append('actual17 app row, exact prefix and provider exclusions verified')
                return db
            except BaseException:
                db.close()
                raise
        def fixture_run(argv,env):
            result = subprocess.run(argv,env=pg_environment(Path(argv[0]).parent,env),capture_output=True,check=False)
            self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))
        with patch.object(psycopg,'connect',observe),patch.object(recovery,'run_private',fixture_run):
            receipt = recovery.rehearse(out,PG17_BIN)
        self.assertEqual(len(observed),1)
        self.assertEqual(receipt['ledger'],self.ledger)
        recovery.validate_archive_scope(metadata,receipt)
        self.assertTrue(receipt['isolated_restore'])

    def test_external_fk_blocks_app_only_backup_before_any_archive(self):
        with self.local(autocommit=True) as db:
            db.execute('CREATE TABLE bri.demo05_external_dependency(id integer REFERENCES public.provider_only_probe(id))')
        out = self.root/'must-not-exist'
        try:
            with patch.object(recovery,'service_environment',return_value=self.source_env):
                with self.assertRaisesRegex(ValueError,'external archive dependencies'):
                    recovery.backup(self.root/'not-read','private17',out,PG17_BIN)
            self.assertFalse(out.exists())
        finally:
            with self.local(autocommit=True) as db:
                db.execute('DROP TABLE bri.demo05_external_dependency')
