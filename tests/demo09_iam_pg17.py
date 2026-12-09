"""Opt-in disposable PostgreSQL 17 predecessor replay; no DSN or network input."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import socket
import tempfile
from unittest import TestCase
from uuid import uuid4

import psycopg

from scripts.demo07.bootstrap import package
from scripts.demo08.customer_iam_install import artifacts, install, verify_predecessor, verify_predecessor_catalog

ROOT = Path(__file__).resolve().parents[1]
BINROOT = Path.home()/'.local/share/bri-tools/postgresql17/root/usr'
AM7 = Path.home()/'.local/share/bri-dev-02-am15'


def run():
    with tempfile.TemporaryDirectory(prefix='demo09-pg17-') as tmp:
        data = str(Path(tmp)/'data')
        def cli(name, *args):
            env = {'PATH':'/usr/bin:/bin', 'LC_ALL':'C', 'HOME':tmp,
                   'LD_LIBRARY_PATH':str(BINROOT/'lib/x86_64-linux-gnu')}
            return subprocess.run([str(BINROOT/'lib/postgresql/17/bin'/name),*args], env=env,
                                  check=True, timeout=30, capture_output=True, text=True)
        cli('initdb','-D',data,'-L',str(BINROOT/'share/postgresql/17'),'--no-locale','--encoding=UTF8','-U','postgres','-A','trust')
        cert, key = str(Path(tmp)/'server.crt'), str(Path(tmp)/'server.key')
        subprocess.run(['/usr/bin/openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',key,'-out',cert],
                       check=True, timeout=15, capture_output=True)
        os.chmod(key,0o600)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port = sock.getsockname()[1]
        cli('pg_ctl','-D',data,'-l',str(Path(tmp)/'log'),'-o',
            f'-k {tmp} -h 127.0.0.1 -p {port} -c ssl=on -c ssl_cert_file={cert} -c ssl_key_file={key}', '-w','start')
        try:
            def conn(role):
                return psycopg.connect(host='localhost', hostaddr='127.0.0.1',port=port, dbname='postgres', user=role, sslmode='verify-full', sslrootcert=cert, gssencmode='disable',autocommit=True)
            with conn('postgres') as owner, conn('postgres') as setup:
                setup.execute('CREATE ROLE supabase_admin NOLOGIN; CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE ROLE service_role NOLOGIN; CREATE ROLE bri_app LOGIN NOINHERIT; CREATE ROLE bri_migrator LOGIN NOINHERIT CONNECTION LIMIT 2; CREATE ROLE bri_customer_admin_api LOGIN NOINHERIT; CREATE SCHEMA bri AUTHORIZATION bri_migrator; CREATE SCHEMA auth AUTHORIZATION supabase_admin; GRANT USAGE ON SCHEMA bri TO bri_app')
                setup.execute('CREATE TABLE auth.users(id uuid PRIMARY KEY,email text,email_confirmed_at timestamptz,raw_app_meta_data jsonb,is_anonymous boolean,deleted_at timestamptz,banned_until timestamptz); REVOKE ALL ON SCHEMA auth FROM PUBLIC; REVOKE ALL ON TABLE auth.users FROM PUBLIC; GRANT USAGE ON SCHEMA public TO anon,authenticated,service_role')
                with conn('bri_migrator') as migration:
                    replay(owner, migration)
        finally:
            cli('pg_ctl','-D',data,'-m','immediate','-w','stop')


def replay(owner, migration):
    owner.execute("SELECT current_setting('server_version_num')::int / 10000")
    manifest = json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text())
    prefix = next(rows for rows in manifest.values() if isinstance(rows,list) and any(isinstance(i,dict) and i.get('source')=='supplemental-reference' for i in rows))
    for row in prefix:
        sql = ((AM7 if row.get('source')=='supplemental-reference' else ROOT)/row['path']).read_bytes()
        assert hashlib.sha256(sql).hexdigest()==row['sha256'],row['path']
        with migration.transaction():
            migration.execute(sql.decode(),prepare=False)
            if row['version'][:4]>='0003':
                for prior in prefix[:2]:
                    migration.execute('UPDATE bri.schema_migrations SET checksum=%s WHERE version=%s AND checksum IS NULL',(prior['sha256'],prior['version']))
                migration.execute('INSERT INTO bri.schema_migrations(version,checksum) VALUES (%s,%s)',(row['version'],row['sha256']))
    assert migration.execute('SELECT bri.am7_prefix_matches(true)').fetchone()==(True,)
    folder = ROOT/'db/iam_changes'
    owner.execute((folder/'0001_owner_identity_reader.sql').read_text(),prepare=False)
    with migration.transaction():
        migration.execute("SELECT set_config('bri.iam_package_digest',%s,true)",(package()['sha256'],))
        migration.execute((folder/'0002_platform_bootstrap.sql').read_text(),prepare=False)
    check = TestCase()
    with check.assertRaisesRegex(RuntimeError,'completed platform installation'):
        verify_predecessor(owner,migration)
    uid = uuid4()
    owner.execute("INSERT INTO auth.users VALUES (%s,'platform@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)",(uid,))
    installation = owner.execute('SELECT installation_id FROM bri.iam_installation').fetchone()[0]
    owner.execute("SELECT bri.bootstrap_platform_admin(%s,%s,'development',%s,'platform@example.invalid')",(installation,package()['project'],uid))
    assert owner.execute('SELECT consumed_at IS NOT NULL FROM bri.iam_installation').fetchone()==(True,)
    assert owner.execute("SELECT NOT EXISTS(SELECT FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) a WHERE p.oid='bri.bootstrap_platform_admin(uuid,text,text,uuid,text)'::regprocedure AND a.grantee='postgres'::regrole AND a.privilege_type='EXECUTE')").fetchone()==(True,)
    verify_predecessor(owner,migration)
    with owner.transaction(force_rollback=True):
        owner.execute('GRANT EXECUTE ON FUNCTION bri.bootstrap_platform_admin(uuid,text,text,uuid,text) TO postgres')
        with check.assertRaisesRegex(RuntimeError,'has not been retired'):
            verify_predecessor(owner,migration)
    for change in ("DELETE FROM bri.schema_migrations WHERE version LIKE '0047_%'",
                   "UPDATE bri.schema_migrations SET checksum=repeat('0',64) WHERE version LIKE '0047_%'",
                   "INSERT INTO bri.schema_migrations(version,checksum) VALUES ('9999_unexpected',repeat('0',64))"):
        with migration.transaction(force_rollback=True):
            migration.execute(change)
            with check.assertRaisesRegex(RuntimeError,'AM7'):
                verify_predecessor(owner,migration)
    files = artifacts()
    owner.execute('GRANT MAINTAIN ON bri.tenants TO bri_customer_admin_api')
    try:
        install(owner,migration,files)
    except psycopg.errors.RaiseException as exc:
        assert 'MAINTAIN' in str(exc), str(exc)
    else:
        raise AssertionError('MAINTAIN grant passed readback')
    assert owner.execute("SELECT to_regprocedure('bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)') IS NULL").fetchone()==(True,)
    owner.execute('DROP FUNCTION bri_iam_owner.customer_identity_matches(uuid,text); REVOKE MAINTAIN ON bri.tenants FROM bri_customer_admin_api')
    install(owner,migration,files)
    print('PostgreSQL 17 AM7 / DEMO-07 / preparation installation passed')


if __name__=='__main__':
    run()
