"""Focused subprocess tests; all provider state below is fictional."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'scripts/demo05/hosting.py'


def target():
    return {'provider': 'railway', 'purpose': 'fictional-demo05',
            'name': 'bri-demo05-api', 'workspace_id': '11111111-1111-4111-8111-111111111111',
            'project_id': '22222222-2222-4222-8222-222222222222',
            'environment_id': '33333333-3333-4333-8333-333333333333',
            'service_id': '44444444-4444-4444-8444-444444444444',
            'capacity': {'existing_dedicated': True, 'no_additional_spend': True,
                         'evidence': 'fictional fixture only', 'expires_at': '2099-01-01T00:00:00+00:00'},
            'variables': {'BRI_ENVIRONMENT': 'DEMO05_INPUT_ENV'}}


class HostingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.config = self.base / 'target.json'
        self.data = target()
        self.env = {**os.environ, 'DEMO05_INPUT_ENV': 'hosted-development', 'PATH': str(self.base) + os.pathsep + os.environ['PATH']}

    def run_helper(self, mode='plan', *extra):
        self.config.write_text(json.dumps(self.data))
        return subprocess.run([sys.executable, str(HELPER), mode, '--config', str(self.config), *extra],
                              env=self.env, text=True, capture_output=True)

    def test_plan_is_offline_and_redacted(self):
        result = self.run_helper()
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertIn('--stdin', str(plan))
        self.assertNotIn('hosted-development', result.stdout)
        self.assertEqual(len(plan['approval_sha256']), 64)

    def test_refuses_unrelated_or_ambiguous_targets(self):
        for field, value in [('name', 'n8n'), ('provider', 'other'), ('service_id', '--help'),
                             ('purpose', 'production')]:
            with self.subTest(field=field):
                self.data = target()
                self.data[field] = value
                self.assertNotEqual(self.run_helper().returncode, 0)
        self.data = target()
        self.data['unexpected'] = 'secret-sentinel'
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('secret-sentinel', result.stderr)
    def provider_fixture(self, provider='railway', *, wrong_target=False, fail_write=False, stale=False, drift=False, hosted_drift=False):
        """Real executable stand-in; never contacts any provider."""
        state = self.base / 'state.json'
        state.write_text('{}')
        log = self.base / 'calls.jsonl'
        if provider == 'railway':
            c = target()
            identity = {'id': c['project_id'], 'workspaceId': c['workspace_id'], 'deletedAt': None,
                        'services': {'edges': [{'node': {'id': c['service_id'], 'name': c['name']}}]},
                        'environments': {'edges': [{'node': {'id': c['environment_id'], 'deletedAt': None,
                            'canAccess': True, 'serviceInstances': {'edges': [{'node': {'serviceId': c['service_id']}}]}}}]}}
        else:
            identity = {'id': 'prj_fixture', 'accountId': 'team_fixture', 'name': 'bri-demo05-web', 'rootDirectory': 'web'}
        if wrong_target:
            identity['id'] = 'wrong'
        script = f'''#!{sys.executable}
import json,sys,pathlib,os
state=pathlib.Path({str(state)!r}); log=pathlib.Path({str(log)!r})
types=state.with_suffix('.types.json')
t=json.loads(types.read_text()) if types.exists() else {{}}
a=sys.argv[1:]
with log.open('a') as f:f.write(json.dumps(a)+'\\n')
v=json.loads(state.read_text())
if a[0] in ('status','api'):print(json.dumps({identity!r}))
elif a[0]=='link':print('{{}}')
elif a[:2]==['variable','list']:print(json.dumps(v))
elif a[:2]==['env','run']:
 import subprocess
 assert os.environ.get('VERCEL_PROJECT_ID')=='prj_fixture'
 assert os.environ.get('VERCEL_ORG_ID')=='team_fixture'
 assert 'BRI_UI_AUTH_MODE' not in os.environ
 assert 'DEMO05_UI_MODE' not in os.environ
 readable={{k:value for k,value in v.items() if t.get(k)=='config'}}
 sys.exit(subprocess.run(a[a.index('--')+1:],env={{**os.environ,**readable}}).returncode)
elif a[:2] in (['variable','set'], ['env','add']):
 value=sys.stdin.read()
 if {fail_write!r}:
  print('provider-secret-sentinel '+value,file=sys.stderr);sys.exit(1)
 if not {stale!r}:
  v[a[2]]=value
  if a[:2]==['env','add']:
   t[a[2]]=a[a.index('--type')+1]
   types.write_text(json.dumps(t))
  if {drift!r} and a[2]=='BRI_ENVIRONMENT':v['BRI_AUTH_MODE']='unexpected-drift'
  if {hosted_drift!r}:v['BRI_DEMO05_HOSTED_WORKER_ENABLED']='true'
  state.write_text(json.dumps(v))
 print('provider-secret-sentinel '+value)
else:sys.exit(9)
'''
        executable = self.base / provider
        executable.write_text(script)
        executable.chmod(0o700)
        return state, log

    def approved_apply(self):
        planned = self.run_helper()
        self.assertEqual(planned.returncode, 0, planned.stderr)
        digest = json.loads(planned.stdout)['approval_sha256']
        return self.run_helper('apply', '--approve-target-cost', digest)

    def test_railway_apply_readback_and_idempotent_repeat(self):
        state, log = self.provider_fixture()
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['target']['service_id'], self.data['service_id'])
        self.assertEqual(json.loads(state.read_text()), {'BRI_ENVIRONMENT': 'hosted-development'})
        self.assertNotIn('hosted-development', result.stdout + result.stderr)
        self.assertNotIn('provider-secret-sentinel', result.stdout + result.stderr)
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        writes = [a for a in calls if a[:2] == ['variable', 'set']]
        self.assertEqual(len(writes), 1)
        self.assertIn('--stdin', writes[0])
        self.assertIn('--skip-deploys', writes[0])
        self.assertNotIn('hosted-development', log.read_text())
        readback = self.run_helper('readback')
        self.assertEqual(readback.returncode, 0, readback.stderr)
        self.assertTrue(json.loads(readback.stdout)['variables']['BRI_ENVIRONMENT']['matches'])

    def test_apply_requires_exact_target_cost_approval_before_any_cli(self):
        _, log = self.provider_fixture()
        result = self.run_helper('apply')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(log.exists())
        result = self.run_helper('apply', '--approve-target-cost', 'a' * 64)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(log.exists())
    def test_vercel_preview_apply_readback_is_pinned_and_idempotent(self):
        c = target()
        self.data = {k: v for k, v in c.items() if k not in ('workspace_id', 'environment_id', 'service_id')}
        self.data.update(provider='vercel', name='bri-demo05-web', project_id='prj_fixture',
                         org_id='team_fixture', branch='demo/demo-03',
                         variables={'BRI_UI_AUTH_MODE': 'DEMO05_UI_MODE'})
        self.env['DEMO05_UI_MODE'] = 'supabase'
        self.env['BRI_UI_AUTH_MODE'] = 'local-spoof-must-not-be-inherited'
        state, log = self.provider_fixture('vercel')
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(state.read_text()), {'BRI_UI_AUTH_MODE': 'supabase'})
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        writes = [a for a in calls if a[:2] == ['env', 'add']]
        self.assertEqual(len(writes), 1)
        self.assertIn('preview', writes[0])
        self.assertIn('demo/demo-03', writes[0])
        self.assertIn('team_fixture', writes[0])
        self.assertNotIn('--value', writes[0])
        self.assertNotIn('supabase', log.read_text() + result.stdout + result.stderr)
    def test_vercel_all_approved_keys_are_readable_config_not_secrets(self):
        c = target()
        self.data = {k: v for k, v in c.items() if k not in ('workspace_id', 'environment_id', 'service_id')}
        values = {'BRI_UI_AUTH_MODE': 'supabase',
                  'BRI_API_ORIGIN': 'https://api.example.test',
                  'BRI_WEB_ORIGIN': 'https://web.example.test',
                  'NEXT_PUBLIC_SUPABASE_URL': 'https://bwqdyibvuecgthtatrtv.supabase.co',
                  'NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_fictional_only'}
        self.data.update(provider='vercel', name='bri-demo05-web', project_id='prj_fixture',
                         org_id='team_fixture', branch='demo/demo-03',
                         variables={k: 'DEMO05_' + k for k in values})
        self.env.update({'DEMO05_' + k: v for k, v in values.items()})
        state, log = self.provider_fixture('vercel')
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(state.read_text()), values)
        self.assertEqual(json.loads(state.with_suffix('.types.json').read_text()),
                         dict.fromkeys(values, 'config'))
        self.assertTrue(all(v['matches'] for v in json.loads(result.stdout)['variables'].values()))
        self.assertEqual(self.run_helper('readback').returncode, 0)
        self.assertEqual(self.approved_apply().returncode, 0)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        writes = [a for a in calls if a[:2] == ['env', 'add']]
        self.assertEqual(len(writes), len(values))
        self.assertTrue(all(a[a.index('--type') + 1] == 'config' for a in writes))
        self.data['variables'] = {'BRI_FUTURE_SECRET': 'DEMO05_UNKNOWN'}
        before = log.read_text()
        self.assertEqual(self.run_helper().returncode, 2)
        self.assertEqual(self.run_helper('apply').returncode, 2)
        self.assertEqual(log.read_text(), before)

    def test_expired_or_unconfirmed_capacity_cannot_invoke_cli(self):
        _, log = self.provider_fixture()
        for field, value in [('expires_at', '2000-01-01T00:00:00+00:00'),
                             ('expires_at', '2099-01-01T00:00:00'),
                             ('existing_dedicated', False), ('no_additional_spend', False)]:
            with self.subTest(field=field, value=value):
                self.data = target()
                self.data['capacity'][field] = value
                self.assertNotEqual(self.approved_apply().returncode, 0)
                self.assertFalse(log.exists())

    def test_missing_private_input_cannot_invoke_cli(self):
        _, log = self.provider_fixture()
        del self.env['DEMO05_INPUT_ENV']
        self.assertNotEqual(self.approved_apply().returncode, 0)
        self.assertFalse(log.exists())

    def test_wrong_provider_identity_cannot_write_or_link(self):
        _, log = self.provider_fixture(wrong_target=True)
        self.assertNotEqual(self.approved_apply().returncode, 0)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], 'status')

    def test_provider_write_failure_is_redacted_and_not_retried(self):
        _, log = self.provider_fixture(fail_write=True)
        result = self.approved_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('hosted-development', result.stdout + result.stderr)
        self.assertNotIn('provider-secret-sentinel', result.stdout + result.stderr)
        self.assertIn('No retry', result.stderr)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(sum(a[:2] == ['variable', 'set'] for a in calls), 1)

    def test_successful_write_without_readback_match_is_not_success(self):
        _, log = self.provider_fixture(stale=True)
        result = self.approved_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('readback mismatch', result.stderr)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(sum(a[:2] == ['variable', 'set'] for a in calls), 1)

    def test_disallowed_variables_never_appear_in_plan_or_commands(self):
        for name in ('N8N_ENCRYPTION_KEY', 'SUPABASE_SERVICE_ROLE_KEY', 'NEXT_PUBLIC_DATABASE_URL'):
            with self.subTest(name=name):
                self.data['variables'] = {name: 'DEMO05_PRIVATE'}
                self.assertNotEqual(self.run_helper().returncode, 0)

    def test_supabase_url_must_match_existing_project_before_cli(self):
        _, log = self.provider_fixture()
        self.data['variables'] = {'SUPABASE_URL': 'DEMO05_SUPABASE_URL'}
        self.env['DEMO05_SUPABASE_URL'] = 'https://wrong.supabase.co'
        self.assertNotEqual(self.approved_apply().returncode, 0)
        self.assertFalse(log.exists())
    def test_auth_enablement_and_privileged_database_inputs_are_refused(self):
        _, log = self.provider_fixture()
        for key, value in [('BRI_AUTH_MODE', 'synthetic'), ('BRI_DEV_AUTH_ENABLED', 'true'),
                           ('DATABASE_URL', 'postgresql://postgres:fictional@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=verify-full'),
                           ('DATABASE_URL', 'postgresql://bri_app:fictional@db.wrong.supabase.co:5432/postgres?sslmode=verify-full'),
                           ('DATABASE_URL', 'postgresql://bri_app:fictional@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=require')]:
            with self.subTest(key=key, value=value):
                self.data = target()
                self.data['variables'] = {key: 'DEMO05_PRIVATE'}
                self.env['DEMO05_PRIVATE'] = value
                self.assertNotEqual(self.approved_apply().returncode, 0)
                self.assertFalse(log.exists())
    def test_apply_cannot_succeed_if_an_earlier_value_drifts(self):
        self.provider_fixture(drift=True)
        self.data['variables']['BRI_AUTH_MODE'] = 'DEMO05_AUTH_MODE'
        self.env['DEMO05_AUTH_MODE'] = 'disabled'
        result = self.approved_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('unexpected-drift', result.stdout + result.stderr)
    def test_insecure_or_non_origin_frontend_settings_cannot_invoke_cli(self):
        _, log = self.provider_fixture('vercel')
        for value in ('http://localhost:8000', 'https://api.example.test/path',
                      'https://user:pass@api.example.test', 'https://api.example.test/'):
            with self.subTest(value=value):
                c = target()
                self.data = {k: v for k, v in c.items() if k not in ('workspace_id', 'environment_id', 'service_id')}
                self.data.update(provider='vercel', name='bri-demo05-web', project_id='prj_fixture',
                                 org_id='team_fixture', branch='demo/demo-03',
                                 variables={'BRI_API_ORIGIN': 'DEMO05_ORIGIN'})
                self.env['DEMO05_ORIGIN'] = value
                self.assertNotEqual(self.approved_apply().returncode, 0)
                self.assertFalse(log.exists())
    def test_publishable_key_slot_rejects_secret_or_service_role_keys(self):
        import base64
        payload = base64.urlsafe_b64encode(json.dumps({'role': 'service_role', 'ref': 'bwqdyibvuecgthtatrtv'}).encode()).decode().rstrip('=')
        _, log = self.provider_fixture()
        for value in ('sb_secret_fictional', 'eyJhbGciOiJIUzI1NiJ9.' + payload + '.fictional'):
            with self.subTest(value=value):
                self.data['variables'] = {'SUPABASE_PUBLISHABLE_KEY': 'DEMO05_KEY'}
                self.env['DEMO05_KEY'] = value
                self.assertNotEqual(self.approved_apply().returncode, 0)
                self.assertFalse(log.exists())
    def test_existing_restricted_direct_db_and_publishable_inputs_converge(self):
        _, _ = self.provider_fixture()
        values = {'DATABASE_URL': 'postgresql://bri_app:fictional-only@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=verify-full',
                  'SUPABASE_URL': 'https://bwqdyibvuecgthtatrtv.supabase.co',
                  'SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_fictional_only'}
        self.data['variables'] = {k: 'DEMO05_' + k for k in values}
        self.env.update({'DEMO05_' + k: v for k, v in values.items()})
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(all(v['matches'] for v in json.loads(result.stdout)['variables'].values()))
        for value in values.values():
            self.assertNotIn(value, result.stdout + result.stderr)

    def test_duplicate_manifest_fields_are_rejected_without_printing_values(self):
        self.config.write_text('{"provider":"railway","provider":"vercel","secret":"fictional-sentinel"}')
        result = subprocess.run([sys.executable, str(HELPER), 'plan', '--config', str(self.config)],
                                env=self.env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('fictional-sentinel', result.stdout + result.stderr)
        self.assertIn('duplicate', result.stderr.lower())
    def test_native_supabase_mode_is_applicable_under_existing_approval(self):
        _, log = self.provider_fixture()
        self.data['variables'] = {'BRI_AUTH_MODE': 'DEMO05_AUTH', 'BRI_DEV_AUTH_ENABLED': 'DEMO05_DEV_AUTH'}
        self.env.update(DEMO05_AUTH='supabase', DEMO05_DEV_AUTH='false')
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(all(v['matches'] for v in json.loads(result.stdout)['variables'].values()))
        self.assertNotIn('supabase', log.read_text())
    def test_exact_approved_session_pooler_app_login_converges(self):
        _, log = self.provider_fixture()
        self.data['variables'] = {'DATABASE_URL': 'DEMO05_DB'}
        self.env['DEMO05_DB'] = 'postgresql://bri_app.bwqdyibvuecgthtatrtv:fictional@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=verify-full'
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(self.env['DEMO05_DB'], log.read_text() + result.stdout + result.stderr)
    def test_existing_legacy_anon_jwt_for_exact_project_is_applicable(self):
        import base64
        def segment(value):
            return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip('=')
        key = segment({'alg': 'HS256', 'typ': 'JWT'}) + '.' + segment({'iss': 'supabase', 'ref': 'bwqdyibvuecgthtatrtv', 'role': 'anon'}) + '.' + base64.urlsafe_b64encode(b'a' * 32).decode().rstrip('=')
        _, log = self.provider_fixture()
        self.data['variables'] = {'SUPABASE_PUBLISHABLE_KEY': 'DEMO05_KEY'}
        self.env['DEMO05_KEY'] = key
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(key, log.read_text() + result.stdout + result.stderr)
    def test_candidate_hosted_role_settings_can_be_staged_default_off(self):
        _, log = self.provider_fixture()
        roles = {'BRI_DEMO05_CSV_DATABASE_URL': 'bri_csv_intake',
                 'BRI_DEMO05_XLSX_DATABASE_URL': 'bri_xlsx_submitter',
                 'BRI_DEMO05_CSV_WORKER_DATABASE_URL': 'bri_csv_worker',
                 'BRI_DEMO05_XLSX_WORKER_DATABASE_URL': 'bri_xlsx_worker'}
        values = {key: f'postgresql://{role}.bwqdyibvuecgthtatrtv:fictional@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=verify-full'
                  for key, role in roles.items()}
        values.update(BRI_DEMO05_HOSTED_INGESTION_ENABLED='false', BRI_DEMO05_HOSTED_WORKER_ENABLED='false',
                      BRI_DEMO05_VOLUME_APPROVED='false', BRI_DEMO05_VOLUME_ROOT='/data/bri-demo05')
        self.data['variables'] = {key: 'DEMO05_' + key for key in values}
        self.env.update({'DEMO05_' + key: value for key, value in values.items()})
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(all(v['matches'] for v in json.loads(result.stdout)['variables'].values()))
        for role in roles.values():
            self.assertNotIn(role + '.', log.read_text() + result.stdout + result.stderr)
    def test_existing_unrequested_hosted_enablement_blocks_native_config_write(self):
        state, log = self.provider_fixture()
        state.write_text(json.dumps({'BRI_DEMO05_HOSTED_WORKER_ENABLED': 'true'}))
        self.data['variables'] = {'BRI_AUTH_MODE': 'DEMO05_AUTH'}
        self.env['DEMO05_AUTH'] = 'supabase'
        result = self.approved_apply()
        self.assertNotEqual(result.returncode, 0)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertFalse(any(a[:2] == ['variable', 'set'] for a in calls))
    def test_unrequested_hosted_flag_cannot_drift_on_successful_native_write(self):
        _, log = self.provider_fixture(hosted_drift=True)
        result = self.approved_apply()
        self.assertNotEqual(result.returncode, 0)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(sum(a[:2] == ['variable', 'set'] for a in calls), 1)
    def test_pooler_binding_rejects_lookalikes_wrong_region_port_role_and_tls(self):
        _, log = self.provider_fixture()
        good = 'postgresql://bri_app.bwqdyibvuecgthtatrtv:fictional@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=verify-full'
        bad = [good.replace('aws-1-eu-west-1', 'aws-0-eu-west-1'),
               good.replace('pooler.supabase.com', 'pooler.supabase.com.evil.test'),
               good.replace(':5432/', ':6543/'), good.replace('bri_app.', 'postgres.'),
               good.replace('bri_app.', 'bri_migrator.'), good.replace('bwqdyibvuecgthtatrtv:', 'wrong:'),
               good.replace('/postgres?', '/other?'), good.replace('verify-full', 'require'),
               good + '&sslmode=disable', good + '&sslrootcert=/tmp/untrusted',
               good.replace('bri_app.bwqdyibvuecgthtatrtv', 'bri_app')]
        self.data['variables'] = {'DATABASE_URL': 'DEMO05_DB'}
        for value in bad:
            with self.subTest(case=bad.index(value)):
                self.env['DEMO05_DB'] = value
                self.assertNotEqual(self.approved_apply().returncode, 0)
                self.assertFalse(log.exists())

    def test_every_hosted_database_slot_rejects_cross_role_credentials(self):
        _, log = self.provider_fixture()
        roles = {'DATABASE_URL': 'bri_app', 'BRI_DEMO05_CSV_DATABASE_URL': 'bri_csv_intake',
                 'BRI_DEMO05_XLSX_DATABASE_URL': 'bri_xlsx_submitter',
                 'BRI_DEMO05_CSV_WORKER_DATABASE_URL': 'bri_csv_worker',
                 'BRI_DEMO05_XLSX_WORKER_DATABASE_URL': 'bri_xlsx_worker'}
        for key, role in roles.items():
            wrong_role = 'bri_xlsx_worker' if role != 'bri_xlsx_worker' else 'bri_app'
            for host, username in [('db.bwqdyibvuecgthtatrtv.supabase.co', wrong_role),
                                   ('aws-1-eu-west-1.pooler.supabase.com', wrong_role + '.bwqdyibvuecgthtatrtv')]:
                with self.subTest(key=key, host=host):
                    self.data['variables'] = {key: 'DEMO05_DB'}
                    self.env['DEMO05_DB'] = f'postgresql://{username}:fictional@{host}:5432/postgres?sslmode=verify-full'
                    self.assertNotEqual(self.approved_apply().returncode, 0)
                    self.assertFalse(log.exists())

    def test_legacy_jwt_rejects_privilege_project_algorithm_and_embedded_key_confusion(self):
        import base64
        def segment(value):
            return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip('=')
        header, claims = {'alg': 'HS256', 'typ': 'JWT'}, {'role': 'anon', 'ref': 'bwqdyibvuecgthtatrtv', 'iss': 'supabase'}
        cases = [(dict(header, alg='none'), claims), (dict(header, alg='RS256'), claims),
                 (dict(header, jwk={'kty': 'oct', 'k': 'fictional'}), claims),
                 (dict(header, kid='caller-key'), claims), (dict(header, typ='JWE'), claims),
                 (header, dict(claims, role='service_role')), (header, dict(claims, role='postgres')),
                 (header, dict(claims, ref='wrong')), (header, {'role': 'anon'}),
                 (header, dict(claims, iss='wrong'))]
        _, log = self.provider_fixture()
        self.data['variables'] = {'SUPABASE_PUBLISHABLE_KEY': 'DEMO05_KEY'}
        for index, (h, c) in enumerate(cases):
            with self.subTest(case=index):
                self.env['DEMO05_KEY'] = segment(h) + '.' + segment(c) + '.' + base64.urlsafe_b64encode(b'a' * 32).decode().rstrip('=')
                self.assertNotEqual(self.approved_apply().returncode, 0)
                self.assertFalse(log.exists())

    def test_candidate_flags_never_accept_true_under_target_cost_approval(self):
        _, log = self.provider_fixture()
        for key in ('BRI_DEMO05_HOSTED_INGESTION_ENABLED', 'BRI_DEMO05_HOSTED_WORKER_ENABLED', 'BRI_DEMO05_VOLUME_APPROVED'):
            for value in ('true', 'TRUE', '1', 'false '):
                with self.subTest(key=key, value=value):
                    self.data['variables'] = {key: 'DEMO05_FLAG'}
                    self.env['DEMO05_FLAG'] = value
                    self.assertNotEqual(self.approved_apply().returncode, 0)
                    self.assertFalse(log.exists())

    def test_volume_root_is_canonical_and_cannot_create_or_approve_a_mount(self):
        _, log = self.provider_fixture()
        for value in ('/', '/tmp/demo05', '/data/../etc', '/data/bri-demo05/', 'data/bri-demo05'):
            with self.subTest(value=value):
                self.data['variables'] = {'BRI_DEMO05_VOLUME_ROOT': 'DEMO05_ROOT'}
                self.env['DEMO05_ROOT'] = value
                self.assertNotEqual(self.approved_apply().returncode, 0)
                self.assertFalse(log.exists())
        self.data['variables'] = {'RAILWAY_VOLUME_MOUNT_PATH': 'DEMO05_ROOT'}
        self.assertNotEqual(self.run_helper().returncode, 0)

    def test_candidate_contract_names_are_stagable_except_provider_owned_mount_path(self):
        contract = json.loads((ROOT / 'docs/demo05-hosted-contract.json').read_text())
        self.assertFalse(contract['default_enabled'])
        self.data['variables'] = {key: 'DEMO05_' + key for key in contract['environment']
                                  if key != 'RAILWAY_VOLUME_MOUNT_PATH'}
        result = self.run_helper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('RAILWAY_VOLUME_MOUNT_PATH', json.loads(result.stdout)['variable_sources'])
    def test_explicit_postgres_uri_scheme_is_preserved_without_normalization(self):
        state, _ = self.provider_fixture()
        self.data['variables'] = {'DATABASE_URL': 'DEMO05_DB'}
        value = 'postgres://bri_app.bwqdyibvuecgthtatrtv:fictional@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=verify-full'
        self.env['DEMO05_DB'] = value
        result = self.approved_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(state.read_text())['DATABASE_URL'], value)


if __name__ == '__main__':
    unittest.main()
