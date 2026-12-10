"""Hosted readiness diagnostics: stage + category, never credentials."""
import logging
import os
import unittest
from unittest.mock import patch

import psycopg

from bri.api import db_diagnostics
from bri.api.database import Database, DatabaseUnavailable

SUPABASE = 'https://bwqdyibvuecgthtatrtv.supabase.co'
PASSWORD = 'S3cr%2Fet%40pw'
GOOD = f'postgresql://bri_app.bwqdyibvuecgthtatrtv:{PASSWORD}@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=verify-full'


class Shape(unittest.TestCase):
    def test_structure_without_secrets(self):
        self.assertEqual(db_diagnostics.target_shape(GOOD), 'ok')
        self.assertEqual(db_diagnostics.target_shape(''), 'missing')
        self.assertEqual(db_diagnostics.target_shape(GOOD.replace(':5432', ':6543')), 'deviates:port')
        self.assertEqual(db_diagnostics.target_shape(GOOD.replace('bri_app.', 'postgres.')), 'deviates:username')
        self.assertEqual(db_diagnostics.target_shape(GOOD + '&pgbouncer=true'), 'deviates:query')
        self.assertEqual(db_diagnostics.target_shape(' ' + GOOD), 'deviates:surrounding_whitespace')
        self.assertEqual(db_diagnostics.target_shape(GOOD.replace(':' + PASSWORD, '')), 'deviates:password_absent')

    def test_root_certificate_is_pinned(self):
        from pathlib import Path
        cert = Path(__file__).resolve().parents[1] / 'deploy/supabase-root-2021.crt'
        with patch.dict(os.environ, {'PGSSLROOTCERT': str(cert)}):
            self.assertEqual(db_diagnostics.root_certificate_state(), 'pinned_supabase_root_2021')
        with patch.dict(os.environ, {'PGSSLROOTCERT': '/nonexistent/root.crt'}):
            self.assertEqual(db_diagnostics.root_certificate_state(), 'unreadable:FileNotFoundError')
        with patch.dict(os.environ, {'PGSSLROOTCERT': ''}):
            self.assertEqual(db_diagnostics.root_certificate_state(), 'unset')


class Categories(unittest.TestCase):
    def test_libpq_messages_map_to_categories(self):
        cases = {
            'connection failed: connection to server at "1.2.3.4", port 5432 failed: SSL error: certificate verify failed': 'tls_certificate_verification',
            'connection failed: root certificate file "/app/x.crt" does not exist': 'tls_root_certificate_missing',
            'connection failed: connection to server at "1.2.3.4", port 5432 failed: FATAL:  password authentication failed for user "bri_app"': 'password_authentication_failed',
            'connection failed: FATAL:  Tenant or user not found': 'pooler_tenant_or_user_not_found',
            "failed to resolve host 'x': [Errno -2] Name or service not known": 'dns_resolution',
            'connection failed: timeout expired': 'timeout',
            'connection failed: server closed the connection unexpectedly': 'other',
        }
        for message, expected in cases.items():
            with self.subTest(expected=expected):
                self.assertEqual(db_diagnostics.categorise(psycopg.OperationalError(message))[0], expected)


class HealthcheckLogging(unittest.TestCase):
    def setUp(self):
        db_diagnostics._LAST.clear()

    def run_check(self, url, failure):
        database = Database(SUPABASE, url)
        with patch('bri.api.database.psycopg.connect', side_effect=failure), \
             self.assertLogs('bri.database.diagnostics', level=logging.WARNING) as logs, \
             self.assertRaises(DatabaseUnavailable):
            database.healthcheck()
        return '\n'.join(logs.output)

    def test_connect_failure_logs_stage_and_category_only(self):
        text = self.run_check(GOOD, psycopg.OperationalError(
            f'connection failed: FATAL:  password authentication failed for user "bri_app.bwqdyibvuecgthtatrtv" {GOOD}'))
        self.assertIn('stage=connect category=password_authentication_failed', text)
        for secret in (PASSWORD, 'S3cr', GOOD, 'aws-1-eu-west-1', 'bri_app.'):
            self.assertNotIn(secret, text)

    def test_rejected_target_logs_which_part_deviates(self):
        text = self.run_check(GOOD.replace(':5432', ':6543'), AssertionError('must not connect'))
        self.assertIn('stage=target category=not_approved:deviates:port', text)
        self.assertNotIn(PASSWORD, text)

    def test_rate_limited(self):
        self.run_check(GOOD, psycopg.OperationalError('timeout expired'))
        database = Database(SUPABASE, GOOD)
        with patch('bri.api.database.psycopg.connect', side_effect=psycopg.OperationalError('timeout expired')), \
             self.assertNoLogs('bri.database.diagnostics', level=logging.WARNING), self.assertRaises(DatabaseUnavailable):
            database.healthcheck()


if __name__ == '__main__':
    unittest.main()
