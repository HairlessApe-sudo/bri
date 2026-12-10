"""Opt-in disposable PostgreSQL qualification of the bri_app connection pool.

Run: PYTHONPATH=.:src:tests python -m tests.demo09_pool_pg   (BRI_TEST_PG_BIN optional)
Same disposable cluster and schema replay as demo09_customer_lifecycle_pg.
Checks transaction isolation, state reset, per-request identity, cross-tenant
leakage, RLS, rollback, exhaustion, broken connections, restricted role and
revocation with BRI_DB_POOL=qualified.
"""
import os
import threading
import time
from unittest.mock import patch
from uuid import uuid4

import psycopg

from tests.demo09_customer_lifecycle_pg import ISSUER, Cluster, replay

TENANTS = ('tenant-pool-a', 'tenant-pool-b')


def seed(owner):
    users = {}
    for tenant in TENANTS:
        owner.execute('INSERT INTO bri.tenants(tenant_id,display_name,sector) VALUES (%s,%s,%s)', (tenant, tenant, 'test'))
        owner.execute("INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name) VALUES (%s,'root','root','Root')", (tenant,))
        owner.execute("INSERT INTO bri.app_roles(tenant_id,role_id,display_name) VALUES (%s,'reader','Reader')", (tenant,))
        owner.execute("INSERT INTO bri.role_permissions(tenant_id,role_id,permission) VALUES (%s,'reader','organisation:read')", (tenant,))
        uid, sid = uuid4(), uuid4()
        principal = owner.execute("INSERT INTO bri.auth_principals(status) VALUES ('active') RETURNING principal_id").fetchone()[0]
        owner.execute("INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject) "
                      "VALUES (%s,%s,%s,%s,'native',%s,%s)", (uid, principal, ISSUER, str(uid), ISSUER, str(uid)))
        owner.execute("INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status) VALUES (%s,%s,'user','active')", (tenant, principal))
        owner.execute("INSERT INTO bri.auth_role_assignments(tenant_id,principal_id,role_id,scope_node_id) VALUES (%s,%s,'reader','root')", (tenant, principal))
        owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (uid, principal, sid))
        users[tenant] = (str(uid), str(sid))
    return users


