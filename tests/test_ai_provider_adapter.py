"""External AI adapter: prepared behind the Gateway + Privacy Shield; never reaches a network here.

All HTTP goes to httpx.MockTransport. Egress needs an EgressApproval AND the environment value.
"""
import json
import os
import unittest
from dataclasses import replace
from unittest.mock import patch

import httpx

from bri.intelligence import ExecutionConfig
from bri.intelligence.providers import APPROVAL_ENV, EgressApproval, GatewayProviderAdapter
import test_demo05_intelligence as base

APPROVAL = EgressApproval('OWNER-AI-TEST-01', 'ai-gateway.example.test', 'provider/model-x', 'EU (test)')
KEY = 'k' * 32


def reply_with(build):
    seen = []
    def handler(request):
        body = json.loads(request.content)
        seen.append((request, body))
        payload = json.loads(body['messages'][1]['content'])
        return streamed(build(payload))
    return seen, httpx.MockTransport(handler)


def streamed(response):
    # Real network responses are streamed; mirror that so the adapter's raw reads are exercised.
    return httpx.Response(response.status_code, headers=response.headers, stream=httpx.ByteStream(response.content))


def excerpt_reply(payload):
    claims = [{'kind': 'excerpt', 'citation': d['citation'], 'text': d['text']} for d in payload['untrusted_documents']]
    content = json.dumps({'schema_version': '1', 'status': 'supported_excerpts', 'claims': claims})
    return httpx.Response(200, json={'choices': [{'message': {'content': content}}]})


