"""Opt-in, project-pinned hosted read-only readiness; never authenticates a user.

Uses the existing root environment in memory. No owner credential or connection,
DDL, DML, session creation, permit issuance or appointment is supported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
from urllib.parse import parse_qs, unquote, urlsplit

import psycopg
from psycopg import sql

PROJECT = 'bwqdyibvuecgthtatrtv'
ROOT_ENV = Path('/mnt/c/Users/black/Documents/BRS/BRI/.env.local')
CA = Path('/mnt/c/Users/black/Downloads/prod-ca-2021.crt')
ROOT = Path(__file__).resolve().parents[1]


def environment():
    values = {}
    for raw in ROOT_ENV.read_text().splitlines():
        line = raw.strip().removeprefix('export ').strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in '\"\'':
                value = value[1:-1]
            values[key.strip()] = value
    assert values['SUPABASE_URL'].rstrip('/') == f'https://{PROJECT}.supabase.co'
    return values


def connect(values, key, role):
    u = urlsplit(values[key])
    q = parse_qs(u.query, keep_blank_values=True)
    assert u.scheme in ('postgres', 'postgresql') and u.path == '/postgres'
    assert not u.fragment and u.port == 5432
    assert set(q) <= {'sslmode', 'sslrootcert'} and all(len(v) == 1 for v in q.values())
    assert q.get('sslrootcert', [str(CA)]) == [str(CA)] and CA.is_file()
    assert q.get('sslmode', ['require'])[0] in ('require', 'verify-ca', 'verify-full')
    assert u.hostname in (f'db.{PROJECT}.supabase.co', 'aws-1-eu-west-1.pooler.supabase.com')
    expected = role if u.hostname.startswith('db.') else f'{role}.{PROJECT}'
    assert unquote(u.username or '') == expected
    # Explicit connection parameters ignore inherited libpq credentials/options.
    return psycopg.connect(host=u.hostname, port=5432, dbname='postgres', user=expected,
        password=unquote(u.password or ''), sslmode='verify-full', sslrootcert=str(CA),
        sslcertmode='disable', gssencmode='disable', passfile=os.devnull,
        connect_timeout=12, options='-c default_transaction_read_only=on', autocommit=True)


def setup(c, role):
    c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
    c.execute("SET LOCAL statement_timeout='5s'")
    assert c.pgconn.ssl_in_use
    assert c.execute("SELECT current_database(),session_user,current_user,current_setting('server_version_num'),current_setting('transaction_read_only')").fetchone() == ('postgres', role, role, '170011', 'on')


def inspect(values, sql_reference=None):
    result = {'project': PROJECT, 'server_version': '17.11', 'tls': 'verify-full', 'read_only': True}
    with connect(values, 'DATABASE_URL', 'bri_app') as c, c.transaction():
        setup(c, 'bri_app')
        flags = c.execute("SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolinherit,rolcanlogin,rolreplication FROM pg_roles WHERE rolname=current_user").fetchone()
        assert flags == (False, False, False, False, False, True, False)
        assert c.execute('SELECT count(*) FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname=current_user)').fetchone() == (0,)
        unbound = {}
        for name in ('auth_identity_links', 'auth_principals', 'platform_superadmins', 'auth_tenant_memberships', 'auth_sessions'):
            count = c.execute(sql.SQL('SELECT count(*) FROM bri.{}').format(sql.Identifier(name))).fetchone()[0]
            assert count == 0
            unbound[name] = count
        result['unbound_rls_counts_not_global_absence'] = unbound
        sig = 'bri.read_am7_noordlicht_status(uuid,uuid,text,uuid)'
        assert c.execute("SELECT has_function_privilege(current_user,%s,'EXECUTE'),has_function_privilege(current_user,'bri.am7_execute(uuid,jsonb)','EXECUTE')", (sig,)).fetchone() == (True, False)
        # No identity GUCs are bound. A fixed synthetic request cannot gain authority.
        try:
            with c.transaction():
                row = c.execute('SELECT bri.read_am7_noordlicht_status(%s,%s,%s,%s)',
                    ('00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000002',
                     f'https://{PROJECT}.supabase.co/auth/v1', '00000000-0000-4000-8000-000000000001')).fetchone()
                assert row is None, 'unbound reader unexpectedly returned data'
                result['unbound_status_denial'] = 'zero rows (RETURNS TABLE)'
        except psycopg.Error as exc:
            assert exc.sqlstate == '42501'
            result['unbound_status_denial'] = exc.sqlstate
        for name in ('client_activation', 'governance_eligible', 'am7_permit'):
            try:
                with c.transaction():
                    c.execute(sql.SQL('SELECT * FROM bri.{} LIMIT 0').format(sql.Identifier(name)))
            except psycopg.errors.InsufficientPrivilege:
                continue
            raise AssertionError('direct protected relation unexpectedly readable')
        result['restricted_app'] = 'ready; no role membership or elevated flags; protected direct reads denied'
    with connect(values, 'BRI_MIGRATION_ROLE_DATABASE_URL', 'bri_migrator') as c, c.transaction():
        setup(c, 'bri_migrator')
        rows = c.execute('SELECT version,checksum FROM bri.schema_migrations ORDER BY version').fetchall()
        known = {p.stem: hashlib.sha256(p.read_bytes()).hexdigest() for folder in ('db/migrations', 'db/identity_changes') for p in (ROOT / folder).glob('*.sql')}
        reference = {} if sql_reference is None else {p.stem: hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(sql_reference).glob('*.sql')}
        matched, absent, supplemental = [], [], []
        for version, checksum in rows:
            if version not in known:
                if version in reference:
                    assert checksum == reference[version], 'supplemental checksum mismatch'
                    supplemental.append(version)
                else:
                    absent.append(version)
            else:
                assert checksum == known[version], 'installed checksum mismatch'
                matched.append(version)
        assert len(rows) == 33
        result['ledger'] = {'count': len(rows), 'matching_checkout': matched, 'matching_supplemental_reference': supplemental, 'absent_from_checkout_and_reference': absent}
        result['relations'] = c.execute("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='bri' AND relkind IN ('r','p') ORDER BY relname").fetchall()
        assert all(r[1] and r[2] for r in result['relations'] if r[0] != 'schema_migrations')
        result['native_authority_global_state'] = 'not queried: migrator is not an authorized unrestricted owner reader; unbound zero is not absence'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', required=True, choices=[PROJECT])
    parser.add_argument('--sql-reference', type=Path, help='Read-only supplemental installed SQL reference directory')
    args = parser.parse_args()
    assert args.project == PROJECT
    logging.disable(sys.maxsize)
    os.environ.pop('SSLKEYLOGFILE', None)
    try:
        print(json.dumps(inspect(environment(), args.sql_reference), indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({'status': 'STOP', 'type': type(exc).__name__, 'sqlstate': getattr(exc, 'sqlstate', None)}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
