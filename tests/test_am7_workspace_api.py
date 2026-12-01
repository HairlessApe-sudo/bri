"""Ordinary workspace entry and safe failure contract."""
import unittest
from unittest.mock import patch

from bri.access.policy import Principal
from bri.api.authentication import AuthenticationUnavailable, MfaRejected
from bri.api.database import DatabaseUnavailable
from test_remote_auth_api import AUTH_USER_ID, ISSUER, SESSION_ID, TENANT_ID, make_app

PATH = '/v1/me/workspace'
HEADERS = {'Authorization': 'Bearer valid-supabase-token'}
PLATFORM = Principal(AUTH_USER_ID, frozenset(), (), platform_superadmin=True)
CUSTOMER = Principal(AUTH_USER_ID, frozenset({TENANT_ID}), ())


class WorkspaceApi(unittest.TestCase):
    def test_platform_only_status_binds_verified_context(self):
        client, _, db = make_app(principal=PLATFORM)
        with patch.object(db, 'read_noordlicht_status', create=True, return_value=('activated', 'meets-floor')) as read:
            result = client.get(PATH, headers=HEADERS)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), {'workspace': 'platform', 'noordlicht': {
                'activation': 'activated', 'eligibility': 'meets-floor'}})
            self.assertIn('no-store', result.headers['cache-control'])
            read.assert_called_once_with(AUTH_USER_ID, SESSION_ID, ISSUER, PLATFORM.subject_id)
            for path in (PATH + '?tenant_id=tenant-synth-zilvermeer', PATH + '?target=other'):
                self.assertEqual(client.get(path, headers=HEADERS).status_code, 400)
            self.assertEqual(client.post(PATH, headers=HEADERS).status_code, 405)
            self.assertEqual(read.call_count, 1)
        self.assertEqual(client.get('/v1/me/tenants', headers=HEADERS).json(), {'tenant_ids': []})

    def test_customer_uses_own_operability_check_not_platform_reader(self):
        client, _, db = make_app(principal=CUSTOMER)
        with patch.object(db, 'read_noordlicht_status', create=True) as read:
            result = client.get(PATH, headers=HEADERS)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), {'workspace': 'customer'})
            self.assertEqual(db.protected_scopes, [(TENANT_ID, AUTH_USER_ID, SESSION_ID, CUSTOMER.subject_id, ISSUER)])
            db.operational = False
            result = client.get(PATH, headers=HEADERS)
            self.assertEqual(result.status_code, 403)
            self.assertEqual(result.headers['x-bri-auth-outcome'], 'no-tenant-access')
            read.assert_not_called()

    def test_explicit_failure_reasons_without_reclassifying_generic_401(self):
        for path, method in ((PATH, 'GET'), ('/v1/auth/session', 'POST')):
            for error, status, code in ((MfaRejected('fixture diagnostic'), 401, 'mfa-required'),
                                        (AuthenticationUnavailable('fixture diagnostic'), 503, 'auth-unavailable')):
                with self.subTest(path=path, code=code):
                    client, verifier, _ = make_app(principal=PLATFORM)
                    with patch.object(verifier, 'verify', side_effect=error):
                        response = client.request(method, path, headers=HEADERS)
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(response.headers['x-bri-auth-outcome'], code)
                    self.assertNotIn('fixture diagnostic', response.text)
            client, _, _ = make_app(principal=None)
            response = client.request(method, path, headers=HEADERS)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.headers['x-bri-auth-outcome'], 'account-ineligible')
            generic = client.request(method, path, headers={'Authorization': 'Bearer rejected'})
            self.assertEqual(generic.status_code, 401)
            self.assertNotIn('x-bri-auth-outcome', generic.headers)
        client, _, db = make_app(principal=PLATFORM, active_session=False)
        self.assertEqual(client.get(PATH, headers=HEADERS).headers['x-bri-auth-outcome'], 'session-inactive')
        with patch.object(db, 'record_boundary_denial', side_effect=DatabaseUnavailable('fixture diagnostic')):
            failure = client.get(PATH, headers=HEADERS)
        self.assertEqual(failure.status_code, 503)
        self.assertNotIn('x-bri-auth-outcome', failure.headers)
        self.assertNotIn('fixture diagnostic', failure.text)
