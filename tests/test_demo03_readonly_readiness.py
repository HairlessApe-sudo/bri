"""Offline rejection tests for the explicit hosted read-only diagnostic."""
import unittest
from unittest.mock import patch
from scripts import demo03_readonly_readiness as readiness


class ReadOnlyTargetTests(unittest.TestCase):
    def reject(self, url, role='bri_app'):
        with patch.object(readiness.psycopg, 'connect') as connect:
            with self.assertRaises((AssertionError, ValueError)):
                readiness.connect({'DATABASE_URL': url}, 'DATABASE_URL', role)
            connect.assert_not_called()

    def test_other_project_rejected_before_connection(self):
        self.reject('postgresql://bri_app:fixture@db.aaaaaaaaaaaaaaaaaaaa.supabase.co:5432/postgres')

    def test_owner_credential_rejected_before_connection(self):
        self.reject('postgresql://postgres:fixture@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres')

    def test_lookalike_pooler_rejected_before_connection(self):
        self.reject('postgresql://bri_app.bwqdyibvuecgthtatrtv:fixture@aws-1-eu-west-1.pooler.supabase.com.evil.invalid:5432/postgres')

    def test_tls_disable_rejected_before_connection(self):
        self.reject('postgresql://bri_app:fixture@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=disable')

    def test_injected_options_rejected_before_connection(self):
        self.reject('postgresql://bri_app:fixture@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?options=anything')

    def test_verified_connection_is_explicitly_read_only(self):
        url = 'postgresql://bri_app:fixture@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres'
        with patch.object(readiness.psycopg, 'connect') as connect, patch.object(readiness.Path, 'is_file', return_value=True):
            readiness.connect({'DATABASE_URL': url}, 'DATABASE_URL', 'bri_app')
            args = connect.call_args.kwargs
            self.assertEqual(args['sslmode'], 'verify-full')
            self.assertEqual(args['options'], '-c default_transaction_read_only=on')
            self.assertEqual(args['sslrootcert'], str(readiness.CA))
            self.assertTrue(args['autocommit'])
