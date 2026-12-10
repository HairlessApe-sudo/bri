import asyncio
import unittest

import httpx

from bri.api.authentication import SupabaseTokenVerifier


class ProviderCookieIsolationTests(unittest.TestCase):
    def test_pooled_httpx_client_does_not_store_or_forward_provider_cookies(self):
        async def check():
            verifier = SupabaseTokenVerifier('https://bwqdyibvuecgthtatrtv.supabase.co', 'sb_publishable_test_only')
            async with verifier._shared_client() as client:
                url = verifier.supabase_url + '/auth/v1/user'
                first = client.build_request('GET', url)
                client.cookies.extract_cookies(httpx.Response(200, request=first, headers={
                    'Set-Cookie':'provider_session=synthetic; Path=/; Secure'}))
                self.assertIs(client, verifier._shared_client())
                self.assertNotIn('cookie', client.build_request('GET',url).headers)
                self.assertEqual(len(client.cookies),0)
        asyncio.run(check())
