"""Release 2: provisioning payloads, generated passwords and the provider admin client (no network)."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from pydantic import ValidationError

from bri.api.customer_onboarding import (
    FLAG, AdministratorProvisioning, OnboardingUnavailable, ProviderAdmin, ProviderRefused, provider_admin,
    strong_enough, temporary_password)

ADMIN = {'email': 'ada@example.invalid', 'first_name': 'Ada', 'last_name': 'Admin', 'method': 'temporary_password'}


class Provisioning(unittest.TestCase):
    def test_payload(self):
        AdministratorProvisioning.model_validate({'administrators': [ADMIN, {**ADMIN, 'email': 'bob@example.invalid'}]})
        for bad in ([ADMIN, {**ADMIN, 'email': 'ADA@example.invalid'}], [{**ADMIN, 'method': 'magic'}],
                    [{**ADMIN, 'first_name': 'A‮B'}], [{**ADMIN, 'provider_user_id': str(uuid4())}], [ADMIN] * 21, []):
            with self.subTest(bad=str(bad)[:60]), self.assertRaises(ValidationError):
                AdministratorProvisioning.model_validate({'administrators': bad})

    def test_generated_passwords(self):
        seen = {temporary_password() for _ in range(200)}
        self.assertEqual(len(seen), 200)
        for value in seen:
            self.assertEqual(len(value), 20)
            self.assertTrue(strong_enough(value))
        self.assertFalse(strong_enough('alllowercase123'))
        self.assertFalse(strong_enough('Short1a'))

    def test_disabled_without_flags_or_key(self):
        with patch.dict(os.environ, {'BRI_CUSTOMER_ONBOARDING': 'qualified'}, clear=False):
            os.environ.pop('BRI_SUPABASE_ADMIN_KEY', None)
            with self.assertRaises(OnboardingUnavailable):
                provider_admin('https://bwqdyibvuecgthtatrtv.supabase.co')

    def test_provider_client_sends_flag_and_checks_account(self):
        uid, requests = uuid4(), []

        def handler(request):
            requests.append((request.method, request.url.path, json.loads(request.content or b'{}'), dict(request.url.params)))
            return httpx.Response(200, json={'id': str(uid), 'email': 'ada@example.invalid'})
        admin = ProviderAdmin('https://p.supabase.co', 'k', 'https://bri.brstudios.nl', httpx.MockTransport(handler))
        from bri.api.customer_onboarding import AdministratorAccount
        account = AdministratorAccount.model_validate(ADMIN)
        self.assertEqual(admin.create_with_password(account, 'Generated-Pass-123'), uid)
        method, path, body, _ = requests[-1]
        self.assertEqual((method, path), ('POST', '/auth/v1/admin/users'))
        self.assertEqual(body['app_metadata'], {FLAG: True})
        self.assertTrue(body['email_confirm'])
        wrong = ProviderAdmin('https://p.supabase.co', 'k', 'https://x', httpx.MockTransport(
            lambda r: httpx.Response(200, json={'id': str(uuid4()), 'email': 'other@example.invalid'})))
        with self.assertRaises(ProviderRefused):
            wrong.create_with_password(account, 'Generated-Pass-123')
        refused = ProviderAdmin('https://p.supabase.co', 'k', 'https://x', httpx.MockTransport(lambda r: httpx.Response(422, json={})))
        with self.assertRaises(ProviderRefused):
            refused.setup_link(uid, account.email)

    def test_setup_link_keeps_only_the_hashed_token(self):
        uid, requests = uuid4(), []
        token = 'a3f1' * 14

        def handler(request):
            requests.append((request.method, request.url.path, json.loads(request.content)))
            return httpx.Response(200, json={'id': str(uid), 'email': 'ada@example.invalid', 'email_otp': '123456',
                                             'action_link': 'https://p.supabase.co/auth/v1/verify?token=x',
                                             'hashed_token': token, 'verification_type': 'recovery'})
        admin = ProviderAdmin('https://p.supabase.co', 'k', 'https://bri.brstudios.nl', httpx.MockTransport(handler))
        self.assertEqual(admin.setup_link(uid, 'ada@example.invalid'), token)
        self.assertEqual(requests, [('POST', '/auth/v1/admin/generate_link', {'type': 'recovery', 'email': 'ada@example.invalid'})])
        nested = ProviderAdmin('https://p.supabase.co', 'k', 'https://x', httpx.MockTransport(lambda r: httpx.Response(200, json={
            'user': {'id': str(uid), 'email': 'ada@example.invalid'}, 'properties': {'hashed_token': token}})))
        self.assertEqual(nested.setup_link(uid, 'ada@example.invalid'), token)
        for bad in ({'id': str(uuid4()), 'email': 'ada@example.invalid', 'hashed_token': token},  # another account
                    {'id': str(uid), 'email': 'ada@example.invalid'},                             # no token
                    {'id': str(uid), 'email': 'ada@example.invalid', 'hashed_token': 'x"><script>'}):
            with self.subTest(bad=bad), self.assertRaises(ProviderRefused):
                ProviderAdmin('https://p.supabase.co', 'k', 'https://x', httpx.MockTransport(
                    lambda r, b=bad: httpx.Response(200, json=b))).setup_link(uid, 'ada@example.invalid')

    def test_communication_status_never_claims_delivery(self):
        from datetime import datetime, timedelta, timezone
        from bri.api.customer_onboarding import _communication
        iso = lambda v: v.isoformat() if v else None
        t = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
        self.assertEqual(_communication(None, iso)['status'], 'none')
        self.assertEqual(_communication((t, t + timedelta(seconds=3), 'success', 1), iso)['status'], 'submitted')
        self.assertEqual(_communication((t, t + timedelta(seconds=3), 'failure', 0), iso)['status'], 'failed')
        self.assertEqual(_communication((t, None, None, 0), iso)['status'], 'issued')
        # a newer link without an outcome yet: the older success is not reported as current
        self.assertEqual(_communication((t + timedelta(minutes=5), t + timedelta(seconds=3), 'success', 1), iso)['status'], 'issued')
        self.assertNotIn('delivered', json.dumps(_communication((t, t, 'success', 1), iso)))

    def test_outcome_payload(self):
        from bri.api.customer_onboarding import OnboardingOutcome
        OnboardingOutcome.model_validate({'reference': str(uuid4()), 'outcome': 'submitted'})
        for bad in ({'reference': str(uuid4()), 'outcome': 'delivered'}, {'reference': 'x', 'outcome': 'failed'},
                    {'reference': str(uuid4()), 'outcome': 'failed', 'link': 'https://x'}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                OnboardingOutcome.model_validate(bad)


if __name__ == '__main__':
    unittest.main()
