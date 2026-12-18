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


def integration_verification(cluster, migration, T):
    """R5-3: the database verifies BRS-signed requests itself (contract 1.1 §3-§4)."""
    import base64
    import hashlib
    import json as _json
    from datetime import datetime, timedelta, timezone
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()
    key = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b'bri-integration-contract-v1 test key A').digest())
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    migration.execute("SELECT bri.register_integration_key('brs-test-1', %s, bri.integration_operations(), 30)", (b64(public),))
    api = cluster.connect('bri_integration_api')
    now = lambda: datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    def operator(**extra):
        return b64(_json.dumps({'sub': 'op-1', 'name': 'Test Operator', 'aal': 'aal2', 'mfa_at': now(),
                                'permissions': ['bri.customers.read', 'bri.entitlements.manage'], **extra}).encode())

    def signed(method, path, body=b'', idem=None, op=None, ts=None, sign_body=None):
        op = op or operator()
        ts = ts or now()
        nonce = b64(os.urandom(16))
        canonical = '\n'.join(['BRI-INTEGRATION-V1', method, path, '', ts, nonce, idem or '', 'brs-test-1',
                               hashlib.sha256(op.encode()).hexdigest(), hashlib.sha256(sign_body if sign_body is not None else body).hexdigest()])
        return ('brs-test-1', ts, nonce, idem, method, path, '[]', op, body, b64(key.sign(canonical.encode())))

    def verify(args):
        with api.transaction():
            return api.execute('SELECT * FROM bri.integration_verify(%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)', args).fetchone()

    def refused(args, code):
        try:
            verify(args)
        except psycopg.Error as exc:
            assert f'integration:{code}' in str(exc), (code, str(exc))
            return
        raise AssertionError(f'{code} expected')

    request = signed('GET', '/integration/v1/capabilities')
    assert verify(request)[1] == 'capabilities'
    refused(request, 'nonce_reused')
    body = b'{"revision":1,"modules":{"knowledge":true,"ai":false},"service_status":"active"}'
    idem = str(uuid4())
    path = '/integration/v1/environments/tenant-x01/entitlements'
    assert verify(signed('PUT', path, body, idem))[1:] == ('entitlements.sync', 'tenant-x01')
    refused(signed('PUT', path, body.replace(b'true', b'false'), idem, sign_body=body), 'invalid_signature')
    old = (datetime.now(timezone.utc) - timedelta(minutes=61)).strftime('%Y-%m-%dT%H:%M:%SZ')
    refused(signed('PUT', path, body, idem, op=operator(mfa_at=old)), 'operator_mfa_stale')
    assert verify(signed('GET', '/integration/v1/environments/tenant-x01', op=operator(mfa_at=old)))[1] == 'environments.read'
    refused(signed('POST', '/integration/v1/environments', b'{}', idem), 'operator_not_permitted')
    service = b64(_json.dumps({'sub': 'service:brs-reconciliation', 'name': 'BRS reconciliation', 'aal': 'service',
                               'permissions': ['bri.customers.read']}).encode())
    assert verify(signed('GET', '/integration/v1/environments/tenant-x01', op=service))[1] == 'environments.read'
    refused(signed('PUT', path, body, idem, op=service), 'operator_invalid')
    late = (datetime.now(timezone.utc) - timedelta(minutes=6)).strftime('%Y-%m-%dT%H:%M:%SZ')
    refused(signed('GET', '/integration/v1/capabilities', ts=late), 'timestamp_out_of_range')
    other = Ed25519PrivateKey.generate()
    forged = list(signed('GET', '/integration/v1/capabilities'))
    forged[-1] = b64(other.sign(b'anything'))
    refused(tuple(forged), 'invalid_signature')
    # --- operations: verify and act in one transaction, as the API does ---
    ops = {'environments.provision': 'SELECT * FROM bri.integration_provision(%s)', 'environments.link': 'SELECT bri.integration_link(%s)',
           'environments.read': 'SELECT bri.integration_read(%s)', 'environments.lookup': 'SELECT bri.integration_read(%s)',
           'entitlements.sync': 'SELECT bri.integration_entitlements(%s)'}
    full = ['bri.customers.read', 'bri.customers.provision', 'bri.entitlements.manage', 'bri.lifecycle.manage']

    def call(method, path, payload=None, permissions=full, query='[]', **kw):
        body = _json.dumps(payload).encode() if payload is not None else b''
        args = list(signed(method, path, body, str(uuid4()) if method != 'GET' else None, op=operator(permissions=permissions), **kw))
        if query != '[]':
            q = _json.loads(query)
            args[6] = query
            # sign with the canonical query
            nonce = b64(os.urandom(16)); ts = now(); args[1], args[2] = ts, nonce
            canon = '\n'.join(['BRI-INTEGRATION-V1', method, path, '&'.join(f'{a}={b}' for a, b in sorted(q)), ts, nonce, '', 'brs-test-1',
                               hashlib.sha256(args[7].encode()).hexdigest(), hashlib.sha256(body).hexdigest()])
            args[9] = b64(key.sign(canon.encode()))
        with api.transaction():
            rid, operation, _ = api.execute('SELECT * FROM bri.integration_verify(%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)', args).fetchone()
            return api.execute(ops[operation], (rid,)).fetchone()

    def fails(code, *a, **kw):
        try:
            call(*a, **kw)
        except psycopg.Error as exc:
            assert f'integration:{code}' in str(exc), (code, str(exc))
            return exc
        raise AssertionError(f'{code} expected')

    customer = str(uuid4())
    status, env = call('POST', '/integration/v1/environments',
                       {'brs_environment_ref': 'BRS-ENV-00042', 'brs_customer_id': customer, 'name': 'Noorderzon Zorg', 'organisation_type': 'Healthcare'})
    assert status == 201 and env['tenant_id'] == 'tenant-brs-env-00042' and env['entitlements']['revision'] == 0, env
    assert env['activation']['activated'] is False and env['setup_mode']['status'] == 'not_used' and env['administrators'] == []
    status, again = call('POST', '/integration/v1/environments',
                         {'brs_environment_ref': 'BRS-ENV-00042', 'brs_customer_id': customer, 'name': 'Noorderzon Zorg', 'organisation_type': 'Healthcare'})
    assert status == 200 and again['tenant_id'] == env['tenant_id']
    fails('environment_conflict', 'POST', '/integration/v1/environments',
          {'brs_environment_ref': 'BRS-ENV-00042', 'brs_customer_id': str(uuid4()), 'name': 'Noorderzon Zorg', 'organisation_type': 'Healthcare'})
    assert call('GET', '/integration/v1/environments', query='[["brs_environment_ref","BRS-ENV-00042"]]')[0]['tenant_id'] == 'tenant-brs-env-00042'
    # Link the existing customer once; nothing changes; its creation time (Setup Mode period) is kept.
    linked = call('POST', '/integration/v1/environments/link', {'brs_environment_ref': 'BRS-ENV-00007', 'brs_customer_id': str(uuid4()), 'tenant_id': T})[0]
    assert linked['tenant_id'] == T and linked['entitlements']['revision'] == 0 and linked['activation']['activated'] is True, linked
    fails('environment_conflict', 'POST', '/integration/v1/environments/link', {'brs_environment_ref': 'BRS-ENV-00008', 'brs_customer_id': str(uuid4()), 'tenant_id': T})
    # Entitlement revisions: apply, identical replay, conflicting and older revisions, suspension needs the lifecycle
    # permission and a reason.
    path = f'/integration/v1/environments/{T}/entitlements'
    r1 = call('PUT', path, {'revision': 1, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'active'})[0]
    assert r1['changed'] is True and r1['revision'] == 1, r1
    assert call('PUT', path, {'revision': 1, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'active'})[0]['changed'] is False
    exc = fails('stale_revision', 'PUT', path, {'revision': 1, 'modules': {'knowledge': False, 'ai': False}, 'service_status': 'active'})
    assert 'revision_content_differs' in str(exc.diag.message_hint)
    fails('operator_not_permitted', 'PUT', path, {'revision': 2, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'suspended', 'reason': 'Contract ended'},
          permissions=['bri.entitlements.manage'])
    fails('validation_failed', 'PUT', path, {'revision': 2, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'suspended'})
    fails('validation_failed', 'PUT', path, {'revision': 2, 'modules': {'knowledge': True}, 'service_status': 'active'})
    r3 = call('PUT', path, {'revision': 3, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'suspended', 'reason': 'Contract ended'})[0]
    assert r3['changed'] is True and r3['service_status'] == 'suspended'
    assert call('GET', f'/integration/v1/environments/{T}')[0]['service_status'] == 'suspended'
    r4 = call('PUT', path, {'revision': 4, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'active', 'reason': 'Renewal signed'})[0]
    assert r4['service_status'] == 'active'
    exc = fails('stale_revision', 'PUT', path, {'revision': 2, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'active'})
    assert 'older_revision' in str(exc.diag.message_hint)
    fails('environment_not_linked', 'PUT', '/integration/v1/environments/tenant-brs/entitlements',
          {'revision': 1, 'modules': {'knowledge': True, 'ai': False}, 'service_status': 'active'})
    fails('environment_not_linked', 'GET', '/integration/v1/environments/tenant-brs')

    # The integration login can execute nothing else.
    try:
        with api.transaction():
            api.execute("SELECT bri.register_integration_key('brs-evil', %s, bri.integration_operations(), 30)", (b64(public),))
        raise AssertionError('key registration by the integration login')
    except psycopg.errors.InsufficientPrivilege:
        pass
    api.close()


