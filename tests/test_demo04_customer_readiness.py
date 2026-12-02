import importlib.util
from pathlib import Path
import unittest
import os
from unittest import mock

PATH = Path(__file__).resolve().parents[1] / 'scripts/demo04/customer_readiness.py'

class CustomerReadinessTests(unittest.TestCase):
    def test_missing_roster_factor_field_is_unknown_not_zero(self):
        spec = importlib.util.spec_from_file_location('customer_readiness', PATH)
        assert spec is not None and spec.loader is not None
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        self.assertTrue(hasattr(m, 'roster_totp_count'), 'missing-factor observations are not represented separately')
        self.assertIsNone(m.roster_totp_count({'id': 'fixture'}))
        self.assertEqual(m.roster_totp_count({'factors': []}), 0)
        self.assertEqual(m.roster_totp_count({'factors': [{'factor_type': 'totp', 'status': 'verified'}]}), 1)

    def test_key_logging_is_rejected_before_credentials_or_tls_context(self):
        spec = importlib.util.spec_from_file_location('customer_readiness', PATH)
        assert spec is not None and spec.loader is not None
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        with mock.patch.dict(os.environ, {'SSLKEYLOGFILE': '/not-opened'}), \
             mock.patch.object(m.Path, 'read_text', side_effect=AssertionError('credential file was read')), \
             mock.patch.object(m.ssl, 'create_default_context', side_effect=AssertionError('TLS context was created')), \
             mock.patch('sys.argv', ['customer_readiness.py', '--project', m.PROJECT]):
            with self.assertRaisesRegex(ValueError, 'key logging'):
                m.main()

    def test_exhausts_pages_even_when_targets_found(self):
        self.assertTrue(PATH.exists(), 'customer readiness implementation missing')
        spec = importlib.util.spec_from_file_location('customer_readiness', PATH)
        assert spec is not None and spec.loader is not None
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        calls = []
        def fetch(page):
            calls.append(page)
            return {'users': [{'id': str(page), 'email': 'blackravenstudios@outlook.com' if page == 1 else 'other@example.invalid'}]} if page < 3 else {'users': []}
        users, pages = m.exhaust_roster(fetch)
        self.assertEqual(calls, [1, 2, 3])
        self.assertEqual(len(users), 2)
        self.assertEqual(pages, 3)

    def test_repeated_page_cannot_be_reported_as_exhausted(self):
        spec = importlib.util.spec_from_file_location('customer_readiness', PATH)
        assert spec is not None and spec.loader is not None
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        with self.assertRaises(ValueError):
            m.exhaust_roster(lambda page: {'users': [{'id': 'same'}]})

    def test_malformed_provider_payload_fails_closed(self):
        spec = importlib.util.spec_from_file_location('customer_readiness', PATH)
        assert spec is not None and spec.loader is not None
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        with self.assertRaises(ValueError):
            m.exhaust_roster(lambda page: {'error': 'synthetic'})

if __name__ == '__main__': unittest.main()
