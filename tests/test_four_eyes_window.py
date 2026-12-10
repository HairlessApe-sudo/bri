"""Owner decision 2026-12-10: four-eyes step-up freshness is four hours, end to end."""
import time
import unittest
from unittest.mock import MagicMock
from uuid import uuid4

from bri.access.approvals import ApprovalContext
from bri.api.authentication import FOUR_EYES_MFA_SECONDS, AuthenticatedIdentity


def identity(age_seconds: float) -> AuthenticatedIdentity:
    ident = AuthenticatedIdentity(str(uuid4()), str(uuid4()), 'https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1', 'aal2', ('password', 'totp'))
    object.__setattr__(ident, 'totp_authenticated_at', int(time.time() - age_seconds))
    return ident


class FourEyesWindow(unittest.TestCase):
    def test_bind_accepts_thirty_minutes_and_refuses_beyond_four_hours(self):
        db = MagicMock()
        ApprovalContext('tenant-abc', identity(30 * 60), uuid4()).bind(db)
        self.assertTrue(db.execute.called)
        with self.assertRaises(PermissionError):
            ApprovalContext('tenant-abc', identity(FOUR_EYES_MFA_SECONDS + 60), uuid4()).bind(MagicMock())


if __name__ == '__main__':
    unittest.main()
