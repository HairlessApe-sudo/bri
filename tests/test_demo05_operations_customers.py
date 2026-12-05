import time
import unittest
import httpx

class CustomerProof(unittest.IsolatedAsyncioTestCase):
    async def test_exact_email_native_live_binding_not_claim_or_platform(self):
        from scripts.demo05.operations.customers import customer_proof, EMAILS
        import test_authentication as auth
        token = auth.make_token(sub=auth.USER_ID)
        def provider(req):
            response = auth.auth_server_response(req, user_id=auth.USER_ID)
            if req.url.path.endswith('/user'):
                value = response.json()
                value.update(email=EMAILS[0],email_confirmed_at='2026-01-01T00:00:00Z')
                return httpx.Response(200,json=value)
            return response
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            proof = await customer_proof(token, auth.PUBLISHABLE_KEY, EMAILS[0], client=client)
            self.assertEqual(proof['user'],auth.USER_ID)
            with self.assertRaises(ValueError):
                await customer_proof(token,auth.PUBLISHABLE_KEY,EMAILS[1],client=client)

class CustomerPacket(unittest.TestCase):
    def test_explicit_native_admin_activation_packet_cannot_accept_platform_customer(self):
        from scripts.demo05.operations.customers import make_request, packet
        from scripts.demo04.owner_appointment import ISSUER, USER
        from scripts.demo05.operations.rollout import digest
        now = int(time.time())
        def proof(user):
            return dict(issuer=ISSUER,user=user,session='a82f2916-26f1-42c5-a430-78ee5aac4e49',password=now,totp=now,expires=now+300,token_sha256='c'*64)
        values = [proof(USER),proof('11111111-1111-4111-8111-111111111111'),proof('22222222-2222-4222-8222-222222222222')]
        req = make_request(values,'org','owner', 'a'*64)
        files = packet(req,'approve Noordlicht native onboarding '+digest(req))
        self.assertIn('bri_am7_noordlicht_executor',files['execute.sql'])
        self.assertIn('governance_eligible',files['reconcile.sql'])
        self.assertIn('NOLOGIN',files['reconcile.sql'])
        with self.assertRaises(ValueError):
            packet(req,'approve')
        with self.assertRaises(ValueError):
            make_request([values[0],values[0],values[2]],'org','owner','a'*64)
