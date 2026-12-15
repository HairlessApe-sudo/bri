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
        self.assertEqual(admin.invite(account, account.email), uid)
        self.assertEqual(requests[-2][3], {'redirect_to': 'https://bri.brstudios.nl/auth/account-setup'})
        self.assertEqual(requests[-1][2], {'app_metadata': {FLAG: True}})
        wrong = ProviderAdmin('https://p.supabase.co', 'k', 'https://x', httpx.MockTransport(
            lambda r: httpx.Response(200, json={'id': str(uuid4()), 'email': 'other@example.invalid'})))
        with self.assertRaises(ProviderRefused):
            wrong.create_with_password(account, 'Generated-Pass-123')
        refused = ProviderAdmin('https://p.supabase.co', 'k', 'https://x', httpx.MockTransport(lambda r: httpx.Response(422, json={})))
        with self.assertRaises(ProviderRefused):
            refused.invite(account, account.email)


if __name__ == '__main__':
    unittest.main()
