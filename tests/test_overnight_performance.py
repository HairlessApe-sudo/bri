import asyncio
import json
import logging
import unittest

from bri.api.authentication import SupabaseTokenVerifier, EXPECTED_PROJECT_REF
from test_remote_auth_api import make_app


class SharedAuthClientTests(unittest.TestCase):
    def test_one_keepalive_client_per_event_loop_and_injected_client_wins(self):
        verifier = SupabaseTokenVerifier(f"https://{EXPECTED_PROJECT_REF}.supabase.co", "sb_publishable_x")

        async def pair():
            return verifier._shared_client(), verifier._shared_client()

        first, second = asyncio.run(pair())
        self.assertIs(first, second)
        third, _ = asyncio.run(pair())
        self.assertIsNot(first, third, "a client is never reused across event loops")
        self.assertFalse(third.follow_redirects)


class WorkspaceTimingTests(unittest.TestCase):
    def test_workspace_timing_log_has_durations_only(self):
        # Operator CLIs exercised in-process call logging.disable(sys.maxsize);
        # lift it for this test only so the assertion is order-independent.
        previous = logging.root.manager.disable
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, previous)
        logging.getLogger("bri.api.timing").disabled = False
        client, _, _ = make_app()
        token = "valid-supabase-token"
        with self.assertLogs("bri.api.timing", level="INFO") as captured:
            client.get("/v1/me/workspaces", headers={"Authorization": f"Bearer {token}"})
        line = "\n".join(captured.output)
        self.assertIn("[BRI_API_TIMING]", line)
        payload = json.loads(line.split("[BRI_API_TIMING] ", 1)[1])
        self.assertEqual(payload["route"], "workspaces")
        for key, value in payload.items():
            if key != "route":
                self.assertTrue(key.endswith("_ms"), key)
                self.assertIsInstance(value, int)
        self.assertNotIn(token, line)


if __name__ == "__main__":
    unittest.main()
