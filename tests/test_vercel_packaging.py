"""Offline deployment packaging checks; never load local secrets or call providers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class VercelPackagingTests(unittest.TestCase):
    def run_entrypoint(self, settings, code="import api.index"):
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        env.update(settings)
        return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                              text=True, capture_output=True, timeout=30)

    def test_entrypoint_defaults_closed_and_reuses_accepted_app(self):
        result = self.run_entrypoint({}, """
from api.index import app
from bri.api.main import app as accepted
import asyncio
import httpx
assert app is accepted
assert app.state.settings.environment == 'hosted-development'
assert app.state.settings.auth_mode == 'disabled'
assert not app.state.settings.dev_auth_enabled
assert not app.state.catalog.principals
async def smoke():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.get('/live')).status_code == 200
        assert (await client.get('/v1/organizations/structure')).status_code == 503
asyncio.run(smoke())
""")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_entrypoint_rejects_synthetic_and_non_hosted_environment(self):
        for settings in ({"BRI_ENVIRONMENT": "development"},
                         {"BRI_AUTH_MODE": "synthetic", "BRI_DEV_AUTH_ENABLED": "true"},
                         {"BRI_DEV_AUTH_ENABLED": "true"},
                         {"BRI_ENVIRONMENT": "production"}):
            with self.subTest(settings=settings):
                result = self.run_entrypoint(settings)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Vercel entrypoint", result.stderr)

    def test_frontend_only_option_has_no_backend_or_binding(self):
        config = json.loads((ROOT / "vercel.frontend-only.json").read_text())
        self.assertEqual(set(config["services"]), {"frontend"})
        self.assertNotIn("bindings", config["services"]["frontend"])
        self.assertEqual(config["rewrites"], [{"source": "/(.*)", "destination": {"service": "frontend"}}])

    def test_services_are_explicit_and_backend_is_not_public(self):
        config = json.loads((ROOT / "vercel.json").read_text())
        self.assertNotIn("experimentalServices", config)
        self.assertEqual(set(config["services"]), {"frontend", "backend"})
        frontend, backend = config["services"]["frontend"], config["services"]["backend"]
        self.assertEqual(frontend["root"], "web")
        self.assertEqual(frontend["framework"], "nextjs")
        self.assertEqual(backend["root"], ".")
        self.assertEqual(backend["entrypoint"], "api/index.py")
        self.assertEqual(backend["framework"], "fastapi")
        self.assertEqual(config["rewrites"], [{"source": "/(.*)", "destination": {"service": "frontend"}}])
        self.assertEqual(frontend["bindings"], [{"type": "service", "service": "backend", "format": "url", "env": "BRI_VERCEL_BACKEND_URL"}])
        self.assertNotIn("env", config)


if __name__ == "__main__":
    unittest.main()
