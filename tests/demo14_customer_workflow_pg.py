"""DEMO-14 Release 1: end-to-end customer administration workflow on a disposable PostgreSQL.

Real API (create_app) + real bri_app Database + real dedicated customer administration login + the installed
packages (core 0005-0008, 0009) + db/iam_changes/0010. Only the Supabase token verifier is replaced: it returns
the identity the provider would sign (aal2 + TOTP, provider event times).

  1. platform administrator signs in (session start) and opens the platform workspace
  2. creates a customer
  3. keeps the platform workspace with the same session (no forced sign-out)
  4. sees the customer in the directory
  5. opens the new customer (detail, structure)
  6. signs out, cannot use the old session, signs in again and continues
  7. holds no customer membership; customer data stays isolated (platform and customer administrators)
  8. prepares two administrators, they confirm, the customer is activated

Before 0010 it also replays the production state of 14 Dec 2026 (customer created by the 0006 function with the
automatic creator membership) and verifies that 0010 retires that membership with the audit history kept.

Run: PYTHONPATH=.:src:tests python -m tests.demo14_customer_workflow_pg   (BRI_AM7_REFERENCE_DIR for real AM7)
"""
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tests')]

from tests.demo09_customer_lifecycle_pg import ISSUER, REAL_AM7, Cluster, replay  # noqa: E402

FOLDER = ROOT / 'db/iam_changes'
URL = 'postgresql://bri_customer_admin_api@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=verify-full'
ENV = {'BRI_CUSTOMER_DIRECTORY': 'qualified', 'BRI_CUSTOMER_LIFECYCLE': 'qualified', 'BRI_PLATFORM_INSIGHT': 'qualified',
       'BRI_CUSTOMER_ADMIN_DATABASE_URL': URL}
AUTH = {'Authorization': 'Bearer valid-supabase-token'}


class Verifier:
    """Stands in for Supabase token verification only."""
    def __init__(self):
        self.identity = None

    async def verify(self, token):
        from bri.api.authentication import AuthenticationRejected
        if token != 'valid-supabase-token' or self.identity is None:
            raise AuthenticationRejected('invalid')
        return self.identity


def sign_in(verifier, uid, sid=None):
    """A fresh provider sign-in: new session, password then TOTP now (provider event times)."""
    from bri.api.authentication import AuthenticatedIdentity
    sid = sid or uuid4()
    identity = AuthenticatedIdentity(str(uid), str(sid), ISSUER, 'aal2', ('password', 'totp'))
    now = int(time.time())
    object.__setattr__(identity, 'primary_authenticated_at', now)
    object.__setattr__(identity, 'totp_authenticated_at', now)
    verifier.identity = identity
    return sid


def install_0009_0010(migration):
    with migration.transaction():
        migration.execute((FOLDER / '0009_platform_customer_insight.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0009_platform_customer_insight_readback.sql').read_text(), prepare=False)


def install_0010(migration):
    with migration.transaction():
        migration.execute((FOLDER / '0010_platform_customer_authority.sql').read_text(), prepare=False)
    # Effective ACL of the dedicated login after the extension: the latest full readback (0009).
    migration.execute((FOLDER / '0009_platform_customer_insight_readback.sql').read_text(), prepare=False)


