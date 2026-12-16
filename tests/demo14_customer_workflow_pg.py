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
import json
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
        from bri.api.authentication import AuthenticationRejected, MfaRejected
        if token != 'valid-supabase-token' or self.identity is None:
            raise AuthenticationRejected('invalid')
        if self.identity.assurance_level != 'aal2':
            raise MfaRejected('Verified TOTP MFA is required')
        return self.identity

    async def verify_account_setup(self, token):
        """The provider-side checks (flag set, no verified factor) are unit-tested in test_authentication."""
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


def sign_in_from_setup_link(verifier, uid):
    """The session a single-use setup link gives: first factor only (aal1), no TOTP yet."""
    from bri.api.authentication import AuthenticatedIdentity
    identity = AuthenticatedIdentity(str(uid), str(uuid4()), ISSUER, 'aal1', ('otp',))
    object.__setattr__(identity, 'primary_authenticated_at', int(time.time()))
    verifier.identity = identity
    return identity


def install_0012(migration):
    with migration.transaction():
        migration.execute((FOLDER / '0012_customer_admin_communications.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0012_customer_admin_communications_readback.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0011_customer_admin_onboarding_readback.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0009_platform_customer_insight_readback.sql').read_text(), prepare=False)


def install_0013(migration):
    with migration.transaction():
        migration.execute((FOLDER / '0013_customer_workspace_foundation.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0013_customer_workspace_foundation_readback.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0012_customer_admin_communications_readback.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0011_customer_admin_onboarding_readback.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0009_platform_customer_insight_readback.sql').read_text(), prepare=False)


def install_0011(owner, migration):
    with owner.transaction():  # infrastructure owner (postgres), like 0003
        owner.execute((FOLDER / '0011_customer_account_reader.sql').read_text(), prepare=False)
    with migration.transaction():
        migration.execute((FOLDER / '0011_customer_admin_onboarding.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0011_customer_admin_onboarding_readback.sql').read_text(), prepare=False)
    migration.execute((FOLDER / '0009_platform_customer_insight_readback.sql').read_text(), prepare=False)


