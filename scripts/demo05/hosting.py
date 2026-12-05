#!/usr/bin/env python3
"""DEMO05 offline plan. Provider writes are separately gated; no provisioning/deploy."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit, parse_qsl


SAFE_PROCESS_ENV = {'HOME', 'PATH', 'TMPDIR', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME',
                    'SYSTEMROOT', 'SSL_CERT_FILE', 'SSL_CERT_DIR'}


class Refusal(Exception):
    """Only fixed, non-secret diagnostic messages may escape."""


DB_ROLES = {'DATABASE_URL': 'bri_app',
            'BRI_DEMO05_CSV_DATABASE_URL': 'bri_csv_intake',
            'BRI_DEMO05_XLSX_DATABASE_URL': 'bri_xlsx_submitter',
            'BRI_DEMO05_CSV_WORKER_DATABASE_URL': 'bri_csv_worker',
            'BRI_DEMO05_XLSX_WORKER_DATABASE_URL': 'bri_xlsx_worker'}
HOSTED_OFF_FLAGS = {'BRI_DEMO05_HOSTED_INGESTION_ENABLED', 'BRI_DEMO05_HOSTED_WORKER_ENABLED',
                    'BRI_DEMO05_VOLUME_APPROVED'}
RAILWAY_KEYS = {'BRI_ENVIRONMENT', 'BRI_AUTH_MODE', 'BRI_DEV_AUTH_ENABLED',
                'SUPABASE_URL', 'SUPABASE_PUBLISHABLE_KEY', 'PGSSLROOTCERT',
                'BRI_DEMO05_VOLUME_ROOT'} | set(DB_ROLES) | HOSTED_OFF_FLAGS
# Every approved Vercel value is nonsecret and must support exact local readback.
# Future keys need explicit classification; never infer Config from a name prefix.
VERCEL_TYPES = {'BRI_UI_AUTH_MODE': 'config', 'BRI_API_ORIGIN': 'config',
                'BRI_WEB_ORIGIN': 'config', 'NEXT_PUBLIC_SUPABASE_URL': 'config',
                'NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY': 'config'}
VERCEL_KEYS = set(VERCEL_TYPES)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Refusal('Duplicate JSON fields are ambiguous; output suppressed.')
        result[key] = value
    return result


def public_key(value):
    if re.fullmatch(r'sb_publishable_[A-Za-z0-9_-]+', value):
        return True
    parts = value.split('.')
    if len(parts) != 3 or any(not re.fullmatch(r'[A-Za-z0-9_-]+', p) for p in parts):
        return False
    try:
        decoded = [base64.b64decode(p + '=' * (-len(p) % 4), altchars=b'-_', validate=True) for p in parts]
        if any(base64.urlsafe_b64encode(d).decode().rstrip('=') != p for p, d in zip(parts, decoded)):
            return False
        header = json.loads(decoded[0], object_pairs_hook=unique_object)
        claims = json.loads(decoded[1], object_pairs_hook=unique_object)
        return (header == {'alg': 'HS256', 'typ': 'JWT'} and len(decoded[2]) == 32
                and isinstance(claims, dict) and claims.get('role') == 'anon'
                and claims.get('ref') == 'bwqdyibvuecgthtatrtv'
                and claims.get('iss', 'supabase') == 'supabase')
    except (ValueError, TypeError, Refusal):
        return False


def validate(config):
    common = {'provider', 'purpose', 'name', 'project_id', 'capacity', 'variables'}
    railway = {'workspace_id', 'environment_id', 'service_id'}
    vercel = {'org_id', 'branch'}
    provider = config.get('provider')
    if provider not in ('railway', 'vercel'):
        raise Refusal('Unsupported provider.')
    expected = common | (railway if provider == 'railway' else vercel)
    if set(config) != expected or config['purpose'] != 'fictional-demo05':
        raise Refusal('Unexpected fields or non-demo purpose.')
    if config['name'] != ('bri-demo05-api' if provider == 'railway' else 'bri-demo05-web'):
        raise Refusal('Only dedicated DEMO05 target names are allowed.')
    if provider == 'railway':
        for key in ('workspace_id', 'project_id', 'environment_id', 'service_id'):
            if str(uuid.UUID(config[key])) != config[key]:
                raise Refusal('Railway IDs must be canonical UUIDs.')
    elif (not re.fullmatch(r'prj_[A-Za-z0-9]+', config['project_id'])
          or not re.fullmatch(r'team_[A-Za-z0-9]+', config['org_id'])
          or config['branch'] != 'demo/demo-03'):
        raise Refusal('Vercel requires pinned team/project and development branch.')
    allowed = RAILWAY_KEYS if provider == 'railway' else VERCEL_KEYS
    variables = config['variables']
    if not isinstance(variables, dict) or not variables or not set(variables) <= allowed:
        raise Refusal('Variable names are outside the approved provider allowlist.')
    if any(not isinstance(v, str) or not re.fullmatch(r'DEMO05_[A-Z0-9_]+', v)
           for v in variables.values()):
        raise Refusal('Variable sources must be private DEMO05 environment names.')
    capacity = config['capacity']
    if (not isinstance(capacity, dict)
            or set(capacity) != {'existing_dedicated', 'no_additional_spend', 'evidence', 'expires_at'}
            or not isinstance(capacity['evidence'], str)
            or not re.fullmatch(r'[A-Za-z0-9_./ -]{1,200}', capacity['evidence'])):
        raise Refusal('Capacity evidence must be a non-secret local reference.')


def write_command(config, key):
    if config['provider'] == 'railway':
        return ['railway', 'variable', 'set', key, '--stdin', '--skip-deploys',
                '--service', config['service_id'], '--environment', config['environment_id']]
    return ['vercel', 'env', 'add', key, '--environment', 'preview', '--git-branch',
            config['branch'], '--force', '--type', VERCEL_TYPES[key],
            '--scope', config['org_id'], '--non-interactive']


def plan(config):
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    commands = [write_command(config, key) for key in sorted(config['variables'])]
    return {'approval_sha256': digest, 'target': {k: v for k, v in config.items() if k != 'variables'},
            'variable_sources': config['variables'], 'commands': commands, 'deploy': False}


def execute(config, mode, approval):
    if mode == 'apply':
        if approval != plan(config)['approval_sha256']:
            raise Refusal('Exact target and capacity approval required before writes.')
        cap = config['capacity']
        expiry = datetime.fromisoformat(cap['expires_at'])
        if (cap['existing_dedicated'] is not True or cap['no_additional_spend'] is not True
                or expiry.tzinfo is None or expiry <= datetime.now(timezone.utc)):
            raise Refusal('Capacity approval missing or expired; no writes.')
    expected = {}
    for key, source in config['variables'].items():
        value = os.environ.get(source)
        if not value or '\x00' in value or '\n' in value or '\r' in value:
            raise Refusal('Private variable input is missing or multiline.')
        if key in {'BRI_AUTH_MODE', 'BRI_UI_AUTH_MODE'} and value not in {'supabase', 'disabled'}:
            raise Refusal('Only native Supabase or disabled auth mode accepted; never synthetic.')
        fixed = {'BRI_ENVIRONMENT': 'hosted-development',
                 'BRI_DEV_AUTH_ENABLED': 'false', 'PGSSLROOTCERT': '/app/deploy/supabase-root-2021.crt'}
        if key in fixed and value != fixed[key]:
            raise Refusal('Unsafe runtime mode or trust-root override; no provider call.')
        if key in {'BRI_API_ORIGIN', 'BRI_WEB_ORIGIN'}:
            if not re.fullmatch(r'https://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::443)?', value):
                raise Refusal('Only canonical HTTPS origins without path/userinfo are accepted.')
        if key in HOSTED_OFF_FLAGS and value != 'false':
            raise Refusal('Candidate hosted ingestion/worker/volume approval remain false; not qualified.')
        if key == 'BRI_DEMO05_VOLUME_ROOT' and value != '/data/bri-demo05':
            raise Refusal('Only canonical private /data/bri-demo05 volume root accepted; not mount qualification.')
        if key in DB_ROLES:
            db = urlsplit(value)
            role = DB_ROLES[key]
            direct = (db.hostname == 'db.bwqdyibvuecgthtatrtv.supabase.co' and db.username == role)
            pooler = (db.hostname == 'aws-1-eu-west-1.pooler.supabase.com'
                      and db.username == role + '.bwqdyibvuecgthtatrtv')
            if (db.scheme not in {'postgres', 'postgresql'} or not (direct or pooler) or not db.password or db.port != 5432
                    or db.path != '/postgres' or db.fragment
                    or parse_qsl(db.query, keep_blank_values=True) != [('sslmode', 'verify-full')]):
                raise Refusal('Only exact approved project/role direct or session-pooler verify-full URL accepted.')
        if key in {'SUPABASE_PUBLISHABLE_KEY', 'NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY'}:
            if not public_key(value):
                raise Refusal('Only existing publishable or exact-project public anon HS256 JWT accepted.')
        if key in {'SUPABASE_URL', 'NEXT_PUBLIC_SUPABASE_URL'} and value != 'https://bwqdyibvuecgthtatrtv.supabase.co':
            raise Refusal('Supabase project mismatch; no provider call.')
        expected[key] = value
    auth = {'RAILWAY_TOKEN', 'RAILWAY_API_TOKEN'} if config['provider'] == 'railway' else {'VERCEL_TOKEN'}
    env = {k: v for k, v in os.environ.items() if k in SAFE_PROCESS_ENV or k in auth}
    env['CI'] = 'true'
    if config['provider'] == 'vercel':
        env.update(VERCEL_ORG_ID=config['org_id'], VERCEL_PROJECT_ID=config['project_id'],
                   VERCEL_TELEMETRY_DISABLED='1')
    with tempfile.TemporaryDirectory(prefix='demo05-hosting-', dir=os.environ.get('TMPDIR')) as directory:
        def run(argv, value=None, structured=True) -> Any:
            try:
                result = subprocess.run(argv, input=value or '', env=env, cwd=directory,
                                        capture_output=True, text=True, timeout=60, check=False)
            except (OSError, subprocess.SubprocessError):
                raise Refusal('CLI unavailable or timed out; state may be ambiguous. No retry.') from None
            if result.returncode:
                raise Refusal('CLI failed; output suppressed. State may be ambiguous. No retry.')
            return json.loads(result.stdout, object_pairs_hook=unique_object) if structured else None

        c = config
        if c['provider'] == 'railway':
            identity = run(['railway', 'status', '--project', c['project_id'],
                            '--environment', c['environment_id'], '--json'])
            if (identity['id'] != c['project_id'] or identity['workspaceId'] != c['workspace_id']
                    or identity['deletedAt'] is not None):
                raise Refusal('Provider project/workspace mismatch.')
            services = [x['node'] for x in identity['services']['edges'] if x['node']['id'] == c['service_id']]
            environments = [x['node'] for x in identity['environments']['edges']
                            if x['node']['id'] == c['environment_id']]
            if (len(services) != 1 or services[0]['name'] != c['name'] or len(environments) != 1
                    or environments[0]['deletedAt'] is not None or environments[0]['canAccess'] is not True
                    or len([x for x in environments[0]['serviceInstances']['edges']
                            if x['node']['serviceId'] == c['service_id']]) != 1):
                raise Refusal('Dedicated service/environment mismatch or ambiguous identity.')
            # Link ONLY in a new private scratch directory; no repository target changes.
            run(['railway', 'link', '--workspace', c['workspace_id'], '--project', c['project_id'],
                 '--environment', c['environment_id'], '--service', c['service_id'], '--json'], structured=False)
            read = ['railway', 'variable', 'list', '--service', c['service_id'],
                    '--environment', c['environment_id'], '--json']
        else:
            identity = run(['vercel', 'api', '/v9/projects/' + c['project_id'],
                            '-X', 'GET', '--scope', c['org_id'], '--non-interactive'])
            if (identity['id'] != c['project_id'] or identity['accountId'] != c['org_id']
                    or identity['name'] != c['name'] or identity['rootDirectory'] != 'web'):
                raise Refusal('Vercel project/team/root mismatch.')
            # No shell; only allowlisted key names enter this source, never values.
            probe = 'import os,json; print(json.dumps({k:os.environ[k] for k in ' + repr(sorted(expected)) + ' if k in os.environ}))'
            read = ['vercel', 'env', 'run', '--environment', 'preview', '--git-branch', c['branch'],
                    '--scope', c['org_id'], '--non-interactive', '--', sys.executable, '-c', probe]
        current = run(read)
        if not isinstance(current, dict):
            raise Refusal('Unexpected variable readback shape.')
        if c['provider'] == 'railway' and any(
                current.get(flag, 'false') != 'false' and expected.get(flag) != 'false'
                for flag in HOSTED_OFF_FLAGS):
            raise Refusal('Existing hosted enablement lacks explicit disablement; no configuration writes.')
        changed = []
        for key in sorted(expected):
            if mode == 'apply' and current.get(key) != expected[key]:
                run(write_command(c, key), value=expected[key], structured=False)
                # Exact-target readback immediately after each successful write; never retry.
                current = run(read)
                if current.get(key) != expected[key]:
                    raise Refusal('Write readback mismatch; no retry or rollback.')
                changed.append(key)
        if c['provider'] == 'railway' and any(current.get(flag, 'false') != 'false' for flag in HOSTED_OFF_FLAGS):
            raise Refusal('Effective hosted flags are not all absent/false; no retry or rollback.')
        report = {'provider': c['provider'], 'project_id': c['project_id'],
                  'target': {k: v for k, v in c.items() if k not in {'capacity', 'variables'}},
                  'configuration_scope': 'provider variables, not running deployment',
                  'target_verified': True, 'changed': changed, 'deploy': False,
                  'variables': {key: {'present': key in current, 'matches': current.get(key) == value}
                                for key, value in expected.items()}}
        if not all(x['matches'] for x in report['variables'].values()):
            raise Refusal('Effective variables differ; no values printed. No retry or rollback.')
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['plan', 'apply', 'readback'])
    parser.add_argument('--config', required=True)
    parser.add_argument('--approve-target-cost')
    args = parser.parse_args()
    try:
        config = json.loads(Path(args.config).read_text(), object_pairs_hook=unique_object)
        validate(config)
        result = plan(config) if args.mode == 'plan' else execute(config, args.mode, args.approve_target_cost)
        print(json.dumps(result, indent=2))
    except Refusal as error:
        print('Refused: ' + str(error), file=sys.stderr)
        return 2
    except (ValueError, TypeError, KeyError, OSError, AttributeError, IndexError):
        print('Refused: invalid configuration; provider output suppressed.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
