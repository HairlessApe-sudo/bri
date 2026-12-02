"""Real loopback HTTP contract exercise, not hosted/backend qualification."""
import asyncio
import base64
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from uuid import uuid4
import httpx
from test_demo05_loader import loader, ROOT

ACTOR = '00000000-0000-4000-8000-000000000001'
OTHER = '00000000-0000-4000-8000-000000000002'

def token(m, actor=ACTOR, aal='aal2'):
    def segment(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b'=').decode()
    return '.'.join([segment({'alg': 'ES256'}), segment({
        'sub': actor, 'session_id': str(uuid4()), 'iss': f'https://{m.PROJECT}.supabase.co/auth/v1',
        'aud': 'authenticated', 'role': 'authenticated', 'aal': aal,
        'amr': [{'method': 'totp', 'timestamp': int(time.time())}],
        'iat': int(time.time()), 'exp': int(time.time()) + 600}), 'c2ln'])

@contextlib.contextmanager
def fixture():
    m = loader()
    pack = m.read_pack(ROOT / 'demo/noordlicht')
    nodes = {d['responsible_unit']: d['responsible_unit'] for d, _ in pack}
    classes = {d['classification_label']: 'fixture-' + d['classification_label'] for d, _ in pack}
    state = {'posts': [], 'jobs': {}, 'keys': {}, 'fail_after': None, 'reject_after': None,
             'tenant': m.TENANT, 'nodes': nodes, 'classes': classes, 'invalid_receipt': False}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass
        def reply(self, status, value):
            raw = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            if self.path == '/v1/me/tenants':
                return self.reply(200, {'tenant_ids': [state['tenant']]})
            if self.path == '/v1/me/workspace':
                return self.reply(200, {'workspace': 'customer'})
            if self.path == '/v1/organizations/structure':
                return self.reply(200, {'nodes': [{'node_id': n} for n in set(state['nodes'].values())], 'relationships': []})
            if self.path.startswith('/v1/knowledge-metadata/catalogue/selection/'):
                return self.reply(200, [{'classification_id': c, 'label': label, 'category_id': 'fixture-category',
                                         'category_label': 'Fixture', 'description': None, 'retired': False}
                                        for label, c in state['classes'].items()])
            job = self.path.rsplit('/', 1)[-1]
            if job in state['jobs']:
                if state.get('fail_readback'):
                    return self.reply(503, {'detail': 'unavailable'})
                return self.reply(200, state['jobs'][job])
            return self.reply(404, {'detail': 'not found'})
        def do_POST(self):
            body = self.rfile.read(int(self.headers['Content-Length']))
            state['posts'].append((self.path, dict(self.headers), body))
            if state['reject_after'] == len(state['posts']):
                return self.reply(403, {'detail': 'denied'})
            key = self.headers['Idempotency-Key']
            if key not in state['keys']:
                job = state.get('same_job') or str(uuid4())
                receipt = {'id': job, 'state': 'ready'}
                state['keys'][key] = receipt
                state['jobs'][job] = receipt
            receipt = state['keys'][key]
            if state['fail_after'] == len(state['posts']):
                self.connection.shutdown(2)
                self.connection.close()
                return
            if state['invalid_receipt']:
                return self.reply(202, {**receipt, 'object_key': 'must-never-be-accepted'})
            self.reply(202, receipt)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    target = {'project': m.PROJECT, 'environment': 'isolated-fixture', 'tenant': m.TENANT,
              'origin': f'http://127.0.0.1:{server.server_port}', 'actor': ACTOR,
              'nodes': dict(nodes), 'classifications': dict(classes)}
    with tempfile.TemporaryDirectory() as tmp:
        async def execute(*, target_override=None, credential=None, checkpoint_override=None, **kwargs):
            chosen = target_override or target
            def provider(request):
                return httpx.Response(200, json={'id': ACTOR, 'factors': [
                    {'factor_type': 'totp', 'status': 'verified'}]})
            async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
                return await m.load(chosen, checkpoint_override or Path(tmp) / 'checkpoint.json', m.approval_phrase(chosen),
                                    credential or token(m), 'fixture-publishable', isolated_test=True,
                                    provider_client=client, **kwargs)
        try:
            yield m, state, target, Path(tmp) / 'checkpoint.json', execute
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

