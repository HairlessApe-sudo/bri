"""DEMO-11 platform customer insight API: gating, validation and fail-closed mapping (no database)."""
import datetime as dt
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import psycopg

from test_remote_auth_api import make_app
from bri.api import platform_insight
from bri.api.customer_administration import ROLE

ENV = {'BRI_PLATFORM_INSIGHT': 'qualified', 'BRI_CUSTOMER_ADMIN_DATABASE_URL': 'postgresql://x@db.invalid/postgres'}
AUTH = {'Authorization': 'Bearer valid-supabase-token'}
T0 = dt.datetime(2026, 12, 11, 10, 0, tzinfo=dt.timezone.utc)


def fake_connection(rows):
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.execute.side_effect = lambda sql, *a: MagicMock(fetchone=lambda: (ROLE, ROLE), fetchall=lambda: rows)
    return conn


class PlatformInsightAPI(unittest.TestCase):
    def test_gate_off_is_404_and_no_database_contact(self):
        client, _, _ = make_app()
        with patch('bri.api.platform_insight.psycopg.connect') as connect:
            for path in ('/v1/platform/customers/tenant-synth-a/structure', '/v1/platform/customers/tenant-synth-a/audit'):
                self.assertEqual(client.get(path, headers=AUTH).status_code, 404)
            connect.assert_not_called()

    def test_identifier_validation_auth_and_query_limits_before_database(self):
        client, _, _ = make_app()
        with patch.dict('os.environ', ENV), patch('bri.api.platform_insight.psycopg.connect') as connect:
            self.assertEqual(client.get('/v1/platform/customers/Tenant-Bad/structure', headers=AUTH).status_code, 404)
            self.assertEqual(client.get('/v1/platform/customers/tenant-synth-a/structure').status_code, 401)
            self.assertEqual(client.get('/v1/platform/customers/tenant-synth-a/audit?limit=0', headers=AUTH).status_code, 422)
            self.assertEqual(client.get('/v1/platform/customers/tenant-synth-a/audit?limit=101', headers=AUTH).status_code, 422)
            # A database target that is not the approved dedicated login is refused without contact.
            self.assertEqual(client.get('/v1/platform/customers/tenant-synth-a/structure', headers=AUTH).status_code, 503)
            connect.assert_not_called()

    def test_reader_requires_aal2_totp_and_the_dedicated_role(self):
        identity = MagicMock(assurance_level='aal1', assurance_methods=('password',))
        with self.assertRaises(platform_insight.CustomerPreparationDenied):
            platform_insight.read_structure('https://bwqdyibvuecgthtatrtv.supabase.co', ENV['BRI_CUSTOMER_ADMIN_DATABASE_URL'], identity, 'tenant-a')

    def _identity(self):
        return MagicMock(assurance_level='aal2', assurance_methods=('totp',), auth_user_id=str(uuid4()),
                         session_id=str(uuid4()), issuer='https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1')

    def _read(self, fn, rows, *args, **kw):
        with patch('bri.api.platform_insight.approved_customer_admin_target', return_value=True), \
             patch('bri.api.platform_insight.psycopg.connect', return_value=fake_connection(rows)):
            return fn('https://bwqdyibvuecgthtatrtv.supabase.co', 'dsn', self._identity(), *args, **kw)

    def test_audit_maps_known_events_paginates_and_fails_closed(self):
        e1, e2, e3 = uuid4(), uuid4(), uuid4()
        actor, subject = uuid4(), uuid4()
        rows = [(e1, T0, 'platform.client.activated', 'success', actor, None),
                (e2, T0 - dt.timedelta(minutes=5), 'tenant.client_admin.confirmed', 'success', subject, subject),
                (e3, T0 - dt.timedelta(minutes=9), 'platform.client_admin.prepared', 'success', actor, subject)]
        page = self._read(platform_insight.read_audit, rows, 'tenant-a', event_type=None, before=None, before_id=None, limit=2)
        self.assertEqual([e['label'] for e in page['events']], ['Customer activated', 'Administrator confirmed own access'])
        self.assertEqual(page['events'][1]['actor'], {'role': 'customer administrator', 'principal_id': str(subject)})
        self.assertEqual(page['next'], {'before': (T0 - dt.timedelta(minutes=5)).isoformat(), 'before_id': str(e2)})
        self.assertEqual(set(page['events'][0]), {'event_id', 'occurred_at', 'event_type', 'label', 'outcome', 'actor', 'subject_principal_id'})
        last = self._read(platform_insight.read_audit, rows[:1], 'tenant-a', event_type=None, before=None, before_id=None, limit=2)
        self.assertIsNone(last['next'])
        with self.assertRaises(platform_insight.DatabaseUnavailable):
            self._read(platform_insight.read_audit, [(e1, T0, 'auth.session.started', 'success', actor, None)],
                       'tenant-a', event_type=None, before=None, before_id=None, limit=5)

    def test_audit_rejects_unsupported_filters_and_cursors(self):
        bad = [dict(event_type='auth.session.started', before=None, before_id=None, limit=5),
               dict(event_type=None, before=T0.isoformat(), before_id=None, limit=5),
               dict(event_type=None, before='2026-12-11T10:00:00', before_id=str(uuid4()), limit=5),
               dict(event_type=None, before='yesterday', before_id=str(uuid4()), limit=5),
               dict(event_type=None, before=None, before_id=None, limit=500)]
        for options in bad:
            with self.assertRaises(platform_insight.InvalidInsightRequest, msg=options):
                self._read(platform_insight.read_audit, [], 'tenant-a', **options)

    def test_structure_and_profiles_shapes(self):
        nodes = [('root', 'root', 'Gemeente A', None, T0), ('d', 'department', 'Afdeling', 'root', T0)]
        result = self._read(platform_insight.read_structure, nodes, 'tenant-a')
        self.assertEqual(result['nodes'][1], {'node_id': 'd', 'node_type': 'department', 'display_name': 'Afdeling', 'parent_node_id': 'root', 'created_at': T0.isoformat()})
        self.assertFalse(result['truncated'])
        many = [(f'n{i}', 'team', 'T', 'root', T0) for i in range(501)]
        self.assertTrue(self._read(platform_insight.read_structure, many, 'tenant-a')['truncated'])
        profiles = self._read(platform_insight.read_profiles, [('tenant-a', 'municipality', T0, 2)], None)
        self.assertEqual(profiles, {'tenant-a': {'sector': 'municipality', 'created_at': T0.isoformat(), 'prepared_administrators': 2}})

    def test_database_errors_map_to_denied_or_unavailable(self):
        def failing(exc):
            conn = fake_connection([])
            calls = {'n': 0}
            def execute(sql, *a):
                calls['n'] += 1
                if calls['n'] < 3:
                    return MagicMock(fetchone=lambda: (ROLE, ROLE))
                raise exc
            conn.execute.side_effect = execute
            return conn
        for exc, expected in ((psycopg.errors.InsufficientPrivilege(), platform_insight.CustomerPreparationDenied),
                              (psycopg.OperationalError(), platform_insight.DatabaseUnavailable)):
            with patch('bri.api.platform_insight.approved_customer_admin_target', return_value=True), \
                 patch('bri.api.platform_insight.psycopg.connect', return_value=failing(exc)):
                with self.assertRaises(expected):
                    platform_insight.read_structure('u', 'dsn', self._identity(), 'tenant-a')


if __name__ == '__main__':
    unittest.main()