def qualify():
    from fastapi.testclient import TestClient
    from bri.api.app import ApiSettings, create_app
    from bri.api.database import Database
    # The platform workspace is confirmed by the original AM7 reader (as hosted): it needs the AM7 artifacts.
    assert REAL_AM7, 'requires the original AM7 artifacts (BRI_AM7_REFERENCE_DIR, or the binding qualification)'
    checks = []
    with Cluster() as cluster:
        owner, migration, platform_uid = replay(cluster)
        install_0009_0010(migration)
        owner.execute('INSERT INTO bri.provider_event_source(issuer) VALUES (%s)', (ISSUER,))
        actor = owner.execute('SELECT principal_id FROM bri.iam_installation').fetchone()[0]
        dedicated = cluster.connect('bri_customer_admin_api')
        now = lambda: owner.execute('SELECT clock_timestamp()').fetchone()[0]

        # --- Production state of 14 Dec 2026: a customer created by the 0006 function (creator membership) ---
        sid = uuid4()
        owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (platform_uid, actor, sid))
        dedicated.execute('SELECT bri.create_platform_customer(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                          ('tenant-brs', 'Black Raven Studios', 'internal-development', 'Black Raven Studios',
                           platform_uid, sid, ISSUER, now(), uuid4()))
        assert owner.execute("SELECT count(*) FROM bri.auth_tenant_memberships WHERE principal_id=%s", (actor,)).fetchone() == (1,)
        assert owner.execute('SELECT revoked_at IS NOT NULL FROM bri.auth_sessions WHERE session_id=%s', (sid,)).fetchone() == (True,)
        audit_before = owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE tenant_id='tenant-brs'").fetchone()[0]
        checks.append('pre-0010 production state reproduced: creator membership in tenant-brs, creator session ended')

        install_0010(migration)
        assert owner.execute("SELECT count(*) FROM bri.auth_tenant_memberships WHERE principal_id=%s", (actor,)).fetchone() == (0,)
        assert owner.execute("SELECT count(*) FROM bri.auth_role_assignments WHERE principal_id=%s", (actor,)).fetchone() == (0,)
        audit_after = owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE tenant_id='tenant-brs'").fetchone()[0]
        assert owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE tenant_id='tenant-brs' "
                             "AND event_type='platform.tenant.created'").fetchone() == (1,)
        assert audit_after >= audit_before + 1, (audit_before, audit_after)  # retirement recorded, nothing removed
        assert owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE event_type='auth.access.changed' "
                             "AND subject_principal_id=%s", (actor,)).fetchone()[0] >= 1
        checks.append('0010 retires the automatic creator membership and assignment; creation audit kept, retirement audited')

        # --- End to end through the real API ---
        verifier = Verifier()
        settings = ApiSettings(environment='hosted-development', auth_mode='supabase', dev_auth_enabled=False,
                               supabase_url='https://bwqdyibvuecgthtatrtv.supabase.co',
                               supabase_publishable_key='sb_publishable_test_only')
        app_dsn = f'postgresql://bri_app@/postgres?host={cluster.tmp}'
        real_connect = psycopg.connect

        def routed_connect(*args, **kwargs):  # the sealed hosted URL goes to the local dedicated login
            if args and args[0] == URL:
                return real_connect(host=cluster.tmp, dbname='postgres', user='bri_customer_admin_api')
            return real_connect(*args, **kwargs)
        with patch.dict(os.environ, ENV), \
             patch('bri.api.database.is_approved_app_target', return_value=True), \
             patch('bri.api.database.Database._connect_args', lambda self: {'connect_timeout': 5}), \
             patch('psycopg.connect', side_effect=routed_connect):
            database = Database('https://bwqdyibvuecgthtatrtv.supabase.co', app_dsn)
            client = TestClient(create_app(settings=settings, database=database, token_verifier=verifier),
                                client=('127.0.0.1', 51000))

            # 1. sign in, platform workspace (the AM7 reader confirms it again: no customer membership)
            time.sleep(2.1)  # provider sign-in strictly after the retirement cutoff
            sid = sign_in(verifier, platform_uid)
            r = client.post("/v1/auth/session", headers=AUTH); assert r.status_code == 201, r.text
            r = client.get('/v1/me/workspaces', headers=AUTH)
            assert r.status_code == 200 and r.json()['workspace'] == 'platform', r.text
            assert database.read_noordlicht_status(str(platform_uid), str(sid), ISSUER, str(actor)) is not None
            checks.append('1. platform administrator signs in; platform workspace confirmed by the AM7 reader again')

            # 2. create
            body = {'tenant_id': 'tenant-e2e-gemeente', 'display_name': 'Gemeente E2E', 'sector': 'municipality',
                    'root_name': 'Gemeente E2E'}
            r = client.post('/v1/platform/customers', json=body, headers=AUTH)
            assert r.status_code == 201, r.text
            assert r.json() == {'tenant_id': 'tenant-e2e-gemeente', 'status': 'created', 'reauthentication_required': False}, r.json()
            checks.append('2. customer created (201), no re-authentication required')

            # 3. same session continues
            assert owner.execute('SELECT revoked_at FROM bri.auth_sessions WHERE session_id=%s', (sid,)).fetchone() == (None,)
            r = client.get('/v1/me/workspaces', headers=AUTH)
            assert r.status_code == 200 and r.json()['workspace'] == 'platform', r.text
            checks.append('3. same session still active; platform workspace still 200')

            # 4. directory
            r = client.get('/v1/platform/customers', headers=AUTH)
            assert r.status_code == 200, r.text
            listed = {row['tenant_id']: row for row in r.json()}
            assert {'tenant-brs', 'tenant-e2e-gemeente'} <= set(listed), listed
            assert listed['tenant-e2e-gemeente']['activated'] is False and listed['tenant-e2e-gemeente']['required_administrators'] == 2
            checks.append('4. directory lists the new and the earlier customer (not activated, 0/2)')

            # 5. open the customer
            r = client.get('/v1/platform/customers/tenant-e2e-gemeente', headers=AUTH)
            assert r.status_code == 200 and r.json()['tenant_id'] == 'tenant-e2e-gemeente', r.text
            r = client.get('/v1/platform/customers/tenant-e2e-gemeente/structure', headers=AUTH)
            assert r.status_code == 200, r.text
            checks.append('5. customer detail and structure open (200)')

            # 6. sign out, old session refused, sign in again, continue
            assert client.delete('/v1/auth/session', headers=AUTH).status_code == 204
            assert client.get('/v1/me/workspaces', headers=AUTH).status_code == 401
            time.sleep(2.1)
            sid = sign_in(verifier, platform_uid)
            r = client.post("/v1/auth/session", headers=AUTH); assert r.status_code == 201, r.text
            r = client.get('/v1/me/workspaces', headers=AUTH)
            assert r.status_code == 200 and r.json()['workspace'] == 'platform', r.text
            assert client.get('/v1/platform/customers', headers=AUTH).status_code == 200
            checks.append('6. sign-out ends the session (401); a new sign-in works; directory 200')

            # 7. isolation: no membership, no tenant, no customer content for the platform administrator
            assert owner.execute('SELECT count(*) FROM bri.auth_tenant_memberships WHERE principal_id=%s', (actor,)).fetchone() == (0,)
            assert client.get('/v1/me/tenants', headers=AUTH).json() == {'tenant_ids': []}
            principal = database.resolve_authenticated_principal(str(platform_uid), ISSUER, str(platform_uid))
            assert principal.tenant_ids == frozenset() and not [g for g in principal.grants if g.tenant_id != 'brs-platform']
            r = client.get('/v1/tenants/tenant-e2e-gemeente/knowledge-records', headers=AUTH)
            assert r.status_code in (403, 404), (r.status_code, r.text)
            checks.append('7a. platform administrator holds no customer membership, tenant or customer grant; customer content refused')

            # 8. prepare, confirm, activate
            first, second = uuid4(), uuid4()
            for uid, mail in ((first, 'e2e1@example.invalid'), (second, 'e2e2@example.invalid')):
                owner.execute("INSERT INTO auth.users VALUES (%s,%s,clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (uid, mail))
            r = client.post('/v1/platform/customers/tenant-e2e-gemeente/initial-administrators', headers=AUTH,
                            json={'first': {'provider_user_id': str(first), 'mailbox': 'e2e1@example.invalid'},
                                  'second': {'provider_user_id': str(second), 'mailbox': 'e2e2@example.invalid'}})
            assert r.status_code == 201, r.text
            assert owner.execute('SELECT revoked_at FROM bri.auth_sessions WHERE session_id=%s', (sid,)).fetchone() == (None,)
            r = client.post('/v1/platform/customers/tenant-e2e-gemeente/activation', headers=AUTH); assert r.status_code == 409, (r.status_code, r.text)
            time.sleep(2.1)
            platform_identity = verifier.identity
            for uid in (first, second):
                sign_in(verifier, uid)
                r = client.post('/v1/customer-administrator/confirmation', headers=AUTH)
                assert r.status_code == 200 and r.json()['tenant_id'] == 'tenant-e2e-gemeente', r.text
            verifier.identity = platform_identity
            object.__setattr__(platform_identity, 'totp_authenticated_at', int(time.time()))
            r = client.post('/v1/platform/customers/tenant-e2e-gemeente/activation', headers=AUTH)
            assert r.status_code == 200, r.text
            r = client.get('/v1/platform/customers/tenant-e2e-gemeente', headers=AUTH)
            assert r.json()['activated'] is True and r.json()['eligible_administrators'] == 2, r.json()
            assert client.get('/v1/me/workspaces', headers=AUTH).status_code == 200
            checks.append('8. two administrators prepared, self-confirmed; customer activated (200); platform session intact')
            p_first = owner.execute('SELECT principal_id FROM bri.auth_identity_links WHERE auth_user_id=%s', (first,)).fetchone()[0]
            r = client.post(f'/v1/customers/tenant-e2e-gemeente/administrators/{p_first}/suspension', headers=AUTH)
            assert r.status_code == 200 and r.json()['governance_state'] == 'degraded', r.text
            third = uuid4()
            owner.execute("INSERT INTO auth.users VALUES (%s,'e2e3@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false,NULL,NULL)", (third,))
            r = client.post('/v1/platform/customers/tenant-e2e-gemeente/recovery-administrators', headers=AUTH,
                            json={'provider_user_id': str(third), 'mailbox': 'e2e3@example.invalid'})
            assert r.status_code == 201, r.text
            assert client.get('/v1/me/workspaces', headers=AUTH).status_code == 200
            checks.append('8b. platform suspension (degraded) and recovery preparation work without a customer membership')

            # 7b. customer administrators see only their own customer
            customer_admin = database.resolve_authenticated_principal(str(second), ISSUER, str(second))
            assert customer_admin.tenant_ids == frozenset({'tenant-e2e-gemeente'}), customer_admin
            assert not customer_admin.platform_superadmin
            assert all(g.tenant_id == 'tenant-e2e-gemeente' for g in customer_admin.grants)
            assert owner.execute('SELECT count(*) FROM bri.auth_tenant_memberships WHERE principal_id=%s AND tenant_id<>%s',
                                 (p_first, 'tenant-e2e-gemeente')).fetchone() == (0,)
            sign_in(verifier, second)
            assert client.get('/v1/platform/customers', headers=AUTH).status_code == 403
            assert client.post('/v1/platform/customers', json={**body, 'tenant_id': 'tenant-e2e-other'}, headers=AUTH).status_code == 403
            checks.append('7b. customer administrators are scoped to their own customer; platform operations refused (403)')

        # Platform authority without membership is still bounded: not for AM7 customers, not after a revoked grant.
        sid = uuid4()
        owner.execute('INSERT INTO bri.auth_sessions(auth_user_id,principal_id,session_id) VALUES (%s,%s,%s)', (platform_uid, actor, sid))
        authority = lambda t: migration.execute('SELECT bri.customer_platform_authority(%s,%s)', (t, actor)).fetchone()[0]
        assert authority('tenant-e2e-gemeente') is True and authority('tenant-synth-noordlicht') is False
        checks.append('authority covers platform-lifecycle customers only (not AM7 Noordlicht)')
    return checks


if __name__ == '__main__':
    results = qualify()
    for line in results:
        print('PASS', line)
    print(f'Customer administration end-to-end workflow passed ({len(results)} checks)')
