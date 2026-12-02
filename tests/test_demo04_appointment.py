"""Fictional provider responses only; never credentials or hosted writes."""
import importlib.util
from pathlib import Path
import unittest
import httpx

ROOT = Path(__file__).resolve().parents[1]

class OwnerLookupTest(unittest.TestCase):
    def test_exact_provider_owner_not_database_secret(self):
        path = ROOT / 'scripts/demo04/owner_appointment.py'
        self.assertTrue(path.is_file(), 'Executable Owner procedure is missing')
        spec = importlib.util.spec_from_file_location('owner_appointment', path)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        routes = []
        def provider(req):
            routes.append(req.url.path)
            if req.url.path == '/v1/profile':
                return httpx.Response(200, json={'gotrue_id': 'fictional-owner'})
            if req.url.path == '/v1/projects/' + mod.PROJECT:
                return httpx.Response(200, json={'ref': mod.PROJECT, 'organization_slug': 'fictional-org'})
            return httpx.Response(200, json=[{'user_id': 'fictional-owner', 'role_name': 'Owner'}])
        with httpx.Client(transport=httpx.MockTransport(provider)) as client:
            self.assertEqual(mod.management_owner(client, 'fictional-org', 'fictional-owner'), 'fictional-owner')
        self.assertEqual(routes, ['/v1/profile', '/v1/projects/' + mod.PROJECT, '/v1/organizations/fictional-org/members'])

class NativeBindingTest(unittest.IsolatedAsyncioTestCase):
    async def test_native_signed_current_token_and_fresh_password_totp(self):
        from scripts.demo04 import owner_appointment as mod
        import test_authentication as auth
        token = auth.make_token(sub=mod.USER)
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: auth.auth_server_response(req, user_id=mod.USER))) as client:
            self.assertTrue(hasattr(mod, 'native_proof'), 'Native verifier integration is missing')
            proof = await mod.native_proof(token, auth.PUBLISHABLE_KEY, client=client)
        self.assertEqual(proof['user'], mod.USER)
        self.assertEqual(proof['session'], auth.SESSION_ID)
        self.assertEqual(proof['issuer'], mod.ISSUER)
        self.assertNotIn(token, repr(proof))

class PacketTest(unittest.TestCase):
    def test_scoped_packet_binds_exact_consent_and_contains_no_token(self):
        from scripts.demo04 import owner_appointment as mod
        import time
        self.assertTrue(hasattr(mod, 'make_request'), 'One-time packet generation missing')
        now = int(time.time())
        proof = {'issuer': mod.ISSUER, 'user': mod.USER, 'session': 'a82f2916-26f1-42c5-a430-78ee5aac4e49',
                 'password': now, 'totp': now, 'expires': now + 300, 'token_sha256': 'c'*64}
        request = mod.make_request(proof, 'fictional-org', 'fictional-owner')
        files = mod.packet(request, 'approve first platform appointment ' + mod.digest(request))
        self.assertEqual(set(files), {'request.json','owner-permit.sql','execute.sql','reconcile.sql','cancel.sql'})
        self.assertIn('bri.am7_execute', files['execute.sql'])
        self.assertIn('owner', files['request.json'])
        self.assertIn('bri.am7_permit', files['owner-permit.sql'])
        self.assertIn('NOLOGIN', files['reconcile.sql'])
        with self.assertRaises(mod.Denied):
            mod.packet(request, 'approve')

