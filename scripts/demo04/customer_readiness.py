#!/usr/bin/env python3
"""GET-only exact-project Auth roster preflight. Never emits provider payloads."""
import argparse
import json
import os
from pathlib import Path
import shlex
import ssl
import sys
import urllib.request

PROJECT = 'bwqdyibvuecgthtatrtv'
ORIGIN = 'https://' + PROJECT + '.supabase.co'
CUSTOMERS = ('blackravenstudios@outlook.com', 'ray.fluffy@outlook.com')
PLATFORM_EMAIL = 'ray@blackravenstudios.nl'
PLATFORM_ID = '0b7ebbdb-dadd-4ede-91df-4cc5243aac80'


def roster_totp_count(user):
    factors = user.get('factors')
    if factors is None:
        return None  # Directory omission is not proof that no factor exists.
    if not isinstance(factors, list) or not all(isinstance(factor, dict) for factor in factors):
        raise ValueError('invalid roster factor observation')
    return sum(factor.get('factor_type') == 'totp' and factor.get('status') == 'verified' for factor in factors)


def exhaust_roster(fetch):
    users, seen = [], set()
    for page in range(1, 10001):
        data = fetch(page)
        batch = data.get('users')
        if not isinstance(batch, list):
            raise ValueError('invalid roster response')
        if not batch:
            return users, page
        for user in batch:
            if not isinstance(user, dict) or not isinstance(user.get('id'), str) or user['id'] in seen:
                raise ValueError('invalid or repeated roster identity')
            seen.add(user['id']); users.append(user)
    raise ValueError('roster not exhausted')


def main():
    if os.environ.get('SSLKEYLOGFILE'):
        raise ValueError('TLS key logging is not permitted')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, default=Path(__file__).resolve().parents[2] / '.env.local')
    parser.add_argument('--project', required=True, choices=[PROJECT])
    args = parser.parse_args()
    # Parse only local configuration; never execute shell dotenv contents.
    config = {}
    for line in args.env_file.read_text().splitlines():
        line = line.strip()
        if line.startswith('export '): line = line[7:]
        if not line or line.startswith('#') or '=' not in line: continue
        key, value = line.split('=', 1)
        if key.strip() not in ('SUPABASE_URL', 'NEXT_PUBLIC_SUPABASE_URL', 'SUPABASE_SECRET_KEY'): continue
        parts = shlex.split(value, comments=True)
        if len(parts) != 1: raise ValueError('invalid configuration')
        config[key.strip()] = parts[0]
    urls = [config[k] for k in ('SUPABASE_URL', 'NEXT_PUBLIC_SUPABASE_URL') if k in config]
    if not urls or any(url != ORIGIN for url in urls): raise ValueError('project mismatch')
    secret = config['SUPABASE_SECRET_KEY']
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ValueError('redirect rejected')
    # TLS defaults, no environment proxy, no redirect, no mutation method.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    def fetch(page):
        request = urllib.request.Request(ORIGIN + '/auth/v1/admin/users?page=' + str(page) + '&per_page=100', headers={'apikey': secret, 'Authorization': 'Bearer ' + secret}, method='GET')
        with opener.open(request, timeout=30) as response:
            return json.load(response)
    users, pages = exhaust_roster(fetch)
    result = {'project': PROJECT, 'read_only': True, 'roster_exhausted': True, 'pages_read': pages, 'roster_count': len(users), 'accounts': []}
    for email in (*CUSTOMERS, PLATFORM_EMAIL):
        matches = [u for u in users if str(u.get('email', '')).lower() == email]
        result['accounts'].append({'email': email, 'matches': len(matches), 'users': [{'id': u['id'], 'email_confirmed': bool(u.get('email_confirmed_at')), 'invited': bool(u.get('invited_at')), 'verified_totp_factors': roster_totp_count(u), 'banned_until': u.get('banned_until')} for u in matches]})
    platform = [u for u in users if u['id'] == PLATFORM_ID]
    result['prepared_platform_exact_match'] = len(platform) == 1 and platform[0].get('email') == PLATFORM_EMAIL
    print(json.dumps(result, indent=2))
    return 0 if result['prepared_platform_exact_match'] else 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        print('Customer preflight failed; no roster absence or readiness conclusion. Provider details suppressed.', file=sys.stderr)
        sys.exit(1)