def install_0014(migration):
    with migration.transaction():
        migration.execute((FOLDER / '0014_commercial_integration.sql').read_text(), prepare=False)
    for name in ('0014_commercial_integration_readback.sql', '0013_customer_workspace_foundation_readback.sql',
                 '0012_customer_admin_communications_readback.sql', '0011_customer_admin_onboarding_readback.sql',
                 '0009_platform_customer_insight_readback.sql'):
        migration.execute((FOLDER / name).read_text(), prepare=False)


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

            def as_admin(who):
                time.sleep(1.1)  # a sign-in must be newer than the latest security change (whole seconds)
                sign_in(verifier, who)
                assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
                fresh()

            def ask(method, path, body=None, expect=202):
                r = client.request(method, path, headers=AUTH, json=body)
                assert r.status_code == expect, (method, path, r.status_code, r.text)
                return r.json().get('request_id') if expect == 202 else r.json()

            def approvals():
                return {x['request_id']: x for x in client.get('/v1/customer-admin/approvals', headers=AUTH).json()['requests']}

            def decide(rid, approve=True, reason=None):
                if approve:
                    return client.post(f'/v1/customer-admin/approvals/{rid}/approve', headers=AUTH)
                return client.post(f'/v1/customer-admin/approvals/{rid}/reject', headers=AUTH, json={'reason': reason} if reason else {})

            ada_p, cy_p, ex_p = principal['ada@example.invalid'], principal['cy@example.invalid'], principal['existing@example.invalid']
            root = owner.execute("SELECT node_id FROM bri.org_nodes WHERE tenant_id=%s AND parent_node_id IS NULL", (T,)).fetchone()[0]
            sign_in(verifier, ada)
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            assert client.get('/v1/me/workspaces', headers=AUTH).json()['modules'] == ['ai', 'knowledge']
            assert client.get('/v1/library', headers=AUTH).status_code == 200 and client.get('/v1/library', headers=AUTH).json()['records'] == []
            assert client.post('/v1/library', headers=AUTH, json={'title': 'x', 'body': 'y', 'category': 'policy', 'scope_node_id': 'x'}).status_code == 403
            fresh()
            editors_req = ask('POST', '/v1/customer-admin/roles', {'name': 'Editors', 'permissions': ['knowledge:publish', 'knowledge:propose', 'knowledge:read']})
            reviewers_req = ask('POST', '/v1/customer-admin/roles', {'name': 'Reviewers', 'permissions': ['ai_question:ask', 'knowledge:read', 'knowledge:review']})
            assert client.get('/v1/customer-admin/people', headers=AUTH).json()['roles'] == []  # pending requests change nothing
            own = decide(editors_req)
            assert own.status_code == 403 and 'own request' in own.json()['detail'], own.text
            bad = client.post('/v1/customer-admin/roles', headers=AUTH, json={'name': 'Bad', 'permissions': ['platform:tenant:manage']})
            assert bad.status_code == 422
            editors = approvals()[editors_req]['target']
            dup = client.put(f'/v1/customer-admin/roles/{editors}', headers=AUTH, json={'name': 'Editors', 'permissions': ['knowledge:read']})
            assert dup.status_code == 409 and 'already waiting' in dup.json()['detail'], dup.text
            stale(16)
            assert client.post('/v1/customer-admin/roles', headers=AUTH, json={'name': 'Late', 'permissions': []}).status_code == 403
            fresh()
            mia_req = ask('POST', '/v1/customer-admin/members', {'email': 'mia@example.invalid', 'first_name': 'Mia', 'last_name': 'Member', 'method': 'temporary_password'})
            assert client.post('/v1/customer-admin/members', headers=AUTH, json={'email': 'mia@example.invalid', 'first_name': 'M', 'last_name': 'M', 'method': 'temporary_password'}).status_code == 409
            taken = client.post('/v1/customer-admin/members', headers=AUTH, json={'email': 'cy@example.invalid', 'first_name': 'C', 'last_name': 'Y', 'method': 'temporary_password'})
            assert taken.status_code == 409 and 'already has a BRI account' in taken.json()['detail']
            assert str(mia_req) and not owner.execute("SELECT count(*) FROM auth.users WHERE email='mia@example.invalid'").fetchone()[0]

            as_admin(cy)
            listed = approvals()
            assert [listed[x]['status'] for x in (editors_req, reviewers_req, mia_req)] == ['pending'] * 3
            assert listed[editors_req]['can_decide'] and listed[editors_req]['requested_by'] == 'Ada Admin', listed[editors_req]
            assert listed[editors_req]['title'] == 'Create role “Editors”' and listed[editors_req]['before'] == [{'label': 'Role', 'value': 'Does not exist yet'}]
            assert client.get('/v1/customer-admin/approvals/summary', headers=AUTH).json() == {'awaiting': 3}
            for rid in (editors_req, reviewers_req):
                r = decide(rid)
                assert r.status_code == 200 and r.json()['status'] == 'completed', r.text
            assert decide(editors_req).status_code == 409  # never executed twice
            r = decide(mia_req)
            assert r.status_code == 200 and r.json()['status'] == 'completed' and r.json()['setup'] == 'temporary_password', r.text
            mia_password, mia_principal = r.json()['temporary_password'], r.json()['principal_id']
            assert len(mia_password) >= 16
            history = json.dumps(owner.execute("SELECT json_agg(e) FROM bri.security_audit_events e").fetchone()[0]) + \
                json.dumps(owner.execute("SELECT json_agg(r) FROM bri.admin_change_requests r").fetchone()[0])
            assert mia_password not in history
            roles = {x['name']: x['role_id'] for x in client.get('/v1/customer-admin/people', headers=AUTH).json()['roles']}
            reviewers = roles['Reviewers']
            assert roles['Editors'] == editors
            checks.append('R4-2a. administrative changes are requests: a pending request changes nothing; the requesting administrator '
                          'cannot approve it (403); a second eligible administrator approves and it is applied once; conflicting '
                          'requests, permissions outside the allowlist and stale authentication are refused; a user is created at '
                          'the provider only after approval (temporary password shown once, never stored or audited)')

            # An administrator requests a change to their own role; a second administrator approves it.
            as_admin(ada)
            own_role = ask('POST', '/v1/customer-admin/assignments', {'principal_id': ada_p, 'role_id': reviewers, 'scope_node_id': root, 'assign': True})
            assert approvals()[own_role]['self_change'] is True and approvals()[own_role]['can_decide'] is False
            assert decide(own_role).status_code == 403
            mia_editor = ask('POST', '/v1/customer-admin/assignments', {'principal_id': mia_principal, 'role_id': editors, 'scope_node_id': root, 'assign': True})
            # Indirect escalation: a role is changed while an assignment of it waits; the waiting assignment becomes stale.
            temp_req = ask('POST', '/v1/customer-admin/roles', {'name': 'Temporary', 'permissions': ['knowledge:read']})
            as_admin(cy)
            assert decide(temp_req).json()['status'] == 'completed'
            temporary = approvals()[temp_req]['target']
            as_admin(ada)
            assign_temp = ask('POST', '/v1/customer-admin/assignments', {'principal_id': mia_principal, 'role_id': temporary, 'scope_node_id': root, 'assign': True})
            as_admin(cy)
            widen = ask('PUT', f'/v1/customer-admin/roles/{temporary}', {'name': 'Temporary', 'permissions': ['knowledge:publish', 'knowledge:read']})
            for rid in (own_role, mia_editor):
                assert decide(rid).json()['status'] == 'completed'
            as_admin(ada)
            assert decide(widen).json()['status'] == 'completed'
            as_admin(cy)
            r = decide(assign_temp).json()
            assert r['status'] == 'failed' and 'configuration changed' in r['outcome'], r
            assert not owner.execute("SELECT count(*) FROM bri.auth_role_assignments WHERE role_id=%s AND status='active'", (temporary,)).fetchone()[0]
            delete_temp = ask('DELETE', f'/v1/customer-admin/roles/{temporary}')
            unwanted = ask('POST', '/v1/customer-admin/structure', {'name': 'Unwanted', 'node_type': 'team', 'parent_node_id': root})
            withdrawn = ask('POST', '/v1/customer-admin/structure', {'name': 'Never mind', 'node_type': 'team', 'parent_node_id': root})
            assert client.post(f'/v1/customer-admin/approvals/{withdrawn}/withdraw', headers=AUTH).json()['status'] == 'withdrawn'
            as_admin(ada)
            assert decide(delete_temp).json()['status'] == 'completed'
            assert decide(unwanted, False).status_code == 422  # a rejection needs a reason
            r = decide(unwanted, False, 'We organise by department, not by team.')
            assert r.json()['status'] == 'rejected'
            assert approvals()[unwanted]['rejection_reason'] == 'We organise by department, not by team.' and approvals()[unwanted]['reviewed_by'] == 'Ada Admin'
            assert decide(withdrawn).status_code == 409
            checks.append('R4-2b. an administrator requests a role for themselves and a second administrator approves it; changing a '
                          'role while an assignment of it waits makes that assignment stale and it is refused at execution '
                          '(indirect escalation); rejection needs a reason; requests can be withdrawn; decided requests stay decided')

            # Users: emergency suspension is immediate; restoring and new sign-in details need approval.
            as_admin(ada)
            assert client.post(f'/v1/customer-admin/members/{mia_principal}/suspension', headers=AUTH).json()['status'] == 'suspended'
            restore = ask('POST', f'/v1/customer-admin/people/{mia_principal}/restore', {'administrator': False})
            assert client.post(f'/v1/customer-admin/members/{mia_principal}/credentials', headers=AUTH,
                               json={'method': 'temporary_password'}).status_code == 422  # suspended: not until restored
            as_admin(cy)
            assert decide(restore).json()['status'] == 'completed'
            again = ask('POST', f'/v1/customer-admin/members/{mia_principal}/credentials', {'method': 'temporary_password'})
            as_admin(ada)
            r = decide(again)
            assert r.json()['status'] == 'completed' and r.json()['temporary_password'] not in (mia_password, None), r.text
            assert client.post(f'/v1/customer-admin/members/{cy_p}/suspension', headers=AUTH).status_code == 409

            # Minimum of two eligible administrator accounts: checked at request and again at execution.
            as_admin(ada)
            assert [p['eligible'] for p in client.get('/v1/customer-admin/people', headers=AUTH).json()['people'] if p['kind'] == 'administrator'].count(True) == 3
            remove_cy = ask('POST', f'/v1/customer-admin/people/{cy_p}/administrator', {'appoint': False})
            remove_ex = ask('POST', f'/v1/customer-admin/people/{ex_p}/administrator', {'appoint': False})
            as_admin(existing)
            assert decide(remove_cy).json()['status'] == 'completed'
            r = decide(remove_ex).json()  # would leave one eligible administrator account
            assert r['status'] == 'failed' and 'At least two eligible administrator accounts' in r['outcome'], r
            as_admin(ada)
            refused = client.post(f'/v1/customer-admin/people/{ex_p}/administrator', headers=AUTH, json={'appoint': False})
            assert refused.status_code == 409 and 'At least two eligible' in refused.json()['detail'], refused.text
            appoint = ask('POST', f'/v1/customer-admin/people/{cy_p}/administrator', {'appoint': True})
            as_admin(existing)
            assert decide(appoint).json()['status'] == 'completed'
            time.sleep(1.1)
            sign_in(verifier, cy)
            assert client.post('/v1/customer-administrator/confirmation', headers=AUTH).status_code == 200  # appointed: confirms
            as_admin(ada)
            assert [p['eligible'] for p in client.get('/v1/customer-admin/people', headers=AUTH).json()['people'] if p['kind'] == 'administrator'].count(True) == 3
            checks.append('R4-2c. users: emergency suspension is immediate, restoring and new sign-in details need approval; '
                          'administrators: removal is refused at request and at execution when fewer than two eligible '
                          'administrator accounts would remain; an appointed administrator confirms with their own authenticator')

            # Isolation and database enforcement.
            other = owner.execute("SELECT principal_id FROM bri.auth_tenant_memberships WHERE tenant_id<>%s LIMIT 1", (T,)).fetchone()[0]
            r = client.post('/v1/customer-admin/assignments', headers=AUTH, json={'principal_id': str(other), 'role_id': reviewers, 'scope_node_id': root, 'assign': True})
            assert r.status_code == 422 and 'not part of this organisation' in r.json()['detail']
            assert decide(uuid4()).status_code == 404
            with psycopg.connect(app_dsn) as app_conn:
                app_conn.execute("SELECT set_config('bri.tenant_id', %s, false)", (T,))
                try:
                    app_conn.execute("INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name,parent_node_id) VALUES (%s,'unit-direct','team','Direct',%s)", (T, root))
                    raise AssertionError('direct structure write allowed')
                except psycopg.errors.InsufficientPrivilege:
                    pass
            with cluster.connect('bri_customer_admin_api') as api_conn:
                for sql in ("SELECT bri.admin_change_housekeeping('x')", 'SELECT count(*) FROM bri.admin_change_requests'):
                    try:
                        api_conn.execute(sql)
                        raise AssertionError(f'{sql} allowed')
                    except psycopg.errors.InsufficientPrivilege:
                        api_conn.rollback()
            audit = client.get('/v1/customer-admin/audit', headers=AUTH).json()['events']
            kinds = {e['type'] for e in audit}
            assert {'tenant.change.requested', 'tenant.change.approved', 'tenant.change.completed', 'tenant.change.rejected',
                    'tenant.change.withdrawn', 'tenant.change.failed', 'tenant.role.saved', 'tenant.role.deleted', 'tenant.role.assigned',
                    'tenant.member.added', 'tenant.member.suspended', 'tenant.member.restored', 'tenant.member.credentials_issued',
                    'tenant.client_admin.removed', 'tenant.client_admin.appointed', 'tenant.client_admin.confirmed',
                    'platform.customer.module_enabled'} <= kinds, kinds
            trail = [e['type'] for e in reversed(audit) if e['request_id'] == own_role]
            assert trail == ['tenant.change.requested', 'tenant.change.approved', 'tenant.role.assigned', 'tenant.change.completed'], trail
            checks.append('R4-2d. customer isolation (another organisation\'s people and unknown requests refused); the API role cannot '
                          'write the structure or the requests directly; every request has its complete history '
                          '(requested, approved or rejected, applied or not)')

            finance_req = ask('POST', '/v1/customer-admin/structure', {'name': 'Finance', 'node_type': 'department', 'parent_node_id': root})
            as_admin(cy)
            assert decide(finance_req).json()['status'] == 'completed'
            finance = approvals()[finance_req]['target']
            team_req = ask('POST', '/v1/customer-admin/structure', {'name': 'Payroll', 'node_type': 'team', 'parent_node_id': finance})
            as_admin(ada)
            assert decide(team_req).json()['status'] == 'completed'
            team = approvals()[team_req]['target']
            assert client.put(f'/v1/customer-admin/structure/{finance}', headers=AUTH, json={'name': 'Finance', 'node_type': 'department', 'parent_node_id': team}).status_code == 422
            assert client.delete(f'/v1/customer-admin/structure/{finance}', headers=AUTH).status_code == 409  # still has a team
            drop = ask('DELETE', f'/v1/customer-admin/structure/{team}')
            assert client.delete(f'/v1/customer-admin/structure/{root}', headers=AUTH).status_code == 422
            as_admin(cy)
            assert decide(drop).json()['status'] == 'completed'
            assert {n['name'] for n in client.get('/v1/customer-admin/structure', headers=AUTH).json()['nodes']} >= {'Finance'}
            checks.append('R4-3. organisation structure through approval: departments and teams added, cycles refused, units in use and the root protected')

            # R4-7. Batches: prepared as drafts, submitted together, decided individually or several at once; dependent
            # changes are applied together in a safe order, or not at all.
            as_admin(ada)
            batch = client.post('/v1/customer-admin/batches', headers=AUTH, json={'title': 'Legal set-up'}).json()['batch_id']
            inb = f'?batch={batch}'
            legal = ask('POST', '/v1/customer-admin/structure' + inb, {'name': 'Legal', 'node_type': 'department', 'parent_node_id': root})
            drafts = approvals()
            assert drafts[legal]['status'] == 'draft' and drafts[legal]['batch_title'] == 'Legal set-up'
            legal_unit = drafts[legal]['target']
            contracts = ask('POST', '/v1/customer-admin/structure' + inb, {'name': 'Contracts', 'node_type': 'team', 'parent_node_id': legal_unit})
            readers = ask('POST', '/v1/customer-admin/roles' + inb, {'name': 'Legal readers', 'permissions': ['knowledge:read']})
            readers_role = approvals()[readers]['target']
            give = ask('POST', '/v1/customer-admin/assignments' + inb, {'principal_id': mia_principal, 'role_id': readers_role, 'scope_node_id': legal_unit, 'assign': True})
            facilities = ask('POST', '/v1/customer-admin/structure' + inb, {'name': 'Facilities', 'node_type': 'department', 'parent_node_id': root})
            deps = approvals()
            assert sorted(deps[give]['depends_on']) == sorted([legal, readers]) and deps[contracts]['depends_on'] == [legal], (deps[give]['depends_on'], deps[contracts]['depends_on'], legal, readers)
            assert client.post('/v1/customer-admin/roles' + inb, headers=AUTH, json={'name': 'Bad', 'permissions': ['platform:tenant:manage']}).status_code == 422
            assert client.put(f'/v1/customer-admin/roles/{readers_role}' + inb, headers=AUTH, json={'name': 'Legal readers', 'permissions': ['knowledge:read']}).status_code == 409
            assert owner.execute("SELECT count(*) FROM bri.org_nodes WHERE tenant_id=%s AND display_name='Legal'", (T,)).fetchone()[0] == 0
            as_admin(cy)
            assert legal not in approvals() and client.get('/v1/customer-admin/approvals/summary', headers=AUTH).json()['awaiting'] == 0  # drafts are private
            as_admin(ada)
            r = client.post(f'/v1/customer-admin/batches/{batch}/submit', headers=AUTH)
            assert r.status_code == 200 and r.json()['changes'] == 5, r.text
            as_admin(cy)
            listed = approvals()
            assert all(listed[x]['status'] == 'pending' and listed[x]['batch_title'] == 'Legal set-up' for x in (legal, contracts, readers, give, facilities))
            assert decide(facilities, False, 'Facilities is managed by the landlord.').json()['status'] == 'rejected'
            only_dependent = client.post('/v1/customer-admin/approvals/approve', headers=AUTH, json={'request_ids': [give]}).json()['results']
            assert only_dependent == [{'request_id': give, 'status': 'pending', 'outcome': 'Select this together with the change it depends on. Nothing was decided.',
                                       'kind': 'role.assign'}], only_dependent
            mine = client.post('/v1/customer-admin/approvals/approve', headers=AUTH, json={'request_ids': [give, contracts, readers, legal]}).json()['results']
            assert {x['request_id']: x['status'] for x in mine} == {give: 'completed', contracts: 'completed', readers: 'completed', legal: 'completed'}, mine
            assert owner.execute("SELECT count(*) FROM bri.auth_role_assignments WHERE tenant_id=%s AND role_id=%s AND scope_node_id=%s AND status='active'",
                                 (T, readers_role, legal_unit)).fetchone()[0] == 1
            # Atomic group: the user is suspended after submission, so the assignment fails and its unit and role stay unapplied too.
            as_admin(ada)
            batch2 = client.post('/v1/customer-admin/batches', headers=AUTH, json={'title': 'Archive'}).json()['batch_id']
            archive = ask('POST', f'/v1/customer-admin/structure?batch={batch2}', {'name': 'Archive', 'node_type': 'department', 'parent_node_id': root})
            archive_unit = approvals()[archive]['target']
            archivists = ask('POST', f'/v1/customer-admin/roles?batch={batch2}', {'name': 'Archivists', 'permissions': ['knowledge:read']})
            archivists_role = approvals()[archivists]['target']
            archive_give = ask('POST', f'/v1/customer-admin/assignments?batch={batch2}', {'principal_id': mia_principal, 'role_id': archivists_role, 'scope_node_id': archive_unit, 'assign': True})
            assert client.post(f'/v1/customer-admin/batches/{batch2}/submit', headers=AUTH).status_code == 200
            assert client.post(f'/v1/customer-admin/members/{mia_principal}/suspension', headers=AUTH).status_code == 200
            as_admin(cy)
            results = {x['request_id']: x for x in client.post('/v1/customer-admin/approvals/approve', headers=AUTH,
                                                                json={'request_ids': [archive, archivists, archive_give]}).json()['results']}
            assert {k: v['status'] for k, v in results.items()} == {archive: 'failed', archivists: 'failed', archive_give: 'failed'}, results
            assert 'person, role or unit is not available' in results[archive_give]['outcome'] and 'group was left unchanged' in results[archive]['outcome']
            assert owner.execute("SELECT count(*) FROM bri.org_nodes WHERE tenant_id=%s AND node_id=%s", (T, archive_unit)).fetchone()[0] == 0
            assert owner.execute("SELECT count(*) FROM bri.app_roles WHERE tenant_id=%s AND role_id=%s", (T, archivists_role)).fetchone()[0] == 0
            as_admin(ada)
            back = ask('POST', f'/v1/customer-admin/people/{mia_principal}/restore', {'administrator': False})
            as_admin(cy)
            assert decide(back).json()['status'] == 'completed'
            as_admin(ada)
            trail = [e['type'] for e in reversed(client.get('/v1/customer-admin/audit', headers=AUTH).json()['events']) if e['request_id'] == give]
            assert trail == ['tenant.change.requested', 'tenant.change.approved', 'tenant.role.assigned', 'tenant.change.completed'], trail
            checks.append('R4-7. batches: changes prepared as private drafts (dependencies recorded, conflicts and escalation refused), '
                          'submitted together; the approver rejects one, cannot apply a dependent change without its '
                          'prerequisites, and approves the rest in one action in a safe order; when one change of a dependent '
                          'group fails at execution none of the group is applied; every change keeps its own history')

            # R4-8. Organisation Setup Mode.
            verifier.identity = platform_identity
            stale(30)
            state = client.get(f'/v1/platform/customers/{T}/setup-mode', headers=AUTH).json()
            created = owner.execute("SELECT created_at FROM bri.tenants WHERE tenant_id=%s", (T,)).fetchone()[0]
            assert state['active'] is False and state['can_enable'] is True, state
            on = client.put(f'/v1/platform/customers/{T}/setup-mode', headers=AUTH, json={'enabled': True})
            assert on.status_code == 200 and on.json()['active'] is True, on.text
            from datetime import datetime as _dt, timedelta as _td
            assert _dt.fromisoformat(on.json()['expires_at']) == created + _td(days=90)
            again = client.put(f'/v1/platform/customers/{T}/setup-mode', headers=AUTH, json={'enabled': True})
            assert again.status_code == 409 and 'cannot be restarted' in again.json()['detail']
            assert client.get('/v1/customer-admin/people', headers=AUTH).status_code == 403   # no customer access for BRS
            for sql in ("UPDATE bri.customer_setup_mode SET expires_at=expires_at+interval '1 day' WHERE tenant_id=%s",):
                try:
                    with owner.transaction():
                        owner.execute(sql, (T,))
                    raise AssertionError('setup mode extended')
                except psycopg.errors.InsufficientPrivilege:
                    pass
            def aged_admin(who, minutes=40):
                """A sign-in (password, then authenticator) and BRI session that happened `minutes` ago."""
                as_admin(who)
                pid = owner.execute("SELECT principal_id FROM bri.auth_identity_links WHERE auth_user_id=%s", (who,)).fetchone()[0]
                with owner.transaction():
                    owner.execute("UPDATE bri.auth_sessions SET started_at=started_at-make_interval(mins=>%s+1) WHERE principal_id=%s AND revoked_at IS NULL", (minutes, pid))
                    owner.execute("UPDATE bri.session_guards SET primary_after=primary_after-make_interval(mins=>%s+1), "
                                  "latest_provider_change=latest_provider_change-make_interval(mins=>%s+1) WHERE principal_id=%s", (minutes, minutes, pid))
                for evidence in ('primary_authenticated_at', 'totp_authenticated_at'):
                    object.__setattr__(verifier.identity, evidence, int(time.time()) - minutes * 60)

            # A sign-in (password, then authenticator) 40 minutes ago: enough in setup mode for permitted changes only.
            aged_admin(ada)
            unit = ask('POST', '/v1/customer-admin/structure', {'name': 'Projects', 'node_type': 'department', 'parent_node_id': root}, expect=200)
            assert unit['status'] == 'completed' and unit['setup_mode'] is True, unit
            role = ask('POST', '/v1/customer-admin/roles', {'name': 'Project readers', 'permissions': ['knowledge:read']}, expect=200)
            project_role = approvals()[role['request_id']]['target']
            ask('POST', '/v1/customer-admin/assignments', {'principal_id': mia_principal, 'role_id': project_role, 'scope_node_id': root, 'assign': True}, expect=200)
            sam = ask('POST', '/v1/customer-admin/members', {'email': 'sam@example.invalid', 'first_name': 'Sam', 'last_name': 'Setup', 'method': 'temporary_password'}, expect=200)
            assert sam['status'] == 'completed' and len(sam['temporary_password']) >= 16, sam
            # Still a second administrator: administrators, restoration, own access, widening a role one holds.
            refused = client.post(f'/v1/customer-admin/people/{mia_principal}/administrator', headers=AUTH, json={'appoint': True})
            assert refused.status_code == 403 and 'within the last 15 minutes' in refused.json()['detail'], refused.text
            for path, body in ((f'/v1/customer-admin/people/{mia_principal}/administrator', {'appoint': True}),
                               ('/v1/customer-admin/assignments', {'principal_id': ada_p, 'role_id': project_role, 'scope_node_id': root, 'assign': True})):
                assert client.post(path, headers=AUTH, json=body).status_code == 403  # 40 minutes: not enough for these
            as_admin(ada)
            appoint_mia = ask('POST', f'/v1/customer-admin/people/{mia_principal}/administrator', {'appoint': True})
            own = ask('POST', '/v1/customer-admin/assignments', {'principal_id': ada_p, 'role_id': project_role, 'scope_node_id': root, 'assign': True})
            widen = ask('PUT', f'/v1/customer-admin/roles/{reviewers}', {'name': 'Reviewers', 'permissions': ['ai_question:ask', 'knowledge:publish', 'knowledge:read', 'knowledge:review']})
            assert all(approvals()[x]['status'] == 'pending' for x in (appoint_mia, own, widen))
            for x in (appoint_mia, own, widen):
                assert client.post(f'/v1/customer-admin/approvals/{x}/withdraw', headers=AUTH).status_code == 200
            kinds = [e['type'] for e in client.get('/v1/customer-admin/audit', headers=AUTH).json()['events']]
            assert kinds.count('tenant.change.setup_applied') == 4 and 'platform.customer.setup_mode_enabled' in kinds
            assert client.get('/v1/customer-admin/setup', headers=AUTH).json()['active'] is True
            assert client.post('/v1/customer-admin/setup/end', headers=AUTH).json()['active'] is False  # ended early
            aged_admin(ada)
            assert client.post('/v1/customer-admin/structure', headers=AUTH, json={'name': 'Late', 'node_type': 'team', 'parent_node_id': root}).status_code == 403
            verifier.identity = platform_identity
            stale(30)
            assert client.put(f'/v1/platform/customers/{T}/setup-mode', headers=AUTH, json={'enabled': True}).status_code == 409
            state = client.get(f'/v1/platform/customers/{T}/setup-mode', headers=AUTH).json()
            assert state['active'] is False and state['ended_at'] and state['can_enable'] is False
            checks.append('R4-8. Organisation Setup Mode: enabled once by BRS, ending 90 days after the customer was created, never '
                          'extended or restarted, ended early; while active an eligible administrator applies structure, users, '
                          'roles and assignments at once with a 60-minute authenticator window, while administrator changes, '
                          'own access and widening a held role still need a second administrator (15-minute window); fully audited; '
                          'no BRS access to customer administration')

            # R4-9. Mandatory password replacement: a temporary password never opens a BRI session.
            sam_account = owner.execute("SELECT id FROM auth.users WHERE email='sam@example.invalid'").fetchone()[0]
            time.sleep(1.1)
            sign_in(verifier, sam_account)  # password and authenticator, but still the temporary password
            object.__setattr__(verifier.identity, 'password_change_required', owner.execute(
                "SELECT raw_app_meta_data->>'bri_password_change_required' FROM auth.users WHERE id=%s", (sam_account,)).fetchone()[0] == 'true')
            r = client.post('/v1/auth/session', headers=AUTH)
            assert r.status_code == 403 and r.headers.get('x-bri-auth-outcome') == 'password-change-required', (r.status_code, r.text)
            assert client.post('/v1/account/initial-password', headers=AUTH, json={'password': 'Sam-own-Password-2026'}).status_code == 204
            time.sleep(1.1)
            sign_in(verifier, sam_account)
            object.__setattr__(verifier.identity, 'password_change_required', owner.execute(
                "SELECT raw_app_meta_data->>'bri_password_change_required' FROM auth.users WHERE id=%s", (sam_account,)).fetchone()[0] == 'true')
            assert client.post('/v1/auth/session', headers=AUTH).status_code == 201
            checks.append('R4-9. a user with a temporary password and an authenticator is refused a BRI session until they have chosen '
                          'their own password (the restricted account setup remains available); afterwards the session starts')

            mia = owner.execute("SELECT id FROM auth.users WHERE email='mia@example.invalid'").fetchone()[0]
            sign_in(verifier, mia)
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

            # Emergency suspension of administrators is immediate, even below the minimum; restoring then needs a second
            # eligible administrator, and without one the existing platform recovery applies.
            as_admin(ada)
            bob_p = principal['bob@example.invalid']
            r = client.post(f'/v1/customers/{T}/administrators/{ex_p}/suspension', headers=AUTH)
            assert r.status_code == 200 and r.json()['governance_state'] == 'normal', r.text
            r = client.post(f'/v1/customers/{T}/administrators/{cy_p}/suspension', headers=AUTH)
            assert r.status_code == 200 and r.json()['eligible_administrators'] == 1 and r.json()['governance_state'] == 'degraded', r.text
            assert client.post(f'/v1/customers/{T}/administrators/{bob_p}/suspension', headers=AUTH).status_code == 200
            restore_cy = ask('POST', f'/v1/customer-admin/people/{cy_p}/restore', {'administrator': True})
            assert decide(restore_cy).status_code == 403 and approvals()[restore_cy]['status'] == 'pending'
            assert client.get('/v1/customer-admin/approvals', headers=AUTH).json()['can_approve'] is True
            replacement = uuid4()
            owner.execute("INSERT INTO auth.users(id,email,email_confirmed_at,raw_app_meta_data,is_anonymous) VALUES "
                          "(%s,'replacement@example.invalid',clock_timestamp(),'{\"provider\":\"email\"}',false)", (replacement,))
            verifier.identity = platform_identity
            stale(30)
            r = client.post(f'/v1/platform/customers/{T}/recovery-administrators', headers=AUTH,
                            json={'provider_user_id': str(replacement), 'mailbox': 'replacement@example.invalid'})
            assert r.status_code == 201, r.text
            kinds = [e['type'] for e in (as_admin(ada) or client.get('/v1/customer-admin/audit', headers=AUTH).json()['events'])]
            assert {'tenant.client_admin.suspended', 'platform.client_admin.recovery_prepared'} <= set(kinds), kinds
            checks.append('R4-6. emergency suspension of administrators is immediate even below two eligible accounts (degraded); '
                          'the restoration request waits for a second eligible administrator; the existing platform recovery '
                          'prepares a replacement administrator; all of it is in the administrative history')

            # --- DB-7 (0014): customer suspension and reactivation ---
            owner.execute('CREATE ROLE bri_integration_api LOGIN NOINHERIT')
            install_0014(migration)
            os.environ['BRI_CUSTOMER_SUSPENSION'] = 'qualified'
            records_before = owner.execute('SELECT count(*) FROM bri.library_records WHERE tenant_id=%s', (T,)).fetchone()[0]
            people_before = owner.execute("SELECT count(*) FROM bri.auth_tenant_memberships WHERE tenant_id=%s", (T,)).fetchone()[0]
            roles_before = owner.execute("SELECT count(*) FROM bri.auth_role_assignments WHERE tenant_id=%s", (T,)).fetchone()[0]
            modules_before = owner.execute("SELECT module, enabled FROM bri.customer_modules WHERE tenant_id=%s ORDER BY 1", (T,)).fetchall()
            as_admin(ada)
            ada_sid = verifier.identity.session_id
            assert client.get('/v1/customer-admin/people', headers=AUTH).status_code == 200
            verifier.identity = platform_identity
            stale(30)
            r = client.get(f'/v1/platform/customers/{T}/service', headers=AUTH)
            assert r.status_code == 200 and r.json()['status'] == 'active' and r.json()['history'] == [], r.text
            assert client.put(f'/v1/platform/customers/{T}/service', headers=AUTH, json={'suspended': True, 'reason': 'x'}).status_code == 422
            stale(61)
            assert client.put(f'/v1/platform/customers/{T}/service', headers=AUTH,
                              json={'suspended': True, 'reason': 'Contract ended pending renewal'}).status_code == 403
            stale(30)
            assert client.put('/v1/platform/customers/tenant-synth-noordlicht/service', headers=AUTH,
                              json={'suspended': True, 'reason': 'Not ours to suspend'}).status_code == 403
            r = client.put(f'/v1/platform/customers/{T}/service', headers=AUTH, json={'suspended': True, 'reason': 'Contract ended pending renewal'})
            assert r.status_code == 200 and r.json()['status'] == 'suspended' and r.json()['reason'] == 'Contract ended pending renewal', r.text
            assert r.json()['sessions_ended'] >= 1, r.text
            r = client.put(f'/v1/platform/customers/{T}/service', headers=AUTH, json={'suspended': True, 'reason': 'Twice'})
            assert r.status_code == 409 and 'already suspended' in r.text, r.text
            states = {c['tenant_id']: c['status'] for c in client.get('/v1/platform/customer-service', headers=AUTH).json()['customers']}
            assert states[T] == 'suspended' and states['tenant-brs'] == 'active', states
            kinds = [e['event_type'] for e in client.get('/v1/platform/audit', headers=AUTH, params={'customer': T, 'limit': 100}).json()['events']]
            assert 'platform.customer.suspended' in kinds, kinds
            # Sessions: everyone in T is signed out (a person belongs to one customer organisation); the platform
            # administrator, who holds no customer membership, keeps working.
            live = lambda sid: owner.execute('SELECT revoked_at IS NULL FROM bri.auth_sessions WHERE session_id=%s', (sid,)).fetchone()[0]
            assert live(ada_sid) is False
            assert client.get('/v1/platform/customers', headers=AUTH).status_code == 200
            # Even an old session token is refused for T's administration and library.
            sign_in(verifier, ada, ada_sid)
            fresh()
            assert client.get('/v1/customer-admin/people', headers=AUTH).status_code in (401, 403)
            assert client.get('/v1/library', headers=AUTH).status_code in (401, 403, 404)
            # The API role cannot see T's memberships or tenant data even when asked directly.
            app = cluster.connect('bri_app')
            with app.transaction():
                app.execute("SELECT set_config('bri.auth_user_id',%s,true), set_config('bri.tenant_id',%s,true)", (str(ada), T))
                assert app.execute('SELECT count(*) FROM bri.auth_tenant_memberships WHERE tenant_id=%s', (T,)).fetchone() == (0,)
                assert app.execute('SELECT count(*) FROM bri.library_records').fetchone() == (0,)
                assert app.execute('SELECT count(*) FROM bri.org_nodes').fetchone() == (0,)
            # Ada signs in again: told that the organisation is suspended (not a generic refusal).
            time.sleep(1.1)
            sign_in(verifier, ada)
            r = client.post('/v1/auth/session', headers=AUTH)
            assert r.status_code == 403 and r.headers.get('X-BRI-Auth-Outcome') == 'organisation-suspended', (r.status_code, r.headers, r.text)
            # Everything is preserved.
            assert owner.execute('SELECT count(*) FROM bri.library_records WHERE tenant_id=%s', (T,)).fetchone()[0] == records_before
            assert owner.execute("SELECT count(*) FROM bri.auth_tenant_memberships WHERE tenant_id=%s", (T,)).fetchone()[0] == people_before
            assert owner.execute("SELECT count(*) FROM bri.auth_role_assignments WHERE tenant_id=%s", (T,)).fetchone()[0] == roles_before
            assert owner.execute("SELECT module, enabled FROM bri.customer_modules WHERE tenant_id=%s ORDER BY 1", (T,)).fetchall() == modules_before
            checks.append('R5-1. suspension: only a platform administrator with authority and a 60-minute verification, always with '
                          'a reason; the customer disappears from every API session, its administration, library and tenant tables '
                          'are refused (also directly in the database); its people are signed out and told it is suspended at sign-in; '
                          'the platform administrator is unaffected; data, users, roles and modules are preserved; audited')
            # Reactivation restores access under the existing configuration.
            verifier.identity = platform_identity
            stale(30)
            r = client.put(f'/v1/platform/customers/{T}/service', headers=AUTH, json={'suspended': False, 'reason': 'Renewal signed'})
            assert r.status_code == 200 and r.json()['status'] == 'active' and len(r.json()['history']) == 2, r.text
            assert [h['status'] for h in r.json()['history']] == ['active', 'suspended']
            as_admin(ada)
            assert client.get('/v1/customer-admin/people', headers=AUTH).status_code == 200
            kinds = [e['event_type'] for e in (setattr(verifier, 'identity', platform_identity) or stale(30) or
                     client.get('/v1/platform/audit', headers=AUTH, params={'customer': T, 'limit': 100}).json()['events'])]
            assert 'platform.customer.reactivated' in kinds, kinds
            checks.append('R5-2. reactivation restores access under the existing configuration with a new sign-in; the history keeps '
                          'both reasons; audited')
            integration_verification(cluster, migration, T)
            checks.append('R5-3. the database verifies BRS-signed requests itself: a valid signature passes; a replayed nonce, a '
                          'changed body, a forged signature or a late timestamp is refused; a change needs MFA within 60 minutes '
                          '(reads within 12 hours, or the reconciliation service for reads only); the permission must be signed; the '
                          'integration login cannot register keys')
            checks.append('R5-4. integration operations: provisioning is idempotent on the BRS reference and refuses a different '
                          'customer; lookup by reference; an existing customer is linked once without change; entitlement '
                          'revisions apply, an identical replay changes nothing, a conflicting or older revision is refused; suspension '
                          'needs the lifecycle permission and a reason; unlinked customers are unreachable')
            # Once linked, the customer is suspended in BRS only; BRI's platform action refuses.
            verifier.identity = platform_identity
            stale(30)
            r = client.put(f'/v1/platform/customers/{T}/service', headers=AUTH, json={'suspended': True, 'reason': 'Local attempt'})
            assert r.status_code == 409 and 'BRS Control Centre' in r.text, r.text
            os.environ.pop('BRI_CUSTOMER_SUSPENSION', None)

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