class FakeProvider:
    """Supabase Auth admin API as far as BRI uses it, backed by the cluster's auth.users table."""
    def __init__(self, owner):
        self.owner, self.calls, self.passwords, self.links = owner, [], {}, {}

    def __call__(self, request):
        import httpx
        import json as _json
        body = _json.loads(request.content) if request.content else {}
        path = request.url.path.removeprefix('/auth/v1')
        self.calls.append((request.method, path))
        assert request.headers['apikey'] == 'test-admin-key' and request.headers['authorization'] == 'Bearer test-admin-key'
        if request.method == 'POST' and path in ('/admin/users', '/invite'):
            found = self.owner.execute('SELECT id FROM auth.users WHERE lower(email)=lower(%s)', (body['email'],)).fetchone()
            if found and path == '/admin/users':
                return httpx.Response(422, json={'msg': 'already registered'})
            uid = found[0] if found else uuid4()
            meta = body.get('user_metadata') or body.get('data') or {}
            if not found:
                self.owner.execute("INSERT INTO auth.users(id,email,email_confirmed_at,raw_app_meta_data,is_anonymous,raw_user_meta_data,invited_at) "
                                   "VALUES (%s,%s,%s,%s::jsonb,false,%s::jsonb,%s)",
                                   (uid, body['email'], 'now()' if path == '/admin/users' else None,
                                    _json.dumps({'provider': 'email', **(body.get('app_metadata') or {})}), _json.dumps(meta),
                                    None if path == '/admin/users' else 'now()'))
            if 'password' in body:
                self.passwords[str(uid)] = body['password']
            return httpx.Response(200, json={'id': str(uid), 'email': body['email']})
        if request.method == 'POST' and path == '/admin/generate_link':
            assert body['type'] == 'recovery'
            row = self.owner.execute('SELECT id, email FROM auth.users WHERE lower(email)=lower(%s)', (body['email'],)).fetchone()
            if row is None:
                return httpx.Response(404, json={})
            token = uuid4().hex + uuid4().hex[:8]
            self.links[str(row[0])] = token  # one outstanding recovery token per account: a new one replaces the old
            return httpx.Response(200, json={'id': str(row[0]), 'email': row[1], 'email_otp': '123456',
                                             'action_link': 'https://provider.invalid/verify', 'hashed_token': token})
        if path.startswith('/admin/users/'):
            uid = path.rsplit('/', 1)[1]
            row = self.owner.execute('SELECT email, raw_app_meta_data FROM auth.users WHERE id=%s', (uid,)).fetchone()
            if row is None:
                return httpx.Response(404, json={})
            if request.method == 'PUT':
                if 'app_metadata' in body:
                    self.owner.execute('UPDATE auth.users SET raw_app_meta_data=raw_app_meta_data || %s::jsonb WHERE id=%s',
                                       (_json.dumps(body['app_metadata']), uid))
                if 'password' in body:
                    self.passwords[uid] = body['password']
                row = self.owner.execute('SELECT email, raw_app_meta_data FROM auth.users WHERE id=%s', (uid,)).fetchone()
            return httpx.Response(200, json={'id': uid, 'email': row[0], 'app_metadata': row[1]})
        return httpx.Response(404, json={})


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
        install_0011(owner, migration)
        install_0012(migration)
        install_0013(migration)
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

        # --- Release 2: administrator provisioning, 60-minute freshness, account setup, activation ---
        import httpx
        from functools import partial
        provider = FakeProvider(owner)
        onboarding_env = {**ENV, 'BRI_CUSTOMER_ONBOARDING': 'qualified', 'BRI_SUPABASE_ADMIN_KEY': 'test-admin-key',
                          'BRI_ADMIN_INVITATIONS': 'qualified', 'BRI_WEB_ORIGIN': 'https://bri.brstudios.nl',
                          'BRI_PLATFORM_AUDIT': 'qualified', 'BRI_SETUP_LINK_SECONDS': '86400',
                          # Release 4 (DB-6)
                          'BRI_CUSTOMER_MODULES': 'qualified', 'BRI_CUSTOMER_ADMINISTRATION': 'qualified',
                          'BRI_ORGANISATION_EDITOR': 'qualified', 'BRI_KNOWLEDGE_LIBRARY': 'qualified', 'BRI_AI_ANSWERS': 'deterministic'}
        real_client = httpx.Client
        with patch.dict(os.environ, onboarding_env), \
             patch('bri.api.database.is_approved_app_target', return_value=True), \
             patch('bri.api.database.Database._connect_args', lambda self: {'connect_timeout': 5}), \
             patch('psycopg.connect', side_effect=routed_connect), \
             patch('bri.api.customer_onboarding.httpx.Client', partial(real_client, transport=httpx.MockTransport(provider))):
            time.sleep(2.1)
            sid = sign_in(verifier, platform_uid)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            # 60-minute window: a TOTP verification 30 minutes old is accepted by API and database.
            object.__setattr__(verifier.identity, 'totp_authenticated_at', int(time.time()) - 1800)
            r = client.post('/v1/platform/customers', headers=AUTH, json={'tenant_id': 'tenant-e2e-onboarding',
                            'display_name': 'Onboarding E2E', 'sector': 'internal-development', 'root_name': 'Onboarding E2E'})
            assert r.status_code == 201 and r.json()['reauthentication_required'] is False, r.text
            object.__setattr__(verifier.identity, 'totp_authenticated_at', int(time.time()) - 3700)
            assert client.get('/v1/platform/customers/tenant-e2e-onboarding/administrators', headers=AUTH).status_code == 200
            r = client.post('/v1/platform/customers/tenant-e2e-onboarding/administrators', headers=AUTH,
                            json={'administrators': [{'email': 'x@example.invalid', 'first_name': 'X', 'last_name': 'Y', 'method': 'temporary_password'}] * 1})
            assert r.status_code == 403, r.text  # 61 minutes: refused before anything is created
            assert provider.calls == []
            object.__setattr__(verifier.identity, 'totp_authenticated_at', int(time.time()) - 1800)
            checks.append('R2-1. 60-minute TOTP window accepted (30 min) and enforced (61 min refused before any account is created)')

            existing = uuid4()
            owner.execute("INSERT INTO auth.users(id,email,email_confirmed_at,raw_app_meta_data,is_anonymous) VALUES "
                          "(%s,'existing@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false)", (existing,))
            admins = [{'email': 'ada@example.invalid', 'first_name': 'Ada', 'last_name': 'Admin', 'method': 'temporary_password'},
                      {'email': 'bob@example.invalid', 'first_name': 'Bob', 'last_name': 'Admin', 'method': 'temporary_password'},
                      {'email': 'cy@example.invalid', 'first_name': 'Cy', 'last_name': 'Invited', 'method': 'invitation'},
                      {'email': 'Existing@example.invalid', 'first_name': 'Eve', 'last_name': 'Existing', 'method': 'temporary_password'}]
            # Refusals before any provider call: the platform administrator's own account, an account already in BRI.
            own_mail = owner.execute('SELECT email FROM auth.users WHERE id=%s', (platform_uid,)).fetchone()[0]
            for bad, status in (([{**admins[0], 'email': own_mail}, admins[1]], 409),
                                ([{**admins[0], 'email': 'e2e1@example.invalid'}, admins[1]], 409),
                                ([admins[0]], 403)):  # a first preparation needs two
                r = client.post('/v1/platform/customers/tenant-e2e-onboarding/administrators', headers=AUTH, json={'administrators': bad})
                assert r.status_code == status, (bad, r.status_code, r.text)
            assert provider.calls == [], provider.calls
            checks.append('R2-2. own account, already-assigned account and a single first administrator refused before any account is created')

            r = client.post('/v1/platform/customers/tenant-e2e-onboarding/administrators', headers=AUTH, json={'administrators': admins})
            assert r.status_code == 201 and r.headers['cache-control'] == 'no-store', r.text
            out = {a['email'].lower(): a for a in r.json()['administrators']}
            assert [out[e]['setup'] for e in ('ada@example.invalid', 'bob@example.invalid', 'cy@example.invalid', 'existing@example.invalid')] \
                == ['temporary_password', 'temporary_password', 'onboarding_email', 'existing_account'], out
            assert 'temporary_password' not in out['cy@example.invalid']  # email method: password never disclosed
            ada_password = out['ada@example.invalid']['temporary_password']
            assert len(ada_password) >= 20 and 'temporary_password' not in out['existing@example.invalid']
            assert provider.passwords[str(owner.execute("SELECT id FROM auth.users WHERE email='ada@example.invalid'").fetchone()[0])] == ada_password
            assert owner.execute('SELECT count(*) FROM auth.users WHERE id=%s AND raw_app_meta_data ? %s', (existing, 'bri_password_change_required')).fetchone() == (0,)
            assert not any(m == 'PUT' and p.endswith(str(existing)) for m, p in provider.calls)  # existing account untouched
            audit = owner.execute("SELECT string_agg(row_to_json(e)::text, ' ') FROM bri.security_audit_events e WHERE tenant_id='tenant-e2e-onboarding'").fetchone()[0]
            assert ada_password not in audit and audit.count('platform.client_admin.prepared') == 4
            assert not any(p == '/invite' for _, p in provider.calls)  # no provider-sent invitation email
            checks.append('R2-3. four administrators prepared in one step (2 temporary passwords, 1 email onboarding, 1 existing account used unchanged); passwords not in audit')

            r = client.get('/v1/platform/customers/tenant-e2e-onboarding/administrators', headers=AUTH)
            stages = {a['email'].lower(): a['stage'] for a in r.json()}
            assert stages == {'ada@example.invalid': 'password_change_required', 'bob@example.invalid': 'password_change_required',
                              'cy@example.invalid': 'password_change_required', 'existing@example.invalid': 'awaiting_confirmation'}, stages
            assert all(a['onboarding']['status'] == 'none' for a in r.json())
            principal = {a['email'].lower(): a['principal_id'] for a in r.json()}
            r = client.post(f"/v1/platform/customers/tenant-e2e-onboarding/administrators/{principal['cy@example.invalid']}/temporary-password", headers=AUTH)
            assert r.status_code == 200 and len(r.json()['temporary_password']) >= 20, r.text
            r = client.post(f"/v1/platform/customers/tenant-e2e-onboarding/administrators/{principal['existing@example.invalid']}/temporary-password", headers=AUTH)
            assert r.status_code == 409, r.text  # never overwrites a password the account chose
            checks.append('R2-4. status per administrator; new temporary password only for accounts awaiting setup (existing account refused)')

            # --- 0012: onboarding communications ---
            base = '/v1/platform/customers/tenant-e2e-onboarding/administrators'
            cy = owner.execute("SELECT id FROM auth.users WHERE email='cy@example.invalid'").fetchone()[0]
            r = client.post(f"{base}/{principal['cy@example.invalid']}/onboarding", headers=AUTH)
            assert r.status_code == 201 and r.headers['cache-control'] == 'no-store', r.text
            first_issue = r.json()
            token = provider.links[str(cy)]
            assert first_issue['setup_url'] == f'https://bri.brstudios.nl/auth/account-setup?token_hash={token}&type=recovery'
            assert (first_issue['email'], first_issue['first_name'], first_issue['customer_name'], first_issue['login_url'],
                    first_issue['expires_in_hours']) == ('cy@example.invalid', 'Cy', 'Onboarding E2E', 'https://bri.brstudios.nl/login', 24.0)
            assert '123456' not in r.text and 'provider.invalid' not in r.text  # provider OTP and action link discarded
            state = {a['email']: a['onboarding']['status'] for a in client.get(base, headers=AUTH).json()}
            assert state['cy@example.invalid'] == 'issued', state
            r = client.post(f"{base}/{principal['cy@example.invalid']}/onboarding/outcome", headers=AUTH,
                            json={'reference': first_issue['reference'], 'outcome': 'submitted'})
            assert r.status_code == 200, r.text
            assert client.post(f"{base}/{principal['cy@example.invalid']}/onboarding/outcome", headers=AUTH,
                               json={'reference': first_issue['reference'], 'outcome': 'failed'}).status_code == 409  # once
            assert client.post(f"{base}/{principal['bob@example.invalid']}/onboarding/outcome", headers=AUTH,
                               json={'reference': first_issue['reference'], 'outcome': 'submitted'}).status_code == 409  # other admin
            row = {a['email']: a['onboarding'] for a in client.get(base, headers=AUTH).json()}['cy@example.invalid']
            assert row['status'] == 'submitted' and row['submitted_count'] == 1, row
            r = client.post(f"{base}/{principal['cy@example.invalid']}/onboarding", headers=AUTH)  # resend
            assert r.status_code == 201 and provider.links[str(cy)] != token and r.json()['reference'] != first_issue['reference']
            assert client.post(f"{base}/{principal['cy@example.invalid']}/onboarding/outcome", headers=AUTH,
                               json={'reference': r.json()['reference'], 'outcome': 'submitted'}).status_code == 200
            bob_issue = client.post(f"{base}/{principal['bob@example.invalid']}/onboarding", headers=AUTH).json()
            assert client.post(f"{base}/{principal['bob@example.invalid']}/onboarding/outcome", headers=AUTH,
                               json={'reference': bob_issue['reference'], 'outcome': 'failed'}).status_code == 200
            assert {a['email']: a['onboarding']['status'] for a in client.get(base, headers=AUTH).json()}['bob@example.invalid'] == 'failed'
            assert client.post(f"{base}/{principal['existing@example.invalid']}/onboarding", headers=AUTH).status_code == 409
            object.__setattr__(verifier.identity, 'totp_authenticated_at', int(time.time()) - 3700)
            calls = len(provider.calls)
            assert client.post(f"{base}/{principal['ada@example.invalid']}/onboarding", headers=AUTH).status_code == 403
            assert len(provider.calls) == calls  # refused before any link is generated
            object.__setattr__(verifier.identity, 'totp_authenticated_at', int(time.time()) - 1800)
            audit = owner.execute("SELECT string_agg(row_to_json(e)::text, ' ') FROM bri.security_audit_events e "
                                  "WHERE event_type LIKE 'platform.client_admin.onboarding%'").fetchone()[0]
            assert audit.count('onboarding_issued') == 3 and audit.count('onboarding_sent') == 3, audit
            assert token not in audit and provider.links[str(cy)] not in audit and 'cy@example.invalid' not in audit
            checks.append('R2-7. onboarding: single-use setup link issued only for accounts still in setup (60 min, no provider call when refused); '
                          'sending outcome recorded once per link; resend replaces the link; status none/issued/submitted/failed; '
                          'audit holds no address, token or link')

            # The administrator opens the link: first factor only; sets a password before enrolling an authenticator.
            platform_identity = verifier.identity
            time.sleep(2.1)
            sign_in_from_setup_link(verifier, cy)
            assert client.get('/v1/me/workspaces', headers=AUTH).status_code == 401  # aal1 is refused everywhere else
            assert client.post('/v1/customer-administrator/confirmation', headers=AUTH).status_code == 401
            assert client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'Cy-own-Password-2026'}).status_code == 204
            assert owner.execute("SELECT raw_app_meta_data->>'bri_password_change_required' FROM auth.users WHERE id=%s", (cy,)).fetchone() == ('false',)
            assert client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'Again-own-Password-2026'}).status_code == 409
            sign_in(verifier, cy)  # authenticator enrolled and verified
            r = client.post('/v1/customer-administrator/confirmation', headers=AUTH)
            assert r.status_code == 200 and r.json()['tenant_id'] == 'tenant-e2e-onboarding', r.text
            verifier.identity = platform_identity
            assert client.post(f"{base}/{principal['cy@example.invalid']}/onboarding", headers=AUTH).status_code in (403, 409)
            checks.append('R2-8. setup link session (aal1): password set first, then authenticator, then confirmation; '
                          'aal1 refused for every other operation; no onboarding after setup')

            platform_identity = verifier.identity
            ada = owner.execute("SELECT id FROM auth.users WHERE email='ada@example.invalid'").fetchone()[0]
            time.sleep(2.1)
            sign_in(verifier, ada)
            assert client.post('/v1/customer-administrator/confirmation', headers=AUTH).status_code == 403  # temporary password unchanged
            assert client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'short'}).status_code == 422
            assert client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'Ada-own-Password-2026'}).status_code == 204
            assert provider.passwords[str(ada)] == 'Ada-own-Password-2026'
            assert owner.execute("SELECT raw_app_meta_data->>'bri_password_change_required' FROM auth.users WHERE id=%s", (ada,)).fetchone() == ('false',)
            assert client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'Another-Password-2026'}).status_code == 409
            r = client.post('/v1/customer-administrator/confirmation', headers=AUTH)
            assert r.status_code == 200 and r.json()['tenant_id'] == 'tenant-e2e-onboarding', r.text
            sign_in(verifier, existing)
            assert client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'Not-allowed-Pass-1'}).status_code == 409
            assert client.post('/v1/customer-administrator/confirmation', headers=AUTH).status_code == 200
            checks.append('R2-5. confirmation refused until the temporary password is replaced; own password set once; existing account cannot use account setup')

            verifier.identity = platform_identity
            object.__setattr__(platform_identity, 'totp_authenticated_at', int(time.time()) - 1800)
            r = client.post('/v1/platform/customers/tenant-e2e-onboarding/activation', headers=AUTH)
            assert r.status_code == 200, r.text
            r = client.get('/v1/platform/customers/tenant-e2e-onboarding', headers=AUTH)
            assert r.json()['activated'] is True and r.json()['eligible_administrators'] == 3, r.json()
            stages = {a['email'].lower(): a['stage'] for a in client.get('/v1/platform/customers/tenant-e2e-onboarding/administrators', headers=AUTH).json()}
            assert stages['ada@example.invalid'] == 'eligible' and stages['existing@example.invalid'] == 'eligible', stages
            time.sleep(2.1)
            sign_in(verifier, ada)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            r = client.get('/v1/me/workspaces', headers=AUTH)
            assert r.status_code == 200 and r.json()['workspace'] != 'platform', r.text
            assert client.get('/v1/platform/customers', headers=AUTH).status_code == 403
            checks.append('R2-6. activated with three eligible of four prepared; the customer administrator signs in to the customer workspace; platform refused')

            # --- 0012: Platform Administration audit history ---
            verifier.identity = platform_identity
            object.__setattr__(platform_identity, 'totp_authenticated_at', int(time.time()) - 1800)
            r = client.get('/v1/platform/audit', headers=AUTH, params={'customer': 'tenant-e2e-onboarding', 'limit': 100})
            assert r.status_code == 200 and r.headers['cache-control'] == 'no-store', r.text
            events = r.json()['events']
            kinds = [e['event_type'] for e in events]
            assert kinds.count('platform.client_admin.prepared') == 4 and kinds.count('platform.client_admin.onboarding_issued') == 3
            assert kinds.count('platform.client.activated') == 1 and kinds.count('tenant.client_admin.confirmed') == 3, kinds
            named = [e for e in events if e['administrator'] and e['administrator']['email'] == 'cy@example.invalid']
            assert named and all(e['administrator']['name'] == 'Cy Invited' for e in named)
            assert all(e['customer'] == {'tenant_id': 'tenant-e2e-onboarding', 'name': 'Onboarding E2E'} for e in events)
            assert not any(k.startswith('auth.') for k in kinds)  # sign-ins and customer-internal activity excluded
            only_cy = client.get('/v1/platform/audit', headers=AUTH, params={'customer': 'tenant-e2e-onboarding',
                                 'administrator': principal['cy@example.invalid']}).json()['events']
            assert only_cy and {e['administrator']['principal_id'] for e in only_cy} == {principal['cy@example.invalid']}
            failed = client.get('/v1/platform/audit', headers=AUTH, params={'outcome': 'failure'}).json()['events']
            assert [e['event_type'] for e in failed] == ['platform.client_admin.onboarding_sent']
            assert failed[0]['administrator']['email'] == 'bob@example.invalid'
            sent = client.get('/v1/platform/audit', headers=AUTH, params={'type': 'platform.client_admin.onboarding_sent'}).json()['events']
            assert len(sent) == 3
            everything = client.get('/v1/platform/audit', headers=AUTH, params={'limit': 100}).json()['events']
            assert {e['customer']['tenant_id'] for e in everything} >= {'tenant-brs', 'tenant-e2e-gemeente', 'tenant-e2e-onboarding'}
            assert 'tenant-synth-noordlicht' not in {e['customer']['tenant_id'] for e in everything}
            assert client.get('/v1/platform/audit', headers=AUTH, params={'to': '2020-01-01T00:00:00+00:00'}).json()['events'] == []
            page1 = client.get('/v1/platform/audit', headers=AUTH, params={'limit': 2}).json()
            page2 = client.get('/v1/platform/audit', headers=AUTH, params={'limit': 2, **page1['next']}).json()
            assert len(page1['events']) == 2 and not {e['event_id'] for e in page1['events']} & {e['event_id'] for e in page2['events']}
            for bad in ({'administrator': principal['cy@example.invalid']}, {'type': 'auth.session.started'}, {'outcome': 'delivered'},
                        {'from': '2027-01-01T00:00:00+00:00', 'to': '2026-01-01T00:00:00+00:00'}, {'from': '2026-01-01'}):
                assert client.get('/v1/platform/audit', headers=AUTH, params=bad).status_code == 422, bad
            sign_in(verifier, ada)
            assert client.get('/v1/platform/audit', headers=AUTH).status_code == 403
            checks.append('R2-9. platform audit history: all managed customers, filters by customer, administrator, event, outcome and period, '
                          'administrators named, paging, invalid filters 422, customer administrators refused, AM7 and sign-in events excluded')

            # --- 0013 (DB-6): customer modules, administrator authority, members, structure, knowledge library, BRI AI ---
            T = 'tenant-e2e-onboarding'
            fresh = lambda: object.__setattr__(verifier.identity, 'totp_authenticated_at', int(time.time()))
            stale = lambda minutes: object.__setattr__(verifier.identity, 'totp_authenticated_at', int(time.time()) - minutes * 60)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            r = client.get('/v1/library', headers=AUTH)
            assert r.status_code == 404, (r.status_code, r.text)  # module off: the library does not exist
            assert client.put(f'/v1/platform/customers/{T}/modules/knowledge', headers=AUTH, json={'enabled': True}).status_code == 403
            verifier.identity = platform_identity
            stale(30)
            assert client.get(f'/v1/platform/customers/{T}/modules', headers=AUTH).json()['modules'] == [
                {'module': 'knowledge', 'enabled': False, 'changed_at': None}, {'module': 'ai', 'enabled': False, 'changed_at': None}]
            for module in ('knowledge', 'ai'):
                r = client.put(f'/v1/platform/customers/{T}/modules/{module}', headers=AUTH, json={'enabled': True})
                assert r.status_code == 200 and r.json()['enabled'] is True, r.text
            stale(61)
            assert client.put(f'/v1/platform/customers/{T}/modules/ai', headers=AUTH, json={'enabled': False}).status_code == 403
            stale(30)
            assert client.put(f'/v1/platform/customers/tenant-synth-noordlicht/modules/ai', headers=AUTH, json={'enabled': True}).status_code == 403
            kinds = [e['event_type'] for e in client.get('/v1/platform/audit', headers=AUTH, params={'customer': T, 'limit': 100}).json()['events']]
            assert kinds.count('platform.customer.module_enabled') == 2, kinds
            assert client.get('/v1/library', headers=AUTH).status_code == 403  # BRS never inside the customer's library
            assert client.get('/v1/customer-admin/people', headers=AUTH).status_code == 403
            checks.append('R4-1. modules: off by default; only a platform administrator with authority (60 min) enables them, audited; '
                          'customer administrators and AM7 customers refused; BRS has no library or administration access')

            sign_in(verifier, ada)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            assert client.get('/v1/me/workspaces', headers=AUTH).json()['modules'] == ['ai', 'knowledge']
            assert client.get('/v1/library', headers=AUTH).status_code == 200 and client.get('/v1/library', headers=AUTH).json()['records'] == []
            assert client.post('/v1/library', headers=AUTH, json={'title': 'x', 'body': 'y', 'category': 'policy', 'scope_node_id': 'x'}).status_code == 403
            fresh()
            r = client.post('/v1/customer-admin/roles', headers=AUTH, json={'name': 'Editors', 'permissions': ['knowledge:read', 'knowledge:propose', 'knowledge:publish']})
            assert r.status_code == 201, r.text
            editors = r.json()['role_id']
            reviewers = client.post('/v1/customer-admin/roles', headers=AUTH, json={'name': 'Reviewers', 'permissions': ['knowledge:read', 'knowledge:review', 'ai_question:ask']}).json()['role_id']
            assert client.post('/v1/customer-admin/roles', headers=AUTH, json={'name': 'Bad', 'permissions': ['platform:tenant:manage']}).status_code == 422
            stale(16)
            assert client.post('/v1/customer-admin/roles', headers=AUTH, json={'name': 'Late', 'permissions': []}).status_code == 403
            fresh()
            people = client.get('/v1/customer-admin/people', headers=AUTH).json()
            assert {r['name'] for r in people['roles']} == {'Editors', 'Reviewers'} and all(p['kind'] == 'administrator' for p in people['people'])
            r = client.post('/v1/customer-admin/members', headers=AUTH, json={'email': 'mia@example.invalid', 'first_name': 'Mia', 'last_name': 'Member', 'method': 'temporary_password'})
            assert r.status_code == 201 and r.json()['setup'] == 'temporary_password' and len(r.json()['temporary_password']) >= 16, r.text
            mia_principal = r.json()['principal_id']
            assert r.json()['temporary_password'] not in json.dumps(owner.execute("SELECT json_agg(e) FROM bri.security_audit_events e").fetchone()[0])
            assert client.post('/v1/customer-admin/members', headers=AUTH, json={'email': 'mia@example.invalid', 'first_name': 'M', 'last_name': 'M', 'method': 'temporary_password'}).status_code == 409
            assert client.post('/v1/customer-admin/members', headers=AUTH, json={'email': 'cy@example.invalid', 'first_name': 'C', 'last_name': 'Y', 'method': 'temporary_password'}).status_code == 409
            root = owner.execute("SELECT node_id FROM bri.org_nodes WHERE tenant_id=%s AND parent_node_id IS NULL", (T,)).fetchone()[0]
            assert client.post('/v1/customer-admin/assignments', headers=AUTH, json={'principal_id': principal['ada@example.invalid'], 'role_id': reviewers, 'scope_node_id': root, 'assign': True}).status_code == 403
            assert client.post('/v1/customer-admin/assignments', headers=AUTH, json={'principal_id': mia_principal, 'role_id': editors, 'scope_node_id': root, 'assign': True}).status_code == 200
            assert client.post(f'/v1/customer-admin/members/{mia_principal}/status', headers=AUTH, json={'suspended': True}).json()['status'] == 'suspended'
            assert client.post(f'/v1/customer-admin/members/{mia_principal}/status', headers=AUTH, json={'suspended': False}).json()['status'] == 'active'
            assert client.post(f'/v1/customer-admin/members/{principal["cy@example.invalid"]}/status', headers=AUTH, json={'suspended': True}).status_code == 409
            again = client.post(f'/v1/customer-admin/members/{mia_principal}/temporary-password', headers=AUTH)
            assert again.status_code == 200 and again.json()['temporary_password'] != r.json()['temporary_password']
            audit = [e['type'] for e in client.get('/v1/customer-admin/audit', headers=AUTH).json()['events']]
            assert {'tenant.role.saved', 'tenant.member.added', 'tenant.role.assigned', 'tenant.member.suspended', 'tenant.member.restored',
                    'platform.customer.module_enabled'} <= set(audit), audit
            sign_in(verifier, cy)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            fresh()
            assert client.post('/v1/customer-admin/assignments', headers=AUTH, json={'principal_id': principal['ada@example.invalid'], 'role_id': reviewers, 'scope_node_id': root, 'assign': True}).status_code == 200
            checks.append('R4-2. the customer administrator (TOTP within 15 min) creates roles from the allowlist only, adds a member with a '
                          'temporary password (not stored or audited), assigns roles, suspends and restores; never their own roles '
                          '(a second administrator assigns them); administrative history recorded')

            r = client.post('/v1/customer-admin/structure', headers=AUTH, json={'name': 'Finance', 'node_type': 'department', 'parent_node_id': root})
            assert r.status_code == 201, r.text
            finance = r.json()['node_id']
            team = client.post('/v1/customer-admin/structure', headers=AUTH, json={'name': 'Payroll', 'node_type': 'team', 'parent_node_id': finance}).json()['node_id']
            assert client.put(f'/v1/customer-admin/structure/{finance}', headers=AUTH, json={'name': 'Finance', 'node_type': 'department', 'parent_node_id': team}).status_code == 422
            assert client.delete(f'/v1/customer-admin/structure/{finance}', headers=AUTH).status_code == 409  # still has a team
            assert client.delete(f'/v1/customer-admin/structure/{team}', headers=AUTH).status_code == 204
            assert client.delete(f'/v1/customer-admin/structure/{root}', headers=AUTH).status_code == 409
            checks.append('R4-3. organisation structure: departments and teams added, cycles refused, units in use and the root protected')

            mia = owner.execute("SELECT id FROM auth.users WHERE email='mia@example.invalid'").fetchone()[0]
            sign_in(verifier, mia)
            r = client.post('/v1/auth/session', headers=AUTH)
            assert r.status_code != 201, r.text  # no workspace until the temporary password is replaced
            r = client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'Mia-own-Password-2026'})
            assert r.status_code == 204, (r.status_code, r.text)
            assert provider.passwords[str(mia)] == 'Mia-own-Password-2026'
            time.sleep(2.1)
            sign_in(verifier, mia)  # a new sign-in with the own password (and authenticator)
            r = client.post('/v1/auth/session', headers=AUTH)
            assert r.status_code == 201, (r.status_code, r.text)
            assert client.get('/v1/customer-admin/people', headers=AUTH).status_code == 403  # members are not administrators
            draft = {'title': 'Expense policy', 'body': 'Expenses above 500 euro need approval by the department head.', 'category': 'policy', 'scope_node_id': finance}
            r = client.post('/v1/library', headers=AUTH, json=draft)
            assert r.status_code == 201 and r.json()['status'] == 'draft', r.text
            record = r.json()['record_id']
            assert client.post(f'/v1/library/{record}/submit', headers=AUTH).json()['status'] == 'in_review'
            assert client.post(f'/v1/library/{record}/approve', headers=AUTH).status_code == 403  # no review permission (and own)
            import base64 as _b64
            bad = client.post('/v1/library/upload', headers=AUTH, json={'file_name': 'x.exe', 'content_base64': _b64.b64encode(b'MZ').decode(), 'category': 'other', 'scope_node_id': root})
            assert bad.status_code == 422 and 'not supported' in bad.json()['detail']
            up = client.post('/v1/library/upload', headers=AUTH, json={'file_name': 'Travel.md', 'content_base64': _b64.b64encode('# Travel\n\nTrain travel is preferred.'.encode()).decode(), 'category': 'guidance', 'scope_node_id': root})
            assert up.status_code == 201 and up.json()['source']['kind'] == 'document' and 'Train travel' in up.json()['body'], up.text
            sign_in(verifier, ada)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            assert client.post(f'/v1/library/{record}/reject', headers=AUTH, json={'comment': None}).status_code == 422
            assert client.post(f'/v1/library/{record}/approve', headers=AUTH, json={'comment': 'Fine'}).json()['status'] == 'approved'
            sign_in(verifier, mia)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            published = client.post(f'/v1/library/{record}/publish', headers=AUTH).json()
            assert published['status'] == 'published' and published['published_version'] == 1
            history = [h['action'] for h in published['history']]
            assert history == ['created', 'submitted', 'approved', 'published'], history
            edited = client.put(f'/v1/library/{record}', headers=AUTH, json={**draft, 'body': draft['body'] + ' Receipts are required.'}).json()
            assert edited['status'] == 'draft' and edited['version'] == 2 and edited['published_version'] == 1
            assert client.patch(f'/v1/library/{record}', headers=AUTH).status_code == 405
            checks.append('R4-4. knowledge library: a member creates, uploads (.md accepted, unsupported refused), submits; a reviewer '
                          'must explain rejection and approves; the editor publishes; editing keeps the published version; history complete')

            sign_in(verifier, ada)  # reviewer role (read + ask) at the root covers Finance
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            listed = {r['title']: r['status'] for r in client.get('/v1/library', headers=AUTH).json()['records']}
            assert listed.get('Expense policy') == 'published' and 'Travel' not in listed, listed  # drafts of others stay private
            detail = client.get(f'/v1/library/{record}', headers=AUTH).json()
            assert detail['version'] == 1 and 'Receipts' not in detail['body'] and detail['history'] == []
            answer = client.post('/v1/intelligence/answers', headers=AUTH, json={'question': 'Who approves expenses above 500 euro?', 'scope_node_id': root, 'profile_id': 'decision-support'})
            assert answer.status_code == 200 and answer.json()['status'] == 'answered' and answer.json()['generation'] == 'deterministic', answer.text
            assert answer.json()['evidence'][0]['title'] == 'Expense policy' and answer.json()['evidence'][0]['source_id'] == record
            none = client.post('/v1/intelligence/answers', headers=AUTH, json={'question': 'Who maintains the coffee machine?', 'scope_node_id': root, 'profile_id': 'decision-support'})
            assert none.json()['status'] == 'insufficient_evidence'
            sign_in(verifier, mia)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            assert client.post(f'/v1/library/{record}/withdraw', headers=AUTH).json()['status'] == 'withdrawn'
            sign_in(verifier, ada)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            seen = {r['title']: r['status'] for r in client.get('/v1/library', headers=AUTH).json()['records']}
            assert seen.get('Expense policy') == 'withdrawn', seen  # reviewers still see it, as withdrawn
            assert client.get('/v1/library', headers=AUTH, params={'status': 'published'}).json()['records'] == []
            gone = client.post('/v1/intelligence/answers', headers=AUTH, json={'question': 'Who approves expenses above 500 euro?', 'scope_node_id': root, 'profile_id': 'decision-support'})
            assert gone.json()['status'] == 'insufficient_evidence'
            verifier.identity = platform_identity
            stale(30)
            assert client.put(f'/v1/platform/customers/{T}/modules/knowledge', headers=AUTH, json={'enabled': False}).json()['enabled'] is False
            sign_in(verifier, ada)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            assert client.get('/v1/library', headers=AUTH).status_code == 404  # enforced by the API, not only hidden
            assert owner.execute("SELECT count(*) FROM bri.library_records WHERE tenant_id<>%s", (T,)).fetchone()[0] == 0
            assert owner.execute("SELECT count(*) FROM bri.library_versions WHERE body LIKE '%%Receipts%%'").fetchone()[0] == 1
            checks.append('R4-5. readers see only published knowledge (the published version, no drafts or workflow history); BRI AI '
                          'answers from it with sources and declines without evidence; withdrawal removes it from readers and BRI AI; '
                          'disabling the module stops the library at the API')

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
