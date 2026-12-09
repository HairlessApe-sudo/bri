import unittest
from unittest.mock import patch
from uuid import uuid4

from test_remote_auth_api import make_app


class CustomerPreparationAPI(unittest.TestCase):
    def test_request_cannot_supply_actor_session_or_mfa(self):
        client, _, _ = make_app()
        path = '/v1/platform/customers/tenant-example/initial-administrators'
        target = lambda name: {'provider_user_id': str(uuid4()), 'mailbox': f'{name}@example.invalid'}
        payload = {'first': target('one'), 'second': target('two')}
        with patch.dict('os.environ', {'BRI_CUSTOMER_ADMIN_DATABASE_URL': 'not-a-live-dsn'}), \
             patch('bri.api.customer_administration.psycopg.connect') as connect:
            h = {'Authorization': 'Bearer valid-supabase-token'}
            for key, value in [('totp_authenticated_at', 123), ('session_id', str(uuid4())), ('actor', str(uuid4()))]:
                self.assertEqual(client.post(path, headers=h, json={**payload,key:value}).status_code,422)
            # The normal verifier fixture has no provider-verified recent TOTP timestamp.
            self.assertEqual(client.post(path, headers=h, json=payload).status_code,403)
            self.assertEqual(client.post(path, json=payload).status_code,401)
            connect.assert_not_called()