class CommandTest(unittest.TestCase):
    def test_key_logging_rejected_before_hidden_prompt_or_native_verification(self):
        from scripts.demo04 import owner_appointment as mod
        from unittest.mock import patch
        with patch.dict(mod.os.environ, {'SSLKEYLOGFILE': '/not-opened'}), \
             patch.object(mod.getpass, 'getpass', side_effect=AssertionError('secret prompt reached')), \
             patch.object(mod, 'native_proof', side_effect=AssertionError('native request reached')):
            with self.assertRaisesRegex(mod.Denied, 'key logging'):
                mod.main(['prepare', '--organization', 'fictional-org', '--owner', 'fictional-owner', '--out', '/not-created'])

    def test_help_runs_without_credentials_and_private_output_is_exclusive(self):
        from scripts.demo04 import owner_appointment as mod
        import subprocess, sys, tempfile
        self.assertTrue(hasattr(mod, 'write_packet'), 'Private executable CLI output is missing')
        result = subprocess.run([sys.executable, '-B', str(ROOT/'scripts/demo04/owner_appointment.py'), '--help'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn('prepare', result.stdout)
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)/'private'
            mod.write_packet(out, {'request.json': 'fictional'})
            self.assertEqual(out.stat().st_mode & 0o777, 0o700)
            self.assertEqual((out/'request.json').stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                mod.write_packet(out, {'request.json': 'changed'})

    def test_prepare_cli_runs_manual_ceremony_with_fictional_prompts_only(self):
        from scripts.demo04 import owner_appointment as mod
        import asyncio, io, tempfile
        from unittest.mock import patch
        from contextlib import redirect_stdout
        import test_authentication as auth
        token = auth.make_token(sub=mod.USER)
        real_native = mod.native_proof
        async def signed_fixture(token, key):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: auth.auth_server_response(req,user_id=mod.USER))) as client:
                return await real_native(token,key,client=client)
        def human(prompt):
            if prompt.startswith('Type exactly'): return 'Dashboard Owner observed now'
            return prompt.removeprefix('Owner: type exactly ').removesuffix('\n> ')
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)/'private'
            stream = io.StringIO()
            with patch.object(mod.sys.stdin,'isatty',return_value=True), patch.object(mod.sys.stderr,'isatty',return_value=True), \
                 patch.object(mod.getpass,'getpass',side_effect=[auth.PUBLISHABLE_KEY,token,'']), \
                 patch('builtins.input',side_effect=human), patch.object(mod,'native_proof',signed_fixture), redirect_stdout(stream):
                self.assertEqual(mod.main(['prepare','--organization','fictional-org','--owner','fictional-owner','--out',str(out)]),0)
            self.assertEqual(len(list(out.iterdir())),5)
            self.assertNotIn(token,stream.getvalue())
            self.assertNotIn(token,''.join(p.read_text() for p in out.iterdir()))
            self.assertIn('manual:',(out/'request.json').read_text())

class NegativeTest(unittest.IsolatedAsyncioTestCase):
    async def test_fresh_mfa_does_not_refresh_old_password_or_change_designation(self):
        from scripts.demo04 import owner_appointment as mod
        import test_authentication as auth
        import time
        from bri.api.authentication import AuthenticationRejected
        stale = int(time.time()) - 901
        values = [
            auth.make_token(sub=mod.USER, amr=[{'method':'password','timestamp':stale},{'method':'totp','timestamp':int(time.time())}]),
            auth.make_token(sub=auth.USER_ID),
            auth.make_token(sub=mod.USER, aal='aal1'),
        ]
        for token in values:
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: auth.auth_server_response(req, user_id=mod.USER))) as client:
                with self.assertRaises((mod.Denied, AuthenticationRejected)):
                    await mod.native_proof(token, auth.PUBLISHABLE_KEY, client=client)

    async def test_current_owner_downgrade_and_namespace_mismatch_deny(self):
        from scripts.demo04 import owner_appointment as mod
        for members in [[{'user_id':'other-namespace','role_name':'Owner'}],
                        [{'user_id':'fictional-owner','role_name':'Administrator'}],
                        [{'user_id':'fictional-owner','role_name':'Owner'}]*2]:
            def provider(req):
                if req.url.path == '/v1/profile': return httpx.Response(200,json={'gotrue_id':'fictional-owner'})
                if req.url.path.startswith('/v1/projects/'): return httpx.Response(200,json={'ref':mod.PROJECT,'organization_slug':'fictional-org'})
                return httpx.Response(200,json=members)
            with httpx.Client(transport=httpx.MockTransport(provider)) as client:
                with self.assertRaises(mod.Denied):
                    mod.management_owner(client,'fictional-org','fictional-owner')

if __name__ == '__main__':
    unittest.main()