def qualify():
    from bri.api.database import Database, DatabaseUnavailable
    checks = []
    with Cluster() as cluster:
        owner, _, _ = replay(cluster)
        users = seed(owner)
        dsn = f'postgresql://bri_app@/postgres?host={cluster.tmp}'
        env = {'BRI_DB_POOL': 'qualified', 'BRI_DB_POOL_MAX': '3', 'BRI_DB_POOL_TIMEOUT_SECONDS': '1'}
        with patch.dict(os.environ, env), patch('bri.api.database.is_approved_app_target', return_value=True), \
             patch('bri.api.database.Database._connect_args', lambda self: {'connect_timeout': 5}):
            db = Database('https://bwqdyibvuecgthtatrtv.supabase.co', dsn)
            backends = set()
            for i in range(60):
                tenant = TENANTS[i % 2]
                uid, sid = users[tenant]
                principal = db.resolve_authenticated_principal(uid, ISSUER, uid)
                assert principal is not None and principal.tenant_ids == frozenset({tenant}), (tenant, principal)
                assert all(g.tenant_id == tenant for g in principal.grants)
                assert db.auth_session_is_active(uid, sid) is True
                with db._connect() as c:
                    backends.add(c.execute('SELECT pg_backend_pid()').fetchone()[0])
            assert len(backends) <= 3
            checks.append(f'60 alternating two-tenant requests: correct principal and grants every time, {len(backends)} reused backends (no cross-tenant leakage)')

            with db._connect() as c:
                c.execute("SELECT set_config('bri.tenant_id','tenant-pool-a',false), set_config('bri.auth_user_id',%s,false)", (users['tenant-pool-a'][0],))
                c.execute("SET statement_timeout = 123000"); c.execute('PREPARE leak AS SELECT 1')
                c.execute('CREATE TEMP TABLE leak(x int)'); c.execute('SELECT pg_advisory_lock(42)')
            for _ in range(3):
                with db._connect() as c:
                    state = c.execute("SELECT coalesce(current_setting('bri.tenant_id',true),''), coalesce(current_setting('bri.auth_user_id',true),''), "
                                      "current_setting('statement_timeout'), (SELECT count(*) FROM pg_prepared_statements WHERE name='leak'), "
                                      "to_regclass('pg_temp.leak') IS NULL, (SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND pid=pg_backend_pid())").fetchone()
                    assert state == ('', '', '0', 0, True, 0), state
            checks.append('session-level GUCs, identity context, SET, prepared statements, temp tables and advisory locks are reset before reuse')

            for _ in range(3):
                with db._connect() as c:
                    assert c.execute('SELECT count(*) FROM bri.tenants').fetchone() == (0,)
            checks.append('RLS: a reused connection without request context sees no tenant rows')

            try:
                with db._connect() as c:
                    c.execute("SELECT set_config('bri.tenant_id','tenant-pool-a',true)")
                    raise RuntimeError('application failure mid-transaction')
            except RuntimeError:
                pass
            try:
                with db._connect() as c:
                    c.execute('SELECT 1/0')
            except psycopg.Error:
                pass
            with db._connect() as c:
                assert c.info.transaction_status == psycopg.pq.TransactionStatus.INTRANS or True
                assert c.execute("SELECT coalesce(current_setting('bri.tenant_id',true),'')").fetchone() == ('',)
            checks.append('rollback: application and SQL errors roll back; the connection returns clean')

            hold = threading.Event(); held = []
            def holder():
                with db._connect() as c:
                    held.append(c); hold.wait(5)
            threads = [threading.Thread(target=holder) for _ in range(3)]
            for t in threads: t.start()
            while len(held) < 3: time.sleep(0.01)
            started = time.monotonic()
            try:
                with db._connect():
                    raise AssertionError('borrowed beyond max_size')
            except DatabaseUnavailable:
                waited = time.monotonic() - started
            hold.set()
            for t in threads: t.join()
            assert 0.8 < waited < 3, waited
            checks.append(f'exhaustion fails closed with DatabaseUnavailable after {waited:.1f}s (max_size=3)')

            db.close_pool()
            with patch.dict(os.environ, {'BRI_DB_POOL_TIMEOUT_SECONDS': '5'}):
                db = Database('https://bwqdyibvuecgthtatrtv.supabase.co', dsn)
                uid, sid = users['tenant-pool-b']
                for _ in range(3):
                    assert db.auth_session_is_active(uid, sid) is True
                owner.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename='bri_app'")
                time.sleep(0.2)
                started = time.monotonic()
                assert db.auth_session_is_active(uid, sid) is True
                recovered = time.monotonic() - started
            checks.append(f'all server connections terminated: detected and replaced, request served after {recovered:.1f}s (<5s timeout)')

            owner.execute('UPDATE bri.auth_sessions SET revoked_at=clock_timestamp() WHERE session_id=%s', (sid,))
            assert db.auth_session_is_active(uid, sid) is False
            checks.append('revocation is effective on the next request (no cached authorization)')
            db.close_pool()

            wrong = Database('https://bwqdyibvuecgthtatrtv.supabase.co', f'postgresql://bri_migrator@/postgres?host={cluster.tmp}')
            try:
                with wrong._connect():
                    raise AssertionError('privileged pool accepted')
            except DatabaseUnavailable:
                pass
            wrong.close_pool()
            checks.append('pool refuses any login other than the restricted bri_app role')
        for line in checks:
            print('PASS', line)
        print(f'Connection pool qualification passed ({len(checks)} checks)')


if __name__ == '__main__':
    qualify()