class HttpTests(unittest.TestCase):
    def test_sixteen_actual_uploads_then_read_only_resume(self):
        with fixture() as (m, state, target, checkpoint, execute):
            result = asyncio.run(execute())
            self.assertEqual(result['counts'], {'total': 16, 'csv': 8, 'xlsx': 8, 'confirmed': 16})
            self.assertEqual(len(state['jobs']), 16)
            self.assertEqual(len(state['posts']), 16)
            self.assertEqual(checkpoint.stat().st_mode & 0o777, 0o600)
            original = checkpoint.read_bytes()
            for (document, body), (path, headers, actual) in zip(m.read_pack(ROOT / 'demo/noordlicht'), state['posts']):
                self.assertEqual(path, '/v1/knowledge-metadata/' + document['format'] + '/uploads')
                self.assertEqual(headers['Content-Type'], m.MEDIA[document['format']])
                self.assertEqual(actual, body)
                self.assertEqual(headers['X-Node-ID'], target['nodes'][document['responsible_unit']])
                raw = headers['X-BRI-Metadata']
                metadata = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)))
                self.assertEqual(metadata['title'], document['proposed_metadata_template']['title'])
                self.assertEqual(metadata['primary_classification_id'], target['classifications'][document['classification_label']])
                self.assertNotIn('X-Tenant-ID', headers)
            second = asyncio.run(execute())
            self.assertEqual(second['counts']['confirmed'], 16)
            self.assertEqual(len(state['posts']), 16)
            self.assertEqual(checkpoint.read_bytes(), original)
            self.assertEqual(len(result['review_queue']), 16)

    def test_partial_and_ambiguous_success_reuses_original_key(self):
        with fixture() as (m, state, target, checkpoint, execute):
            state['fail_after'] = 5
            with self.assertRaisesRegex(m.Refused, 'ambiguous'):
                asyncio.run(execute())
            saved = json.loads(checkpoint.read_bytes())
            self.assertEqual(sum(i['status'] == 'confirmed' for i in saved['items']), 4)
            self.assertEqual(len(state['jobs']), 5)
            original_key = saved['items'][4]['key']
            with self.assertRaisesRegex(m.Refused, 'reconciliation'):
                asyncio.run(execute())
            self.assertEqual(len(state['posts']), 5)
            result = asyncio.run(execute(reconcile=True))
            self.assertEqual(result['counts']['confirmed'], 16)
            self.assertEqual(len(state['jobs']), 16)
            self.assertEqual(len(state['posts']), 17)
            self.assertEqual(state['posts'][5][1]['Idempotency-Key'], original_key)

    def test_invalid_receipt_stops_without_new_key(self):
        with fixture() as (m, state, target, checkpoint, execute):
            state['invalid_receipt'] = True
            with self.assertRaisesRegex(m.Refused, 'ambiguous native receipt'):
                asyncio.run(execute())
            saved = checkpoint.read_bytes()
            self.assertEqual(len(state['jobs']), 1)
            with self.assertRaisesRegex(m.Refused, 'reconciliation'):
                asyncio.run(execute())
            self.assertEqual(checkpoint.read_bytes(), saved)
            state['invalid_receipt'] = False
            self.assertEqual(asyncio.run(execute(reconcile=True))['counts']['confirmed'], 16)
            self.assertEqual(len(state['jobs']), 16)

    def test_resume_rejects_changed_actor_scope_environment_and_originals(self):
        with fixture() as (m, state, target, checkpoint, execute):
            asyncio.run(execute())
            changes = [{'actor': OTHER}, {'environment': 'different-environment'},
                       {'nodes': {**target['nodes'], 'org-noordlicht-root': 'other-node'}},
                       {'origin': target['origin'].replace('127.0.0.1', 'localhost')},
                       {'classifications': {**target['classifications'], 'policy': 'different-class'}}]
            for change in changes:
                with self.subTest(change=list(change)):
                    with self.assertRaises(m.Refused):
                        asyncio.run(execute(target_override={**target, **change}))
            with tempfile.TemporaryDirectory() as tmp:
                import shutil
                root = Path(tmp) / 'pack'
                shutil.copytree(ROOT / 'demo/noordlicht', root)
                (root / 'documents/nl-16.xlsx').write_bytes(b'changed')
                with self.assertRaisesRegex(m.Refused, 'original'):
                    asyncio.run(execute(pack_root=root))
            self.assertEqual(len(state['posts']), 16)

    def test_authoritative_scope_and_provider_assurance_fail_before_upload(self):
        from bri.api.authentication import MfaRejected, AuthenticationRejected
        with fixture() as (m, state, target, checkpoint, execute):
            for credential, exception in [(token(m, aal='aal1'), MfaRejected),
                                           (token(m, actor=OTHER), AuthenticationRejected)]:
                with self.assertRaises(exception):
                    asyncio.run(execute(credential=credential))
            state['tenant'] = 'another-tenant'
            with self.assertRaisesRegex(m.Refused, 'tenant'):
                asyncio.run(execute())
            state['tenant'] = m.TENANT
            state['classes'].pop('policy')
            with self.assertRaisesRegex(m.Refused, 'classification'):
                asyncio.run(execute())
            self.assertEqual(len(state['posts']), 0)
            self.assertFalse(checkpoint.exists())

    def test_review_queue_requires_distinct_provider_verified_account(self):
        with fixture() as (m, state, target, checkpoint, execute):
            asyncio.run(execute())
            with self.assertRaisesRegex(m.Refused, 'self-review'):
                m.reviewer_queue(json.loads(checkpoint.read_bytes()), ACTOR)
            queue = m.reviewer_queue(json.loads(checkpoint.read_bytes()), OTHER)
            self.assertEqual(len(queue), 16)
            self.assertTrue(all(row['native_detail'].endswith(row['format'] + ':' + row['id']) for row in queue))
            self.assertEqual(len(state['posts']), 16)

    def test_new_checkpoint_does_not_create_new_keys_for_same_bound_pack(self):
        with fixture() as (m, state, target, checkpoint, execute):
            asyncio.run(execute())
            old = json.loads(checkpoint.read_bytes())
            replacement = checkpoint.with_name('recovered-checkpoint.json')
            asyncio.run(execute(checkpoint_override=replacement))
            recovered = json.loads(replacement.read_bytes())
            self.assertEqual([i['key'] for i in old['items']], [i['key'] for i in recovered['items']])
            self.assertEqual(len(state['jobs']), 16)

    def test_failed_readback_retains_known_server_id_for_get_only_recovery(self):
        with fixture() as (m, state, target, checkpoint, execute):
            state['fail_readback'] = True
            with self.assertRaises(m.Refused):
                asyncio.run(execute())
            saved = json.loads(checkpoint.read_bytes())
            self.assertEqual(saved['items'][0]['receipt']['id'], next(iter(state['jobs'])))
            state['fail_readback'] = False
            result = asyncio.run(execute(reconcile=True))
            self.assertEqual(result['counts']['confirmed'], 16)
            self.assertEqual(len(state['posts']), 16)

    def test_checkpoint_rekey_is_rejected_before_another_request(self):
        with fixture() as (m, state, target, checkpoint, execute):
            state['fail_after'] = 1
            with self.assertRaises(m.Refused):
                asyncio.run(execute())
            saved = json.loads(checkpoint.read_bytes())
            saved['items'][0]['key'] = str(uuid4())
            checkpoint.write_text(json.dumps(saved))
            with self.assertRaisesRegex(m.Refused, 'key'):
                asyncio.run(execute(reconcile=True))
            self.assertEqual(len(state['posts']), 1)

    def test_duplicate_native_job_receipt_is_not_counted_as_sixteen_documents(self):
        with fixture() as (m, state, target, checkpoint, execute):
            state['same_job'] = str(uuid4())
            with self.assertRaisesRegex(m.Refused, 'duplicate native job'):
                asyncio.run(execute())
            saved = json.loads(checkpoint.read_bytes())
            self.assertEqual(sum(i['status'] == 'confirmed' for i in saved['items']), 1)

    def test_native_403_does_not_allow_automatic_replacement(self):
        with fixture() as (m, state, target, checkpoint, execute):
            state['reject_after'] = 3
            with self.assertRaisesRegex(m.Refused, 'denied'):
                asyncio.run(execute())
            saved = checkpoint.read_bytes()
            with self.assertRaisesRegex(m.Refused, 'reconciliation'):
                asyncio.run(execute())
            self.assertEqual(len(state['posts']), 3)
            self.assertEqual(saved, checkpoint.read_bytes())
            self.assertEqual(asyncio.run(execute(reconcile=True))['counts']['confirmed'], 16)
            self.assertEqual(len(state['jobs']), 16)

    def test_authenticated_reviewer_handoff_uses_actual_review_selection(self):
        with fixture() as (m, state, target, checkpoint, execute):
            asyncio.run(execute())
            async def review(actor):
                def provider(request):
                    return httpx.Response(200, json={'id': actor, 'factors': [
                        {'factor_type': 'totp', 'status': 'verified'}]})
                async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
                    return await m.authenticated_review_queue(target, checkpoint, token(m, actor=actor),
                        'fixture-publishable', isolated_test=True, provider_client=client)
            with self.assertRaisesRegex(m.Refused, 'self-review'):
                asyncio.run(review(ACTOR))
            result = asyncio.run(review(OTHER))
            self.assertEqual(len(result['review_queue']), 16)
            self.assertEqual(result['reviewer'], OTHER)
            self.assertEqual(len(state['posts']), 16)

    def test_checkpoint_permissions_and_symlinks_fail_before_network(self):
        with fixture() as (m, state, target, checkpoint, execute):
            checkpoint.write_text('{}')
            checkpoint.chmod(0o644)
            with self.assertRaisesRegex(m.Refused, 'private'):
                asyncio.run(execute())
            checkpoint.unlink()
            checkpoint.symlink_to(checkpoint.with_name('missing.json'))
            with self.assertRaisesRegex(m.Refused, 'private'):
                asyncio.run(execute())
            self.assertEqual(len(state['posts']), 0)

    def test_lock_blocks_second_loader_without_mutation(self):
        with fixture() as (m, state, target, checkpoint, execute):
            with m.checkpoint_lock(checkpoint):
                with self.assertRaisesRegex(m.Refused, 'another loader'):
                    asyncio.run(execute())
            self.assertEqual(len(state['posts']), 0)

    def test_missing_approval_and_invalid_metadata_never_upload(self):
        with fixture() as (m, state, target, checkpoint, execute):
            with self.assertRaisesRegex(m.Refused, 'approval'):
                asyncio.run(m.load(target, checkpoint, '', token(m), 'fixture-publishable', isolated_test=True))
            changed = {**target, 'classifications': {**target['classifications'], 'policy': 'not a valid id'}}
            with self.assertRaisesRegex(m.Refused, 'metadata'):
                asyncio.run(execute(target_override=changed))
            changed = {**target, 'nodes': {**target['nodes'], 'org-noordlicht-root': 'absent-node'}}
            with self.assertRaisesRegex(m.Refused, 'node absent'):
                asyncio.run(execute(target_override=changed))
            self.assertEqual(len(state['posts']), 0)