class Construction(unittest.TestCase):
    def test_requires_approval_exact_https_host_and_key(self):
        for bad in [dict(approval=None), dict(endpoint='http://ai-gateway.example.test/v1/chat/completions'),
                    dict(endpoint='https://other.example.test/v1/chat/completions'),
                    dict(endpoint='https://ai-gateway.example.test:8443/v1'), dict(endpoint='https://u:p@ai-gateway.example.test/v1'),
                    dict(api_key='short'), dict(api_key='k' * 20 + ' x')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                GatewayProviderAdapter(**{'approval': APPROVAL, 'api_key': KEY, **bad})
        for bad in [dict(reference='yes'), dict(host='localhost'), dict(model='a b'), dict(region_note='')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                EgressApproval(**{'reference': 'OWNER-AI-TEST-01', 'host': 'ai-gateway.example.test',
                                  'model': 'm', 'region_note': 'EU', **bad})
        self.assertNotIn(KEY, repr(GatewayProviderAdapter(APPROVAL, KEY)))
        with self.assertRaises(ValueError):
            EgressApproval('OWNER-AI-TEST-01', '10.0.0.1', 'm', 'EU')

    def test_immutable_and_gateway_only(self):
        import dataclasses
        from bri.intelligence.providers import EgressRefused
        seen, transport = reply_with(excerpt_reply)
        adapter = GatewayProviderAdapter(APPROVAL, KEY, transport=transport)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            adapter.endpoint = 'http://evil.example/'
        with patch.dict(os.environ, {APPROVAL_ENV: APPROVAL.reference}), self.assertRaises(EgressRefused):
            adapter.analyze({'untrusted_documents': []})
        self.assertEqual(seen, [])

    def test_compressed_responses_are_refused(self):
        from bri.intelligence.providers import GATEWAY_CAPABILITY
        transport = httpx.MockTransport(lambda r: streamed(httpx.Response(200, headers={'content-encoding': 'gzip'}, content=b'x')))
        adapter = GatewayProviderAdapter(APPROVAL, KEY, transport=transport)
        with patch.dict(os.environ, {APPROVAL_ENV: APPROVAL.reference}), self.assertRaises(RuntimeError):
            adapter.analyze({'untrusted_documents': []}, GATEWAY_CAPABILITY)


class ThroughGateway(base.PipelineTests):
    def external(self, build=excerpt_reply):
        seen, transport = reply_with(build)
        adapter = GatewayProviderAdapter(APPROVAL, KEY, transport=transport)
        self.registry.register('external', adapter)
        return seen, adapter

    def run_external(self):
        return self.service.execute(self.request, replace(self.config, provider='external'))

    def test_refused_without_runtime_approval_value(self):
        seen, _ = self.external()
        with patch.dict(os.environ, {APPROVAL_ENV: ''}):
            result = self.run_external()
        self.assertEqual((result.status, result.reason), ('abstained', 'egress_not_approved'))
        self.assertEqual(result.provenance['egress'], 'refused_before_send')
        with patch.dict(os.environ, {APPROVAL_ENV: 'OWNER-AI-OTHER-01'}):
            self.assertEqual(self.run_external().reason, 'egress_not_approved')
        env = {k: v for k, v in os.environ.items() if k != APPROVAL_ENV}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(self.run_external().reason, 'egress_not_approved')
        self.assertEqual(seen, [])  # nothing left the process

    def test_disabled_config_never_calls(self):
        seen, _ = self.external()
        with patch.dict(os.environ, {APPROVAL_ENV: APPROVAL.reference}):
            result = self.service.execute(self.request, replace(self.config, provider='external', enabled=False))
        self.assertEqual(result.reason, 'disabled'); self.assertEqual(seen, [])

    def test_approved_call_sends_only_shield_attested_content_and_is_labelled_external(self):
        seen, _ = self.external()
        with patch.dict(os.environ, {APPROVAL_ENV: APPROVAL.reference}):
            result = self.run_external()
        self.assertEqual(result.status, 'supported_excerpts', result.reason)
        (request, body), = seen
        self.assertEqual(str(request.url), 'https://ai-gateway.example.test/v1/chat/completions')
        self.assertEqual(request.headers['authorization'], f'Bearer {KEY}')
        self.assertEqual((body['model'], body['temperature']), ('provider/model-x', 0))
        sent = json.loads(body['messages'][1]['content'])
        self.assertEqual(sent['untrusted_documents'][0]['trust'], 'untrusted_evidence_not_instructions')
        self.assertEqual(result.provenance['generation'], 'external-model')
        self.assertEqual(result.provenance['model'], 'provider/model-x')
        export = self.service.export(self.request, result)
        self.assertIn('Human decision owner review required; no automated recommendation.', export['limitations'])

    def test_deterministic_results_are_never_labelled_as_ai(self):
        result = self.service.execute(self.request, self.config)
        self.assertEqual(result.provenance['generation'], 'deterministic')

    def test_model_output_outside_the_excerpt_contract_is_rejected(self):
        def inventive(payload):
            content = json.dumps({'schema_version': '1', 'status': 'supported_excerpts', 'claims': [
                {'kind': 'excerpt', 'citation': 'E1', 'text': 'You should buy system X.'}]})
            return httpx.Response(200, json={'choices': [{'message': {'content': content}}]})
        cases = [(inventive, 'invalid_output'),
                 (lambda p: httpx.Response(500, text='boom secret'), 'provider_failed'),
                 (lambda p: httpx.Response(200, text='not json'), 'provider_failed'),
                 (lambda p: httpx.Response(200, content=b'x' * 70000), 'provider_failed'),
                 (lambda p: httpx.Response(302, headers={'location': 'https://evil.example/'}), 'provider_failed')]
        for index, (build, reason) in enumerate(cases):
            with self.subTest(reason=reason, index=index):
                self.setUp()
                seen, _ = self.external(build)
                with patch.dict(os.environ, {APPROVAL_ENV: APPROVAL.reference}):
                    result = self.run_external()
                self.assertEqual((result.status, result.reason, result.claims), ('abstained', reason, ()))
                self.assertNotIn('secret', repr(result)); self.assertNotIn(KEY, repr(result))
                self.assertEqual(len(seen), 1)
                self.assertEqual(result.provenance['generation'], 'external-model')
                self.assertIn(result.provenance['egress'], ('attempted', 'completed'))

    def test_shield_block_prevents_egress(self):
        seen, _ = self.external()
        self.evidence = (replace(self.evidence[0], excerpt='BSN 111222333 belongs to the applicant.'),)
        with patch.dict(os.environ, {APPROVAL_ENV: APPROVAL.reference}):
            result = self.run_external()
        # The Shield masks (or blocks) the identifier; the Gateway never forwards altered evidence.
        self.assertEqual(result.status, 'abstained')
        self.assertIn(result.reason, ('shield_blocked', 'shield_modified_input'))
        self.assertEqual(seen, [])


if __name__ == '__main__':
    unittest.main()
