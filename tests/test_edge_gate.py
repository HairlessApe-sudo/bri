"""Hosted API answers only the BRI web server (shared edge token), except /live and /ready."""
import os
import unittest
from unittest.mock import patch

from test_remote_auth_api import make_app

TOKEN = 'e' * 48


class EdgeGate(unittest.TestCase):
    def test_hosted_environment_requires_a_token_at_startup(self):
        for value in ('', 'short'):
            with self.subTest(value=value), patch.dict(os.environ, {'BRI_ENVIRONMENT': 'hosted-development', 'BRI_API_EDGE_TOKEN': value}):
                with self.assertRaises(RuntimeError):
                    make_app()

    def test_requests_without_the_token_are_not_found(self):
        with patch.dict(os.environ, {'BRI_ENVIRONMENT': 'hosted-development', 'BRI_API_EDGE_TOKEN': TOKEN}):
            client, _, _ = make_app()
        self.assertEqual(client.get('/live').status_code, 200)
        self.assertEqual(client.get('/ready').status_code, 200)
        for path in ('/v1/me/tenants', '/docs', '/openapi.json', '/v1/platform/customers'):
            with self.subTest(path=path):
                for headers in ({}, {'x-bri-edge-token': 'e' * 47 + 'f'}, {'Authorization': 'Bearer x'}):
                    self.assertEqual(client.get(path, headers=headers).status_code, 404)
        reached = client.get('/v1/me/tenants', headers={'x-bri-edge-token': TOKEN})
        self.assertNotEqual(reached.status_code, 404)  # proceeds to normal authentication (401 without a bearer)
        self.assertEqual(reached.status_code, 401)

    def test_local_development_without_token_is_unchanged(self):
        with patch.dict(os.environ, {'BRI_ENVIRONMENT': '', 'BRI_API_EDGE_TOKEN': ''}):
            client, _, _ = make_app()
        self.assertEqual(client.get('/v1/me/tenants').status_code, 401)


if __name__ == '__main__':
    unittest.main()
