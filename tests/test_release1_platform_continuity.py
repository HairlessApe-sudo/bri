"""Release 1: a platform administrator who created a customer keeps the platform workspace."""
import os
import unittest
from unittest.mock import patch

from bri.access.policy import Principal
from bri.api.customer_administration import CustomerPreparationDenied
from test_remote_auth_api import AUTH_USER_ID, make_app

PATH = '/v1/me/workspace'
HEADERS = {'Authorization': 'Bearer valid-supabase-token'}
ENV = {'BRI_CUSTOMER_DIRECTORY': 'qualified',
       'BRI_CUSTOMER_ADMIN_DATABASE_URL': 'postgresql://bri_customer_admin_api.x@h:5432/postgres?sslmode=verify-full'}
ROW = {'tenant_id': 'tenant-synth-noordlicht', 'display_name': 'Noordlicht', 'activated': False,
       'eligible_administrators': 0, 'required_administrators': 2}


def principal(*bindings, platform=True):
    return Principal(AUTH_USER_ID, frozenset(t for t, _ in bindings), (), role_bindings=tuple(bindings),
                     platform_superadmin=platform)


CREATOR = principal(('tenant-brs', 'platform_superadmin'))


class PlatformContinuity(unittest.TestCase):
    def call(self, who, rows=None, env=ENV, side_effect=None):
        client, _, db = make_app(principal=who)
        with patch.dict(os.environ, env, clear=False), \
             patch.object(db, 'read_noordlicht_status', create=True, return_value=None), \
             patch('bri.api.customer_directory.read_platform_customers',
                   return_value=rows if rows is not None else [ROW], side_effect=side_effect) as read:
            return client.get(PATH, headers=HEADERS), read

    def test_creator_keeps_platform_workspace_confirmed_by_directory(self):
        response, read = self.call(CREATOR)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'workspace': 'platform',
                         'noordlicht': {'activation': 'not-activated', 'eligibility': 'below-floor'}})
        self.assertEqual(read.call_args.args[3], 'tenant-synth-noordlicht')
        done = dict(ROW, activated=True, eligible_administrators=2)
        self.assertEqual(self.call(CREATOR, rows=[done])[0].json()['noordlicht'],
                         {'activation': 'activated', 'eligibility': 'meets-floor'})

    def test_refusals_are_kept(self):
        cases = {
            'database denies (session, identity, issuer, pending credential)': dict(side_effect=CustomerPreparationDenied()),
            'ordinary customer membership': dict(who=principal(('tenant-brs', 'platform_superadmin'), ('tenant-x', 'admin'))),
            'no membership at all (AM7 reader alone decides)': dict(who=principal()),
            'directory disabled': dict(env={'BRI_CUSTOMER_DIRECTORY': 'held'}),
        }
        for label, case in cases.items():
            with self.subTest(label):
                who = case.pop('who', CREATOR)
                env = case.pop('env', ENV)
                with patch.dict(os.environ, {}, clear=False):
                    os.environ.pop('BRI_CUSTOMER_DIRECTORY', None)
                    response, _ = self.call(who, env=env, **case)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json()['detail'], 'Platform access could not be confirmed')


if __name__ == '__main__':
    unittest.main()
