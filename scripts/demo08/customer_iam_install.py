"""Pinned installation of the customer preparation extension. Never provisions users."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path

from scripts.demo03_readonly_readiness import PROJECT, connect, environment
from scripts.demo07.bootstrap import inspect as inspect_bootstrap

ROOT = Path(__file__).resolve().parents[2]
FILES = ('0003_customer_identity_reader.sql', '0004_prepare_initial_customer_admins.sql',
         '0004_customer_admin_readback.sql')


def artifacts():
    return {name: (ROOT / 'db/iam_changes' / name).read_bytes() for name in FILES}


def manifest(files):
    digests = {name: hashlib.sha256(files[name]).hexdigest() for name in FILES}
    digest = hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()
    return {'project': PROJECT, 'environment': 'development', 'files': digests, 'sha256': digest}


def install(owner, migrator, files):
    for db, role in ((owner, 'postgres'), (migrator, 'bri_migrator')):
        if db.execute('SELECT current_database(),session_user,current_user').fetchone() != ('postgres', role, role):
            raise RuntimeError('Unexpected installation identity')
    state = owner.execute("SELECT to_regprocedure('bri_iam_owner.customer_identity_matches(uuid,text)') IS NOT NULL, "
                          "to_regprocedure('bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)') IS NOT NULL").fetchone()
    if state != (False, False):
        raise RuntimeError('Existing or partial installation: reconcile without retry')
    with owner.transaction():
        owner.execute('SET TRANSACTION READ WRITE')
        owner.execute("SET LOCAL statement_timeout='15s'")
        owner.execute(files[FILES[0]].decode(), prepare=False)
    with migrator.transaction():
        migrator.execute('SET TRANSACTION READ WRITE')
        migrator.execute("SET LOCAL statement_timeout='15s'")
        migrator.execute(files[FILES[1]].decode(), prepare=False)
        migrator.execute(files[FILES[2]].decode(), prepare=False)


def verify_predecessor(owner, migrator):
    if not (owner.pgconn.ssl_in_use and migrator.pgconn.ssl_in_use):
        raise RuntimeError('TLS required')
    verify_predecessor_catalog(owner, migrator)


def verify_predecessor_catalog(owner, migrator):
    if owner.execute("SELECT current_setting('server_version_num')::int / 10000").fetchone() != (17,):
        raise RuntimeError('Expected PostgreSQL 17 development baseline')
    if migrator.execute("SELECT rolcanlogin AND rolconnlimit=2 AND NOT "
                        "(rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolinherit OR rolreplication) "
                        "FROM pg_roles WHERE rolname=current_user").fetchone() != (True,):
        raise RuntimeError('Unexpected migration login privileges')
    state = inspect_bootstrap(owner)
    if not state.get('installed') or not state.get('consumed_at'):
        raise RuntimeError('Expected completed platform installation')
    if migrator.execute('SELECT bri.am7_prefix_matches(true)').fetchone() != (True,):
        raise RuntimeError('Expected exact accepted AM7 prefix')
    reference = json.loads((ROOT / 'architecture/demo04-migration-manifest.json').read_text())
    expected = {item['version']: item['sha256'] for values in reference.values() if isinstance(values, list)
                for item in values if isinstance(item, dict) and item.get('source') == 'supplemental-reference'
                and item.get('version', '').startswith(('0044_', '0045_', '0046_', '0047_'))}
    installed = dict(migrator.execute("SELECT version,checksum FROM bri.schema_migrations WHERE version >= '0044'").fetchall())
    if len(expected) != 4 or installed != expected:
        raise RuntimeError('Expected all four reviewed AM7 ledger checksums')
    if owner.execute("SELECT to_regprocedure('bri.bootstrap_platform_admin(uuid,text,text,uuid,text)') IS NULL OR "
                     "NOT has_function_privilege('bri_app',to_regprocedure('bri.bootstrap_platform_admin(uuid,text,text,uuid,text)'), 'EXECUTE')").fetchone() != (True,):
        raise RuntimeError('Bootstrap must not be callable by the application')
    if owner.execute("SELECT NOT EXISTS(SELECT FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) a "
                     "WHERE p.oid=to_regprocedure('bri.bootstrap_platform_admin(uuid,text,text,uuid,text)') "
                     "AND a.grantee='postgres'::regrole AND a.privilege_type='EXECUTE')").fetchone() != (True,):
        raise RuntimeError('Bootstrap explicit Owner execute grant has not been retired')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    modes.add_parser('package')
    mode = modes.add_parser('install')
    mode.add_argument('--approve-install', required=True)
    args = parser.parse_args()
    files = artifacts()
    package = manifest(files)
    if args.mode == 'package':
        print(json.dumps(package, indent=2))
        return 0
    if not hmac.compare_digest(args.approve_install, package['sha256']) or any(
            name.startswith('PG') or name in ('SSLKEYLOGFILE','LD_PRELOAD','LD_AUDIT') for name in os.environ):
        return 2
    try:
        values = environment()
        with connect(values, 'MIGRATION_DATABASE_URL', 'postgres') as owner, \
             connect(values, 'BRI_MIGRATION_ROLE_DATABASE_URL', 'bri_migrator') as migrator:
            verify_predecessor(owner, migrator)
            install(owner, migrator, files)
    except Exception as exc:
        print(f'STOP ({type(exc).__name__}): keep runtime disabled; reconcile exact database state without automatic retry.')
        return 2
    print('Customer IAM extension installed; effective privileges verified. Runtime remains separately gated.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
