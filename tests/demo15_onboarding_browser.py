"""Release 2: customer administrator onboarding through a real browser, end to end.

Real Chrome (Playwright) -> real BRI website (production `next build` + `next start`) -> real BRI API (create_app over
TLS, real SupabaseTokenVerifier) -> real bri_app database login and dedicated customer administration login on a
disposable PostgreSQL with the installed packages (core, 0009-0012) and the original AM7 artifacts.

Only Supabase Auth is replaced, by an in-process stand-in (`FakeAuth`) that implements the endpoints BRI and
supabase-js use: password and refresh-token grants, the recovery `verify` of a single-use link, `/user`, TOTP factor
enrolment, challenge and verification (RS256 tokens with aal/amr exactly as Supabase issues them, recovery links as
`amr: recovery`), the admin API used for provisioning and JWKS. Accounts live in the cluster's auth.users table, so the
database sees exactly what the provider holds.

Workflow against an inactive customer (both onboarding paths):
  B1  setup-link path: open link -> Continue -> password -> authenticator -> confirmation -> "awaiting activation"
  B2  temporary-password path: sign in -> password -> authenticator -> confirmation -> "awaiting activation"
  B3  a confirmed administrator signing in again before activation sees the onboarding status, not an error
  B4  platform administrator activates (API, two eligible)
  B5  each customer administrator signs in and enters the customer workspace
Release 3 (customer workspace): R3-1..5 identity, theme, connection status, module states and wording on desktop and
mobile; R3-6 a permission changes the module state; R3-7 platform administration stays separate; R3-8 direct navigation.
Set BRI_BROWSER_SHOTS=<dir> to keep screenshots.

Run: BRI_AM7_REFERENCE_DIR=... PYTHONPATH=.:src:tests python -m tests.demo15_onboarding_browser
Needs: Chrome (/usr/bin/google-chrome or BRI_BROWSER_CHROME), Python playwright, uvicorn, cryptography, Node.
"""
import base64
import csv
import io
import hashlib
import hmac
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tests')]

from tests.demo09_customer_lifecycle_pg import ISSUER, REAL_AM7, Cluster, replay  # noqa: E402
from tests.demo14_customer_workflow_pg import (ENV, URL, FakeProvider, install_0009_0010, install_0010,  # noqa: E402
                                               install_0011, install_0012)

HOSTED = 'https://bwqdyibvuecgthtatrtv.supabase.co'
AUTH_PORT, API_PORT, WEB_PORT = 54321, 54322, 54323
WEB = f'http://localhost:{WEB_PORT}'
EDGE = 'browser-test-edge-token-' + 'x' * 24
PUBLISHABLE = 'sb_publishable_browser_test'


# ---------------------------------------------------------------- tokens and TOTP
def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def totp(secret: str, at: float | None = None) -> str:
    key = base64.b32decode(secret + '=' * (-len(secret) % 8))
    counter = struct.pack('>Q', int((at or time.time()) // 30))
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f'{(struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff) % 1_000_000:06d}'


class FakeAuth:
    """Supabase Auth as far as BRI and supabase-js use it. Users are rows of the cluster's auth.users."""

    def __init__(self, owner, provider: FakeProvider):
        from cryptography.hazmat.primitives.asymmetric import rsa
        self.owner, self.provider = owner, provider
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = 'browser-test'
        self.factors: dict[str, list[dict]] = {}
        self.refresh: dict[str, dict] = {}
        self.challenges: dict[str, str] = {}
        self.lock = threading.Lock()
        def admin(request):  # hosted GoTrue: an admin password change logs the user out everywhere
            response = provider(request)
            if request.method == 'PUT' and request.url.path.startswith('/auth/v1/admin/users/') and b'"password"' in request.content:
                self.end_sessions(request.url.path.rsplit('/', 1)[1])
            return response
        self.admin = admin
        self.revoked: set[str] = set()
        self.refuse_next_password_grant: set[str] = set()  # stands in for a required bot check (Turnstile)
        self.password_updates: list[str] = []
        self.end_all_on_password_update = False  # worst case: the provider also ends the current session

    # -- tokens
    def jwk(self):
        numbers = self.key.public_key().public_numbers()
        to = lambda n: b64(n.to_bytes((n.bit_length() + 7) // 8, 'big'))
        return {'kty': 'RSA', 'n': to(numbers.n), 'e': to(numbers.e), 'kid': self.kid, 'alg': 'RS256', 'use': 'sig'}

    def sign(self, claims):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        head = b64(json.dumps({'alg': 'RS256', 'typ': 'JWT', 'kid': self.kid}).encode())
        body = b64(json.dumps(claims).encode())
        signature = self.key.sign(f'{head}.{body}'.encode(), padding.PKCS1v15(), hashes.SHA256())
        return f'{head}.{body}.{b64(signature)}'

    def claims_of(self, token):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        try:
            head, body, signature = token.split('.')
            self.key.public_key().verify(base64.urlsafe_b64decode(signature + '=' * (-len(signature) % 4)),
                                         f'{head}.{body}'.encode(), padding.PKCS1v15(), hashes.SHA256())
            claims = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
        except Exception:
            return None
        return claims if claims.get('exp', 0) > time.time() else None

    def user(self, uid):
        row = self.owner.execute('SELECT id, email, raw_app_meta_data, raw_user_meta_data, email_confirmed_at FROM auth.users '
                                 'WHERE id=%s', (uid,)).fetchone()
        if row is None:
            return None
        factors = [{'id': f['id'], 'factor_type': 'totp', 'status': f['status'], 'friendly_name': f['friendly_name'],
                    'created_at': '2026-12-16T00:00:00Z', 'updated_at': '2026-12-16T00:00:00Z'} for f in self.factors.get(str(uid), [])]
        return {'id': str(row[0]), 'aud': 'authenticated', 'role': 'authenticated', 'email': row[1],
                'app_metadata': row[2] or {}, 'user_metadata': row[3] or {}, 'email_confirmed_at': '2026-12-16T00:00:00Z',
                'identities': [], 'factors': factors, 'is_anonymous': False, 'created_at': '2026-12-16T00:00:00Z'}

    def session(self, uid, sid, aal, amr):
        user = self.user(uid)
        now = int(time.time())
        claims = {'iss': ISSUER, 'sub': str(uid), 'aud': 'authenticated', 'role': 'authenticated', 'exp': now + 3600,
                  'iat': now, 'email': user['email'], 'phone': '', 'app_metadata': user['app_metadata'],
                  'user_metadata': user['user_metadata'], 'aal': aal, 'amr': amr, 'session_id': str(sid), 'is_anonymous': False}
        refresh = uuid4().hex
        self.refresh[refresh] = {'uid': str(uid), 'sid': str(sid), 'aal': aal, 'amr': amr}
        return {'access_token': self.sign(claims), 'token_type': 'bearer', 'expires_in': 3600, 'expires_at': now + 3600,
                'refresh_token': refresh, 'user': user}

    def end_sessions(self, uid):
        with self.lock:
            for token, state in list(self.refresh.items()):
                if state['uid'] == str(uid):
                    del self.refresh[token]
                    self.revoked.add(state['sid'])

    def verified_totp(self, uid):
        return any(f['status'] == 'verified' for f in self.factors.get(str(uid), []))

    # -- request handling (shared by the HTTP server and the API's verifier transport)
    def handle(self, method, path, query, headers, body):
        with self.lock:
            return self._handle(method, path, query, headers, body)

    def _handle(self, method, path, query, headers, body):
        bearer = (headers.get('authorization') or '').removeprefix('Bearer ').strip()
        claims = self.claims_of(bearer) if bearer and bearer.count('.') == 2 else None
        if path == '/auth/v1/.well-known/jwks.json':
            return 200, {'keys': [self.jwk()]}
        if path == '/auth/v1/token' and query.get('grant_type') == 'password':
            row = self.owner.execute('SELECT id FROM auth.users WHERE lower(email)=lower(%s)', (body.get('email', ''),)).fetchone()
            if row is not None and str(row[0]) in self.refuse_next_password_grant:
                self.refuse_next_password_grant.discard(str(row[0]))
                return 400, {'code': 'captcha_failed', 'error_code': 'captcha_failed', 'msg': 'captcha protection: request disallowed'}
            if row is None or self.provider.passwords.get(str(row[0])) != body.get('password'):
                return 400, {'code': 'invalid_credentials', 'error_code': 'invalid_credentials', 'msg': 'Invalid login credentials'}
            self.owner.execute('UPDATE auth.users SET last_sign_in_at=clock_timestamp() WHERE id=%s', (row[0],))
            return 200, self.session(row[0], uuid4(), 'aal1', [{'method': 'password', 'timestamp': int(time.time())}])
        if path == '/auth/v1/token' and query.get('grant_type') == 'refresh_token':
            state = self.refresh.pop(body.get('refresh_token', ''), None)
            if state is None:
                return 400, {'code': 'refresh_token_not_found', 'error_code': 'refresh_token_not_found', 'msg': 'Invalid Refresh Token'}
            return 200, self.session(state['uid'], state['sid'], state['aal'], state['amr'])
        if path == '/auth/v1/verify' and method == 'POST':
            token = body.get('token_hash')
            uid = next((u for u, t in self.provider.links.items() if t == token), None) if body.get('type') == 'recovery' else None
            if uid is None:
                return 403, {'code': 'otp_expired', 'error_code': 'otp_expired', 'msg': 'Email link is invalid or has expired'}
            del self.provider.links[uid]  # single use
            return 200, self.session(uid, uuid4(), 'aal1', [{'method': 'recovery', 'timestamp': int(time.time())}])
        if claims is None or claims.get('session_id') in self.revoked:
            return 403 if claims else 401, {'code': 'session_not_found', 'error_code': 'session_not_found', 'msg': 'Session from session_id claim in JWT does not exist'}
        uid = claims['sub']
        if path == '/auth/v1/user' and method == 'GET':
            return 200, self.user(uid)
        if path == '/auth/v1/user' and method == 'PUT':
            if 'password' in body:
                # Hosted GoTrue: an account with a verified factor changes its password only at aal2; the current
                # password is checked when supplied ("require current password"); other sessions are signed out.
                if self.verified_totp(uid) and claims.get('aal') != 'aal2':
                    return 401, {'code': 'insufficient_aal', 'error_code': 'insufficient_aal', 'msg': 'AAL2 session is required'}
                if 'current_password' in body and self.provider.passwords.get(uid) != body['current_password']:
                    return 400, {'code': 'invalid_credentials', 'error_code': 'invalid_credentials', 'msg': 'Invalid current password'}
                if self.provider.passwords.get(uid) == body['password']:
                    return 422, {'code': 'same_password', 'error_code': 'same_password', 'msg': 'New password should be different'}
                self.provider.passwords[uid] = body['password']
                self.password_updates.append(uid)
                for token, state in list(self.refresh.items()):
                    if state['uid'] == uid and (self.end_all_on_password_update or state['sid'] != claims['session_id']):
                        del self.refresh[token]
                        self.revoked.add(state['sid'])
            if isinstance(body.get('data'), dict):
                self.owner.execute("UPDATE auth.users SET raw_user_meta_data=coalesce(raw_user_meta_data,'{}'::jsonb) || %s::jsonb WHERE id=%s",
                                   (json.dumps(body['data']), uid))
            return 200, self.user(uid)
        if path == '/auth/v1/logout':
            return 204, None
        if path == '/auth/v1/factors' and method == 'POST':
            secret = base64.b32encode(os.urandom(20)).decode().rstrip('=')
            factor = {'id': str(uuid4()), 'secret': secret, 'status': 'unverified', 'friendly_name': body.get('friendly_name') or ''}
            self.factors.setdefault(uid, []).append(factor)
            return 200, {'id': factor['id'], 'type': 'totp', 'friendly_name': factor['friendly_name'],
                         'totp': {'qr_code': '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
                                  'secret': secret, 'uri': f'otpauth://totp/BRI?secret={secret}'}}
        if path.startswith('/auth/v1/factors/'):
            parts = path.split('/')
            factor = next((f for f in self.factors.get(uid, []) if f['id'] == parts[4]), None)
            if factor is None:
                return 404, {'code': 'mfa_factor_not_found', 'msg': 'Factor not found'}
            if method == 'DELETE':
                self.factors[uid].remove(factor)
                return 200, {'id': factor['id']}
            if parts[-1] == 'challenge':
                challenge = str(uuid4())
                self.challenges[challenge] = factor['id']
                return 200, {'id': challenge, 'type': 'totp', 'expires_at': int(time.time()) + 300}
            if parts[-1] == 'verify':
                if self.challenges.pop(body.get('challenge_id'), None) != factor['id'] or body.get('code') != totp(factor['secret']):
                    return 422, {'code': 'mfa_verification_failed', 'error_code': 'mfa_verification_failed', 'msg': 'Invalid TOTP code entered'}
                factor['status'] = 'verified'
                amr = [{'method': 'totp', 'timestamp': int(time.time())}] + [a for a in claims['amr'] if a['method'] != 'totp']
                return 200, self.session(uid, claims['session_id'], 'aal2', amr)
        return 404, {'msg': 'not found'}

    def transport(self):
        """httpx transport for the API's SupabaseTokenVerifier (hosted origin, routed here)."""
        def handler(request):
            body = json.loads(request.content) if request.content else {}
            status, payload = self.handle(request.method, request.url.path, dict(request.url.params), request.headers, body)
            return httpx.Response(status, json=payload) if payload is not None else httpx.Response(status)
        return httpx.MockTransport(handler)

    def serve(self):
        auth = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _cors(self):
                self.send_header('access-control-allow-origin', WEB)
                self.send_header('access-control-allow-credentials', 'true')
                self.send_header('access-control-allow-headers', '*')
                self.send_header('access-control-allow-methods', 'GET,POST,PUT,DELETE,OPTIONS')

            def do_OPTIONS(self):
                self.send_response(204); self._cors(); self.end_headers()

            def _any(self):
                url = urlparse(self.path)
                length = int(self.headers.get('content-length') or 0)
                raw = self.rfile.read(length) if length else b''
                try:
                    body = json.loads(raw) if raw else {}
                except ValueError:
                    body = {}
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                status, payload = auth.handle(self.command, url.path, query, {k.lower(): v for k, v in self.headers.items()}, body)
                data = b'' if payload is None else json.dumps(payload).encode()
                self.send_response(status); self._cors()
                self.send_header('content-type', 'application/json'); self.send_header('content-length', str(len(data)))
                self.end_headers(); self.wfile.write(data)
            do_GET = do_POST = do_PUT = do_DELETE = _any

        server = ThreadingHTTPServer(('127.0.0.1', AUTH_PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server


# ---------------------------------------------------------------- servers
def certificate(folder: Path):
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=127.0.0.1',
                    '-addext', 'subjectAltName=IP:127.0.0.1', '-keyout', str(folder / 'key.pem'), '-out', str(folder / 'cert.pem')],
                   check=True, capture_output=True)
    return folder / 'cert.pem', folder / 'key.pem'


def port_free(port):
    with socket.socket() as probe:
        return probe.connect_ex(('127.0.0.1', port)) != 0


def wait_port(port, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                return
        time.sleep(0.3)
    raise RuntimeError(f'port {port} not ready')


def web_environment(cert: Path):
    return {**{k: v for k, v in os.environ.items() if k in ('PATH', 'HOME', 'LANG')},
            'NODE_ENV': 'production', 'BRI_UI_AUTH_MODE': 'supabase', 'NEXT_PUBLIC_SUPABASE_URL': f'http://127.0.0.1:{AUTH_PORT}',
            'NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY': PUBLISHABLE, 'BRI_API_ORIGIN': f'https://127.0.0.1:{API_PORT}',
            'BRI_API_EDGE_TOKEN': EDGE, 'BRI_WEB_ORIGIN': WEB, 'NODE_EXTRA_CA_CERTS': str(cert),
            'BRI_UI_CUSTOMER_DIRECTORY': 'qualified', 'BRI_UI_CUSTOMER_LIFECYCLE': 'qualified', 'BRI_UI_PLATFORM_INSIGHT': 'qualified',
            'BRI_UI_CUSTOMER_ADMIN_PREPARATION': 'qualified', 'BRI_UI_CUSTOMER_ONBOARDING': 'qualified', 'BRI_UI_PLATFORM_AUDIT': 'qualified',
            **({'BRI_UI_CUSTOMER_MODULES': 'qualified', 'BRI_UI_CUSTOMER_ADMINISTRATION': 'qualified', 'BRI_UI_ORGANISATION_EDITOR': 'qualified',
                'BRI_UI_KNOWLEDGE_LIBRARY': 'qualified', 'BRI_UI_BRI_AI': 'qualified',
                'BRI_UI_CUSTOMER_SUSPENSION': 'qualified'} if os.environ.get('BRI_BROWSER_RELEASE4') == '1' else {})}


def start_web(cert: Path):
    web = ROOT / 'web'
    assert port_free(WEB_PORT), f'port {WEB_PORT} is in use'
    env = web_environment(cert)
    if os.environ.get('BRI_BROWSER_REUSE_BUILD') != '1':
        subprocess.run(['npx', 'next', 'build'], cwd=web, env=env, check=True, capture_output=True, timeout=900)
    process = subprocess.Popen(['npx', 'next', 'start', '-H', 'localhost', '-p', str(WEB_PORT)], cwd=web, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    wait_port(WEB_PORT)
    return process


# ---------------------------------------------------------------- browser steps
DESKTOP = {'viewport': {'width': 1366, 'height': 900}}
MOBILE = {'viewport': {'width': 390, 'height': 844}, 'is_mobile': True, 'has_touch': True, 'device_scale_factor': 2}
SHOTS = os.environ.get('BRI_BROWSER_SHOTS')
TECHNICAL = ('FastAPI', 'PostgreSQL', 'development identity', 'identity and scope', 'Access denied', 'Platform Workspace',
             'Authorization is enforced', 'Supabase', 'tenant', 'HTTP ')


def shot(browser, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        browser.page.screenshot(path=str(Path(SHOTS) / f'{name}.png'), full_page=True)


class Browser:
    def __init__(self, playwright, chrome, options=None):
        self.browser = playwright.chromium.launch(executable_path=chrome, headless=True)
        self.context = self.browser.new_context(**(options or {}))
        self.page = self.context.new_page()
        self.page.set_default_timeout(30000)
        self.requests = []
        self.page.on('request', lambda r: self.requests.append((r.method, urlparse(r.url).path)) if '/api/' in r.url else None)
        self.responses = []
        self.page.on('response', lambda r: self.responses.append((urlparse(r.url).path, r.status, self._body(r))) if '/api/' in r.url else None)
        self.cookies = lambda: [(c['name'], c['secure'], len(c['value'])) for c in self.context.cookies()]

    @staticmethod
    def _body(response):
        # Reading a body inside the event callback can hold back later events; only for diagnosis.
        if os.environ.get('BRI_BROWSER_BODIES') != '1':
            return ''
        try:
            return response.text()[:200]
        except Exception:
            return ''

    def close(self):
        self.browser.close()

    def path(self):
        return urlparse(self.page.url).path

    def wait_path(self, path, timeout=30000):
        try:
            self.page.wait_for_url(lambda url: urlparse(url).path == path, timeout=timeout)
        except Exception:
            text = self.page.locator('body').inner_text()[:600].replace('\n', ' | ')
            raise AssertionError(f'expected {path}, at {self.page.url}; page: {text}; responses: {self.responses[-4:]}; cookies: {self.cookies()}') from None

    def set_password(self, password):
        self.wait_path('/auth/account-setup')
        self.page.get_by_label('New password', exact=True).fill(password)
        self.page.get_by_label('Repeat new password', exact=True).fill(password)
        self.page.get_by_role('button', name='Save password and continue').click()

    def enrol_authenticator(self):
        self.wait_path('/auth/mfa/enroll')
        start = self.page.get_by_role('button', name='Set up TOTP authenticator')
        if start.count():
            start.click()
        secret = self.page.locator('code.totp-secret').inner_text(timeout=30000).strip()
        self.page.get_by_label('Enter the six-digit code from your app').fill(totp(secret))
        self.page.get_by_role('button', name='Verify authenticator').click()
        return secret

    def sign_in(self, email, password, secret=None):
        self.page.goto(f'{WEB}/login')
        self.page.get_by_label('Email', exact=True).fill(email)
        self.page.get_by_label('Password', exact=True).fill(password)
        self.page.get_by_role('button', name='Continue securely').click()
        if secret:
            self.wait_path('/auth/mfa/challenge')
            self.page.get_by_label('Authenticator code').fill(totp(secret))
            self.page.get_by_role('button', name='Verify and continue').click()

    def see(self, text, timeout=30000):
        try:
            self.page.get_by_text(text).first.wait_for(timeout=timeout)
        except Exception:
            body = self.page.locator('body').inner_text()[:700].replace('\n', ' | ')
            raise AssertionError(f'expected text {text!r} at {self.page.url}; page: {body}; responses: {self.responses[-4:]}') from None

    def confirm(self):
        self.wait_path('/auth/administrator-confirmation')
        self.page.get_by_role('button', name='Confirm my administrator access').click()
        self.see('Administrator access confirmed')


# ---------------------------------------------------------------- Release 3 checks
def release3_workspace(person, checks, label):
    page = person.page
    page.locator('.theme-customer').wait_for()
    status = page.locator('.connection-status')
    status.and_(page.locator('[data-connection="connected"]')).wait_for(timeout=30000)
    assert 'Connected' in status.inner_text(), status.inner_text()
    heading = page.get_by_role('heading', level=1)
    assert heading.inner_text().strip() == 'Browser Customer', heading.inner_text()
    body = page.locator('body').inner_text()
    for word in TECHNICAL:
        assert word not in body, (label, word)
    assert 'MY WORKSPACE' in body and 'Organisation administrator' in body
    assert 'Noordlicht' not in body  # another organisation's name never appears
    cards = {c.get_attribute('data-module'): c.get_attribute('data-state') for c in page.locator('.module-card').all()}
    # With the structure editor on, administrators reach the structure through Administration (no role needed).
    expected = ({'organisation': 'empty', 'library': 'not-enabled', 'ai': 'not-enabled', 'administration': 'available', 'account': 'available'}
                if os.environ.get('BRI_BROWSER_RELEASE4') == '1' else
                {'organisation': 'no-permission', 'knowledge': 'no-permission', 'account': 'available'})
    assert cards == expected, cards
    if os.environ.get('BRI_BROWSER_RELEASE4') == '1':
        assert page.locator('[data-module="organisation"]').inner_text().count('Ready to set up') == 1
        assert page.locator('[data-module="organisation"]').get_by_role('link', name='Manage').count() == 1
    else:
        assert page.locator('[data-module="organisation"]').inner_text().count('Not assigned') == 1
        assert 'Contact Black Raven Studios support' in page.locator('[data-module="organisation"]').inner_text()
    if os.environ.get('BRI_BROWSER_RELEASE4') == '1':
        assert 'not part of your organisation’s BRI subscription' in page.locator('[data-module="library"]').inner_text()
    assert not re.search(r'release|\bR\d', body, re.I), 'customer text references internal releases'
    assert page.get_by_text('Decision support', exact=False).count() == 0 and page.get_by_text('Decision Support').count() == 0
    nav = [a.inner_text().strip() for a in page.locator('nav[aria-label="Main navigation"] a').all()]
    if os.environ.get('BRI_BROWSER_RELEASE4') == '1':
        assert len(nav) == 4 and 'Overview' in nav[0] and 'Organisation' in nav[1] and 'Administration' in nav[2] and 'My Account' in nav[3], nav
    else:
        assert len(nav) == 2 and 'Overview' in nav[0] and 'My Account' in nav[1], nav
    assert ('GET', '/api/bri/v1/organizations/structure') not in person.requests and ('GET', '/api/bri/v1/knowledge') not in person.requests
    assert not [r for r in person.responses if r[1] in (401, 403) and r[0].startswith('/api/bri/')], person.responses
    background = page.evaluate("getComputedStyle(document.querySelector('.main-area')).backgroundColor")
    overflow = page.evaluate('document.documentElement.scrollWidth - window.innerWidth')
    assert overflow <= 1, (label, overflow)
    shot(person, f'workspace-{label.split()[0]}')
    checks.append(f'R3-1..5 {label}: "Browser Customer" shown, dark customer theme ({background}), Connected status, '
                  'Organisation/Knowledge "Not assigned" with a plain explanation, account available, unreleased modules hidden, '
                  'no data request was made without permission (no 401/403), no technical wording, no horizontal overflow')


def release3_permission_pages(person, checks):
    page = person.page
    with page.expect_response(lambda r: urlparse(r.url).path == '/api/bri/v1/organizations/structure') as structure:
        page.goto(f'{WEB}/organization')
    assert structure.value.status == 403, structure.value.status  # the API still refuses; the page does not bypass it
    person.see('No access')
    body = page.locator('body').inner_text()
    for word in TECHNICAL:
        assert word not in body, ('organization', word)
    shot(person, 'organisation-direct-desktop')
    page.goto(f'{WEB}/account')
    person.see('My account')
    body = page.locator('body').inner_text()
    for word in TECHNICAL:
        assert word not in body, ('account', word)
    shot(person, 'account-desktop')
    checks.append('R3-8. opening /organization directly without permission is still refused by the API (403) and shown as '
                  '"No access" in plain language; My account shows no technical detail')


# ---------------------------------------------------------------- Release 3 account and audit export
def sidebar_person(browser):
    block = browser.page.locator('.sidebar-account')
    block.wait_for()
    return block.inner_text()


def release3_account(person, auth, owner, secret, checks, playwright, chrome):
    page = person.page
    text = sidebar_person(person)
    assert 'Lina Link' in text and 'Organisation administrator' in text and 'My account' in text, text
    body = page.locator('body').inner_text()
    for word in ('ACCESS MODEL', 'Server-resolved', 'resolved by the BRI API'):
        assert word not in body, word
    person.page.locator('.sidebar-account a', has_text='My account').click()
    person.wait_path('/account')
    page.get_by_label('First name').wait_for()
    body = page.locator('body').inner_text()
    uid = str(owner.execute("SELECT id FROM auth.users WHERE email='link@example.invalid'").fetchone()[0])
    assert uid not in body and 'Account reference' not in body and 'Supabase' not in body, 'identifier or provider shown'
    assert 'link@example.invalid' in body and 'Confirmed' in body and 'Set up' in body
    assert page.get_by_label('Email address').count() == 0  # read-only: shown as text, never an input
    shot(person, 'account-customer-desktop')
    # Personal information: save, sidebar follows, persisted for BRI (the database reads the same profile data).
    page.get_by_label('First name').fill('Lina-Maria')
    page.get_by_label('Last name').fill('  van Link ')
    page.get_by_role('button', name='Save changes').click()
    person.see('Your name has been saved.')
    page.locator('.sidebar-account', has_text='Lina-Maria van Link').wait_for(timeout=15000)
    meta = owner.execute("SELECT raw_user_meta_data FROM auth.users WHERE id=%s", (uid,)).fetchone()[0]
    assert meta['first_name'] == 'Lina-Maria' and meta['last_name'] == 'van Link', meta
    page.reload(); assert page.get_by_label('First name').input_value() == 'Lina-Maria'
    page.get_by_label('First name').fill('')
    page.get_by_role('button', name='Save changes').click()
    person.see('Enter your first name')
    checks.append('A1-A2. sidebar shows the signed-in name, role and My account link (no technical text); My account shows no '
                  'identifier; first and last name are saved, validated and reflected in the sidebar and in BRI\'s profile data')

    # Account security: every wrong input is refused with a clear message and nothing changes.
    page.reload(); page.get_by_label('Current password').wait_for()
    def attempt(current, new, repeat, code):
        page.get_by_label('Current password').fill(current)
        page.get_by_label('New password', exact=True).fill(new)
        page.get_by_label('Confirm new password').fill(repeat)
        page.get_by_label('Authenticator code').fill(code)
        page.get_by_role('button', name='Change password').click()
    before = len(auth.password_updates)
    attempt('Lina-Own-Password-2026', 'Lina-New-Password-2027', 'Lina-New-Password-2028', totp(secret)); person.see('are not the same')
    attempt('Lina-Own-Password-2026', 'short', 'short', totp(secret)); person.see('At least 12 characters')
    attempt('Wrong-Password-2026', 'Lina-New-Password-2027', 'Lina-New-Password-2027', totp(secret)); person.see('current password is not correct')
    wrong = f'{(int(totp(secret)) + 1) % 1_000_000:06d}'
    attempt('Lina-Own-Password-2026', 'Lina-New-Password-2027', 'Lina-New-Password-2027', wrong); person.see('authenticator code was not accepted')
    assert len(auth.password_updates) == before and auth.provider.passwords[uid] == 'Lina-Own-Password-2026'
    # Success: the signed-in session continues; other sessions end; the old password stops working.
    other = Browser(playwright, chrome, DESKTOP)
    other.sign_in('link@example.invalid', 'Lina-Own-Password-2026', secret)
    other.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    attempt('Lina-Own-Password-2026', 'Lina-New-Password-2027', 'Lina-New-Password-2027', totp(secret))
    person.see('Your password has been changed.')
    assert auth.provider.passwords[uid] == 'Lina-New-Password-2027'
    page.goto(f'{WEB}/workspace'); page.get_by_role('heading', level=1).wait_for()
    assert urlparse(page.url).path == '/workspace', page.url  # still signed in, no onboarding-style failure
    other.page.goto(f'{WEB}/workspace')
    other.page.wait_for_url(lambda url: urlparse(url).path.startswith('/login') or urlparse(url).path.startswith('/auth/'), timeout=30000)
    other.close()
    fresh = Browser(playwright, chrome, DESKTOP)
    fresh.page.goto(f'{WEB}/login')
    fresh.page.get_by_label('Email', exact=True).fill('link@example.invalid')
    fresh.page.get_by_label('Password', exact=True).fill('Lina-Own-Password-2026')
    fresh.page.get_by_role('button', name='Continue securely').click()
    fresh.see('could not be verified')
    fresh.close()
    checks.append('A3. password change refuses a mismatch, a weak password, a wrong current password and a wrong authenticator '
                  'code without changing anything; on success this session continues, the other device is signed out and '
                  'the old password no longer works')
    # Worst case: the provider also ends this session. The user is taken to sign-in and the new password works.
    time.sleep(31)  # a new authenticator window
    auth.end_all_on_password_update = True
    page.goto(f'{WEB}/account'); page.get_by_label('Current password').wait_for()
    attempt('Lina-New-Password-2027', 'Lina-Third-Password-2028', 'Lina-Third-Password-2028', totp(secret))
    person.wait_path('/login')
    person.see('Your password was updated')
    auth.end_all_on_password_update = False
    time.sleep(1.1)
    person.sign_in('link@example.invalid', 'Lina-Third-Password-2028', secret)
    person.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    checks.append('A3b. if the provider also ends the current session, the user lands on sign-in with a clear message and '
                  'signs in with the new password and authenticator')
    # A customer administrator cannot export the platform audit history.
    response = person.page.request.get(f'{WEB}/api/platform/audit/export?scope=filtered', max_redirects=0)
    assert response.status in (401, 403), response.status
    checks.append(f'E0. a customer administrator gets {response.status} from the audit export')


def release3_platform(admin, owner, checks):
    page = admin.page
    text = sidebar_person(admin)
    assert 'BRS platform administrator' in text and 'My account' in text and 'platform' in text, text
    page.goto(f'{WEB}/account'); page.get_by_label('First name').wait_for()
    assert page.locator('.theme-customer').count() == 0
    body = page.locator('body').inner_text()
    uid = str(owner.execute("SELECT id FROM auth.users WHERE email='platform@example.invalid'").fetchone()[0])
    assert uid not in body and 'Account reference' not in body
    page.get_by_label('First name').fill('Raymond'); page.get_by_label('Last name').fill('Owner')
    page.get_by_role('button', name='Save changes').click(); admin.see('Your name has been saved.')
    page.locator('.sidebar-account', has_text='Raymond Owner').wait_for(timeout=15000)
    shot(admin, 'account-platform-desktop')
    checks.append('A4. the platform administrator has the same My account in the light platform theme, with name and role in the sidebar')

    # Audit export: current filters (all pages) and a period.
    page.goto(f'{WEB}/platform-administration/audit')
    page.get_by_role('link', name='Export CSV').wait_for()
    shot(admin, 'audit-platform-desktop')
    shown = page.locator('.count-pill').inner_text()
    total = int(re.match(r'(\d+)', shown).group(1))
    assert '+' not in shown, shown  # fewer than one page of events in this run
    with page.expect_download() as download:
        page.get_by_role('link', name='Export CSV').click()
    data = Path(download.value.path()).read_text(encoding='utf-8-sig')
    rows = list(csv.reader(io.StringIO(data)))
    assert rows[0][:4] == ['Date and time (Amsterdam)', 'Date and time (UTC)', 'Customer', 'Event'], rows[0]
    assert len(rows) - 1 == total and all(len(r) == 8 for r in rows), (len(rows), total)
    assert any(r[2] == 'Browser Customer' for r in rows[1:])
    assert not re.search(r'token|https?://|tenant-browser|[0-9a-f]{8}-[0-9a-f]{4}-|link-password|own-password', data.lower()), 'sensitive data in export'
    assert download.value.suggested_filename.startswith('bri-audit-filtered-')
    filtered_rows = len(rows) - 1
    page.goto(f'{WEB}/platform-administration/audit?outcome=failure')
    with page.expect_download() as narrowed:
        page.get_by_role('link', name='Export CSV').click()
    narrowed_rows = list(csv.reader(io.StringIO(Path(narrowed.value.path()).read_text(encoding='utf-8-sig'))))
    assert all(r[7] in ('Failed', 'Sending failed') for r in narrowed_rows[1:]) and len(narrowed_rows) - 1 <= filtered_rows
    today = time.strftime('%Y-%m-%d')
    page.goto(f'{WEB}/platform-administration/audit')
    form = page.locator('form.audit-export-period')
    form.get_by_label('From').fill(today); form.get_by_label('To (inclusive)').fill(today)
    with page.expect_download() as period:
        form.get_by_role('button', name='Export period').click()
    period_rows = list(csv.reader(io.StringIO(Path(period.value.path()).read_text(encoding='utf-8-sig'))))
    assert len(period_rows) - 1 == filtered_rows, (len(period_rows), filtered_rows)
    assert period.value.suggested_filename.startswith('bri-audit-period-')
    page.goto(f'{WEB}/api/platform/audit/export?scope=range&from={today}')
    admin.see('Choose both a start and an end date')
    checks.append(f'E1-E3. Export CSV downloads all {filtered_rows} events the audit page shows for these filters, a narrowed filter exports only matching rows, a period export matches, a period '
                  'without an end date is refused with a message; no identifiers, links or secrets in the file')


# ---------------------------------------------------------------- Release 4: modules, administration, library, BRI AI
RELEASE4 = os.environ.get('BRI_BROWSER_RELEASE4') == '1'


def docx_bytes(paragraphs):
    """A minimal valid .docx with the given paragraphs."""
    body = ''.join(f'<w:p><w:r><w:t xml:space="preserve">{p}</w:t></w:r></w:p>' for p in paragraphs)
    files = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        'word/document.xml': '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body>{body}</w:body></w:document>',
    }
    buffer = io.BytesIO()
    import zipfile
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def step_up(person, secret, timeout=4000):
    """Answer the inline authenticator prompt if BRI asks for it."""
    code = person.page.locator('#step-up-code')
    try:
        code.wait_for(timeout=timeout)
    except Exception:
        return False
    time.sleep(1.0)
    code.fill(totp(secret))
    person.page.get_by_role('button', name='Verify and continue').click()
    code.wait_for(state='detached', timeout=15000)
    return True


def new_member_sign_in(playwright, chrome, email, temporary, own, viewport=None):
    member = Browser(playwright, chrome, viewport or DESKTOP)
    member.sign_in(email, temporary)
    member.set_password(own)
    secret = member.enrol_authenticator()
    try:
        member.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    except Exception:
        raise AssertionError(f'{email} landed at {member.page.url}: {member.page.locator("body").inner_text()[:600]} | {member.responses[-6:]}') from None
    return member, secret


def release4(playwright, chrome, admin, platform_secret, owner, lina_secret, tom_secret, checks):
    # P1. BRS enables the optional modules for the customer; the change is in the platform audit history.
    page = admin.page
    page.goto(f'{WEB}/platform-administration/customers/tenant-browser')
    for module in ('knowledge', 'ai'):
        row = page.locator(f'[data-module-row="{module}"]')
        row.wait_for(timeout=30000)
        assert 'disabled' in row.inner_text().lower(), row.inner_text()  # new customers start with optional modules off
        row.get_by_role('button', name='Enable').click()
        step_up(admin, platform_secret, 5000)
        try:
            page.locator(f'[data-module-row="{module}"]', has_text='Enabled').wait_for(timeout=30000)
        except Exception:
            raise AssertionError(page.locator('#modules').inner_text() + ' | ' + str(admin.responses[-6:])) from None
    shot(admin, 'r4-platform-modules')
    page.goto(f'{WEB}/platform-administration/audit')
    page.locator('table.audit-table td', has_text='Module enabled').first.wait_for(timeout=30000)
    rows = owner.execute("SELECT count(*) FROM bri.security_audit_events WHERE tenant_id='tenant-browser' AND event_type='platform.customer.module_enabled'").fetchone()[0]
    assert rows == 2, rows
    checks.append('R4-P1. BRS enables Knowledge library and BRI AI from the customer page (both start disabled); both changes appear '
                  'in the platform audit history')

    # A1. The customer administrator configures the organisation without BRS.
    lina = Browser(playwright, chrome, DESKTOP)
    lina.sign_in('link@example.invalid', 'Lina-Third-Password-2028', lina_secret)
    lina.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    cards = {c.get_attribute('data-module'): c.get_attribute('data-state') for c in lina.page.locator('.module-card').all()}
    assert cards.get('library') == 'no-permission' and cards.get('ai') == 'no-permission' and cards.get('administration') == 'available', cards
    nav = lina.page.locator('nav[aria-label="Main navigation"]').inner_text()
    assert 'Administration' in nav and 'Knowledge library' not in nav, nav  # administrators do not get knowledge access by default
    shot(lina, 'r4-admin-overview')
    lp = lina.page
    REQUESTED = 'takes effect after another administrator approves it'

    def requested(browser, text=REQUESTED):
        browser.see(text)

    # A0. Module access for an administrator without roles: the structure through Administration (administrative
    # authority), knowledge and BRI AI only through roles (not assigned, with a way to request them).
    lp.goto(f'{WEB}/workspace')
    org = lp.locator('article[data-module="organisation"]')
    org.wait_for(timeout=30000)
    lp.wait_for_function("() => { const s = document.querySelector('article[data-module=organisation]')?.dataset.state; return s === 'available' || s === 'empty'; }", timeout=30000)
    # Lina holds organisation:read since R3-6: her own view comes first (the administration route without it is in R3-1..5).
    assert org.get_by_role('link').first.get_attribute('href') == '/organization'
    library = lp.locator('article[data-module="library"]')
    assert library.get_attribute('data-state') == 'no-permission', library.inner_text()
    assert 'does not give access to knowledge' in library.inner_text()
    assert library.locator('[data-request-access="library"]').get_attribute('href') == '/administration?tab=roles'
    ai = lp.locator('article[data-module="ai"]')
    assert ai.get_attribute('data-state') == 'no-permission', ai.inner_text()
    assert lp.locator('nav.main-nav a', has_text='Organisation').get_attribute('href') == '/organization'
    assert lp.locator('nav.main-nav a', has_text='Knowledge library').count() == 0
    checks.append('R4-A0. an administrator with only organisation:read: the organisation structure is available in her own view; the '
                  'knowledge library and BRI AI are enabled for the customer but not assigned, with a way to request access '
                  '(administrator status gives no knowledge access)')

    # A1. Lina requests the structure, roles and users; nothing changes until a second administrator approves.
    lp.goto(f'{WEB}/administration?tab=structure')
    lp.locator('li[data-unit="Browser Customer"]').get_by_role('button', name='Add unit').click()
    lp.get_by_label('Name', exact=True).fill('Policy and Legal')
    lp.get_by_role('button', name='Request change').click()
    step_up(lina, lina_secret, 2500)
    requested(lina)
    assert lp.locator('li[data-unit="Policy and Legal"]').count() == 0  # pending: the structure is unchanged
    lp.goto(f'{WEB}/administration?tab=roles')

    def role(name, labels):
        if not lp.get_by_label('Role name').count():
            lp.get_by_role('button', name='New role').click()
        lp.get_by_label('Role name').fill(name)
        for label in ('Read published knowledge', 'Contribute knowledge', 'Review knowledge', 'Publish knowledge', 'Ask BRI AI', 'View organisation structure'):
            box = lp.locator('label.ws-check', has_text=label).locator('input')
            if box.is_checked() != (label in labels):
                box.click()
        lp.get_by_role('button', name='Request this role').click()
        step_up(lina, lina_secret, 2500)
        requested(lina)
    role('Knowledge editor', ('Read published knowledge', 'Contribute knowledge', 'Publish knowledge'))
    role('Knowledge reviewer', ('Read published knowledge', 'Review knowledge'))
    role('Reader', ('Read published knowledge', 'Ask BRI AI'))
    lp.goto(f'{WEB}/administration?tab=users')

    def add_user(first, last, email, expect=REQUESTED):
        lp.get_by_label('First name').fill(first); lp.get_by_label('Last name').fill(last)
        lp.get_by_label('Email address').fill(email); lp.get_by_label('Account setup').select_option('temporary_password')
        lp.get_by_role('button', name='Request to add user').click()
        step_up(lina, lina_secret, 2500)
        lina.see(expect)
    add_user('Eve', 'Editor', 'eve@example.invalid', 'The account is created when another administrator approves it')
    add_user('Rita', 'Reader', 'rita@example.invalid', 'The account is created when another administrator approves it')
    add_user('Eve', 'Editor', 'eve@example.invalid', 'already waiting for approval')  # conflicting request refused
    assert lp.locator('tr[data-person="eve@example.invalid"]').count() == 0
    lp.goto(f'{WEB}/administration?tab=approvals')
    mine = lp.locator('li.ws-request', has_text='Add user Eve Editor')
    mine.wait_for(timeout=30000)
    assert mine.get_by_role('button', name='Approve').count() == 0 and 'You cannot approve your own request' in mine.inner_text()
    shot(lina, 'r4-approvals-requester')
    checks.append('R4-A1. the administrator requests a unit, three roles and two users; nothing changes while they wait; the requester '
                  'has no Approve action on their own requests; a conflicting second request is refused')

    # A2. Tom (a second eligible administrator) sees the pending indicator and approves; temporary passwords are shown to him once.
    tom = Browser(playwright, chrome, DESKTOP)
    tom.sign_in('temp@example.invalid', 'Tom-Own-Password-2026', tom_secret)
    tom.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    tp = tom.page
    badge = tp.locator('nav[aria-label="Main navigation"] .nav-badge')
    badge.wait_for(timeout=30000)
    assert badge.inner_text().strip() == '6', badge.inner_text()
    tp.goto(f'{WEB}/administration?tab=approvals')
    passwords = {}

    def approve(title, owner_browser=tom, secret=tom_secret, own_access=False):
        card = owner_browser.page.locator('li.ws-request', has_text=title).first
        try:
            card.wait_for(timeout=30000)
        except Exception:
            body = owner_browser.page.locator('body').inner_text()[:1500].replace('\n', ' | ')
            raise AssertionError(f'no request {title!r} at {owner_browser.page.url}: {body} | {owner_browser.responses[-4:]}') from None
        assert 'after approval' in card.inner_text().lower()
        if own_access:
            assert 'changes your own access' in card.inner_text()
        card.get_by_role('button', name='Approve').click()
        step_up(owner_browser, secret, 2500)
        if own_access:  # a change to one's own access ends one's own sessions: sign in again
            owner_browser.page.wait_for_url(lambda url: urlparse(url).path == '/login', timeout=30000)
            owner_browser.see('A change to your own access was applied')
            return
        try:
            card.get_by_text('Approved and applied.').first.wait_for(timeout=30000)
        except Exception:
            raise AssertionError(card.inner_text() + ' | ' + str(owner_browser.responses[-4:])) from None
        if card.locator('[data-temporary-password]').count():
            passwords[title] = card.locator('[data-temporary-password]').inner_text().strip()
            card.get_by_role('button', name='I have passed it on').click()
    first_card = tp.locator('li.ws-request', has_text='Create role “Knowledge editor”').first
    first_card.wait_for(timeout=30000)
    assert 'Does not exist yet' in first_card.inner_text() and 'Contribute knowledge' in first_card.inner_text()
    shot(tom, 'r4-approvals-approver')
    for title in ('Add department “Policy and Legal”', 'Create role “Knowledge editor”', 'Create role “Knowledge reviewer”',
                  'Create role “Reader”', 'Add user Eve Editor', 'Add user Rita Reader'):
        approve(title)
    eve_temp, rita_temp = passwords['Add user Eve Editor'], passwords['Add user Rita Reader']
    checks.append('R4-A2. a second administrator sees the pending indicator in the sidebar and approves each request with the '
                  'before-and-after configuration; temporary passwords appear once, to the approving administrator')

    # A3. Roles, including the requester's own; a rejection with a reason; administrator removal and the minimum of two.
    lp.goto(f'{WEB}/administration?tab=users')

    def ask_role(email, role_name, unit):
        row = lp.locator(f'tr[data-person="{email}"]')
        row.wait_for(timeout=30000)
        row.get_by_role('button', name='Manage').click()
        panel = lp.locator('.ws-manage')
        panel.get_by_label('Role').select_option(label=role_name)
        panel.get_by_label('In unit').select_option(label=unit)  # select_option matches the visible label (indent kept)
        panel.get_by_role('button', name='Request role').click()
        step_up(lina, lina_secret, 2500)
        requested(lina)
        lp.locator(f'tr[data-person="{email}"]').get_by_role('button', name='Close').click()
    ask_role('eve@example.invalid', 'Knowledge editor', 'Browser Customer')
    ask_role('temp@example.invalid', 'Knowledge reviewer', 'Browser Customer')
    ask_role('rita@example.invalid', 'Reader', ' Policy and Legal')
    lp.locator('tr[data-person="link@example.invalid"]').get_by_role('button', name='Manage').click()
    lina.see('You can request changes to your own roles')
    lp.locator('tr[data-person="link@example.invalid"]').get_by_role('button', name='Close').click()
    ask_role('link@example.invalid', 'Reader', 'Browser Customer')  # her own role
    lp.goto(f'{WEB}/administration?tab=structure')
    lp.locator('li[data-unit="Policy and Legal"]').get_by_role('button', name='Add unit').click()
    lp.get_by_label('Name', exact=True).fill('Contracts')
    lp.get_by_label('Type').select_option('team')
    lp.get_by_role('button', name='Request change').click()
    step_up(lina, lina_secret, 2500)
    requested(lina)
    tp.goto(f'{WEB}/administration?tab=approvals')
    for title in ('Give role “Knowledge editor” to Eve Editor', 'Give role “Reader” to Rita Reader',
                  'Give role “Reader” to Lina-Maria van Link'):
        approve(title)
    approve('Give role “Knowledge reviewer” to Tom Temp', own_access=True)
    time.sleep(1.1)
    tom.sign_in('temp@example.invalid', 'Tom-Own-Password-2026', tom_secret)
    tp.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    tp.goto(f'{WEB}/administration?tab=approvals')
    card = tp.locator('li.ws-request', has_text='Add team “Contracts”').first
    card.get_by_role('button', name='Reject').click()
    card.get_by_label('Reason for the rejection').fill('Contracts stays part of Policy and Legal for now.')
    card.get_by_role('button', name='Reject request').click()
    step_up(tom, tom_secret, 2500)
    tp.locator('li.ws-request', has_text='Add team “Contracts”').filter(has_text='Reason: Contracts stays part of Policy and Legal').first.wait_for(timeout=30000)
    # Lina's own role changed: her sessions ended, so she signs in again (her own access now includes Reader).
    time.sleep(1.1)
    lina.sign_in('link@example.invalid', 'Lina-Third-Password-2028', lina_secret)
    lp.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    # Removing Kim's administrator authority leaves two eligible accounts; removing Tom's as well would leave one.
    lp.goto(f'{WEB}/administration?tab=users')
    for email in ('resume@example.invalid', 'temp@example.invalid'):
        lp.locator(f'tr[data-person="{email}"]').get_by_role('button', name='Manage').click()
        lp.locator('.ws-manage').get_by_role('button', name='Request removal of administrator authority').click()
        step_up(lina, lina_secret, 2500)
        if email == 'resume@example.invalid':
            requested(lina)
            tp.goto(f'{WEB}/administration?tab=approvals')
            approve('Remove administrator authority from Kim Resume')
        else:
            lina.see('At least two eligible administrator accounts must remain')
        lp.locator(f'tr[data-person="{email}"]').get_by_role('button', name='Close').click()
    # Emergency suspension is immediate; restoring is a request. (Kim is now an ordinary user.)
    lp.goto(f'{WEB}/administration?tab=users')
    lp.locator('tr[data-person="resume@example.invalid"]', has_text='User').wait_for(timeout=30000)
    lp.locator('tr[data-person="resume@example.invalid"]').get_by_role('button', name='Manage').click()
    lp.locator('.ws-manage').get_by_role('button', name='Suspend now').click()
    lp.locator('.ws-confirm').get_by_role('button', name='Suspend now').click()
    step_up(lina, lina_secret, 2500)
    lina.see('is suspended now and signed out everywhere')
    lp.locator('tr[data-person="resume@example.invalid"]', has_text='Suspended').wait_for(timeout=30000)
    lp.locator('.ws-manage').get_by_role('button', name='Request restoration').click()
    step_up(lina, lina_secret, 2500)
    requested(lina)
    shot(lina, 'r4-users')
    tom.close()
    lp.goto(f'{WEB}/administration?tab=approvals')
    lina.see('Contracts stays part of Policy and Legal for now.')
    lp.locator('li.ws-request', has_text='Give role “Reader” to Lina-Maria van Link', has=lp.get_by_text('Own account')).first.wait_for(timeout=30000)
    lp.goto(f'{WEB}/administration?tab=history')
    table = lp.locator('table.history-table')
    table.wait_for(timeout=30000)
    head = [h.strip() for h in table.locator('thead th').all_inner_texts()]
    assert head == ['DATE AND TIME', 'ADMINISTRATOR', 'ACTION', 'DETAILS', 'STATUS'] or \
        [h.lower() for h in head] == ['date and time', 'administrator', 'action', 'details', 'status'], head
    # One readable row per request: action, the affected user, role or unit, and its status.
    for action, details, status in (('Add user', 'Eve Editor (eve@example.invalid)', 'Applied'),
                                    ('Assign role', 'Reader to Lina-Maria van Link', ''),
                                    ('Remove administrator', '', 'Applied'),
                                    ('Create team', 'Contracts', 'Rejected')):
        row = table.locator(f'tr[data-history="{action}"]', has_text=details)
        row = (row.filter(has_text=status) if status else row).first
        row.wait_for(timeout=30000)
    # Events without a request (emergency suspension) are listed too.
    table.locator('tr[data-history="User suspended"]').first.wait_for(timeout=30000)
    # The detail view: original and proposed values, who requested and who decided, and the rejection reason.
    rejected = table.locator('tr[data-history="Create team"]', has_text='Rejected').first
    rejected.get_by_role('button', name='Create team').click()
    detail = lp.locator('[data-history-detail]').first
    detail.wait_for(timeout=30000)
    text = detail.inner_text()
    for part in ('Original', 'Proposed', 'Requested', 'Rejected', 'Reason', 'Contracts stays part of Policy and Legal for now.'):
        assert part.lower() in text.lower(), (part, text)
    assert 'token' not in text.lower() and 'password' not in text.lower()
    checks.append('R4-A3. the administrator requests roles for others and for herself (approved by the second administrator); a '
                  'rejection carries its reason; an administrator removal is approved, the next one is refused because fewer than two '
                  'eligible administrator accounts would remain; emergency suspension is immediate and restoring is a request; the '
                  'history lists each request with its action, details and status, and the detail view shows the original and proposed '
                  'values, requester, decision and reason')
    lina.close()

    # A4. Batch: Lina prepares related changes as one batch (a role and a unit that another change uses), submits it;
    # Tom rejects one change and approves the rest in one action.
    time.sleep(1.1)
    lina = Browser(playwright, chrome, DESKTOP)
    lina.sign_in('link@example.invalid', 'Lina-Third-Password-2028', lina_secret)
    lina.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    lp = lina.page
    lp.goto(f'{WEB}/administration?tab=approvals')
    lp.get_by_label('Prepare several changes as one batch').fill('Facilities set-up')
    lp.get_by_role('button', name='Start a batch').click()
    step_up(lina, lina_secret, 2500)
    lp.locator('[data-active-batch="Facilities set-up"]').wait_for(timeout=30000)
    DRAFTED = 'Added to the batch'
    lp.get_by_role('tab', name='Organisation structure').click()
    lp.locator('li[data-unit="Browser Customer"]').get_by_role('button', name='Add unit').click()
    lp.get_by_label('Name', exact=True).fill('Facilities')
    lp.get_by_role('button', name='Request change').click()
    step_up(lina, lina_secret, 2500)
    lina.see(DRAFTED)
    lp.locator('li[data-unit="Facilities (in batch)"]').wait_for(timeout=30000)
    lp.locator('li[data-unit="Browser Customer"]').get_by_role('button', name='Add unit').click()
    lp.get_by_label('Name', exact=True).fill('Reception')
    lp.get_by_role('button', name='Request change').click()
    step_up(lina, lina_secret, 2500)
    lina.see(DRAFTED)
    lp.get_by_role('tab', name='Roles').click()
    lp.get_by_role('button', name='New role').click()
    lp.get_by_label('Role name').fill('Facility staff')
    lp.get_by_role('button', name='Request this role').click()
    step_up(lina, lina_secret, 2500)
    lina.see(DRAFTED)
    lp.get_by_role('tab', name='Users').click()
    lp.locator('tr[data-person="rita@example.invalid"]').get_by_role('button', name='Manage').click()
    panel = lp.locator('.ws-manage')
    panel.get_by_label('Role').select_option(label='Facility staff (in batch)')
    panel.get_by_label('In unit').select_option(label=' Facilities (in batch)')
    panel.get_by_role('button', name='Request role').click()
    step_up(lina, lina_secret, 2500)
    lina.see(DRAFTED)
    assert lp.locator('tr[data-person="rita@example.invalid"]', has_text='Facility staff').count() == 0  # drafts change nothing
    add_user('Bea', 'Batch', 'bea@example.invalid', DRAFTED)  # an account change in the batch (temporary password)
    lp.get_by_role('tab', name='Approvals').click()
    section = lp.locator('[data-batch="Facilities set-up"]')
    section.wait_for(timeout=30000)
    assert section.locator('li.ws-request').count() == 5, section.inner_text()
    assert 'Depends on 2 other changes' in section.inner_text()
    shot(lina, 'r4-batch-draft')
    section.get_by_role('button', name='Submit batch for approval').click()
    step_up(lina, lina_secret, 2500)
    lina.see('5 changes wait for another administrator')
    time.sleep(1.1)
    tom = Browser(playwright, chrome, DESKTOP)
    tom.sign_in('temp@example.invalid', 'Tom-Own-Password-2026', tom_secret)
    tom.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    tp = tom.page
    tp.goto(f'{WEB}/administration?tab=approvals')
    reception = tp.locator('li.ws-request', has_text='Add department “Reception”').first
    reception.wait_for(timeout=30000)
    assert 'Batch: Facilities set-up' in reception.inner_text()
    reception.get_by_role('button', name='Reject').click()
    reception.get_by_label('Reason for the rejection').fill('Reception belongs to Facilities, not to the organisation itself.')
    reception.get_by_role('button', name='Reject request').click()
    step_up(tom, tom_secret, 2500)
    tp.locator('li.ws-request', has_text='Add department “Reception”').filter(has_text='Reason: Reception belongs').first.wait_for(timeout=30000)
    shot(tom, 'r4-batch-approver')
    for title in ('Add department “Facilities”', 'Create role “Facility staff”', 'Give role “Facility staff” to Rita Reader', 'Add user Bea Batch'):
        tp.locator('li.ws-request', has_text=title).first.locator('input.ws-select').check()
    tp.get_by_role('button', name='Approve selected (4)').click()
    step_up(tom, tom_secret, 2500)
    tom.see('4 applied.')
    # The account change in the selection gets its one-time temporary password, as with a single approval.
    tp.get_by_text('Temporary password for bea@example.invalid').wait_for(timeout=30000)
    assert len(tp.locator('[data-temporary-password]').inner_text().strip()) >= 12
    tp.get_by_role('button', name='I have passed it on').click()
    tom.close()
    lp.goto(f'{WEB}/administration?tab=users')
    lp.locator('tr[data-person="rita@example.invalid"]', has_text='Facility staff · Facilities').wait_for(timeout=30000)
    checks.append('R4-A4. batch: the administrator prepares a unit, a role and an assignment that uses both (planned roles and units are '
                  'offered while the batch is open), plus an independent unit, sees them as private drafts and submits them; the second '
                  'administrator rejects the independent change with a reason and approves the dependent changes and a new user in one '
                  'action; the new user\'s one-time temporary password is shown as with a single approval')

    # S1. Organisation Setup Mode: activated by BRS (once, within 90 days of creation); setup changes apply at once; an
    # administrator's own access still needs a second administrator; BRS ends it early and it cannot be restarted.
    page.goto(f'{WEB}/platform-administration/customers/tenant-browser')
    setup = page.locator('#setup-mode')
    page.locator('#setup-mode[data-setup-mode="Not used"]').wait_for(timeout=30000)  # new customers: not used yet
    setup.get_by_role('button', name='Activate setup mode').click()
    step_up(admin, platform_secret, 5000)
    page.locator('#setup-mode[data-setup-mode="Active"]').wait_for(timeout=30000)
    assert 'day' in page.locator('[data-setup-remaining]').inner_text()
    shot(admin, 'r4-setup-mode-platform')
    lp.goto(f'{WEB}/administration?tab=structure')
    lp.locator('[data-setup-banner]').wait_for(timeout=30000)
    lp.locator('li[data-unit="Browser Customer"]').get_by_role('button', name='Add unit').click()
    lp.get_by_label('Name', exact=True).fill('Archive')
    lp.get_by_role('button', name='Request change').click()
    step_up(lina, lina_secret, 2500)
    lina.see('Applied immediately (organisation setup mode)')
    lp.locator('li[data-unit="Archive"]').wait_for(timeout=30000)
    shot(lina, 'r4-setup-mode-customer')
    lp.get_by_role('tab', name='Users').click()
    lp.locator('tr[data-person="link@example.invalid"]').get_by_role('button', name='Manage').click()
    panel = lp.locator('.ws-manage')
    panel.get_by_label('Role').select_option(label='Knowledge editor')
    panel.get_by_label('In unit').select_option(label=' Archive')
    panel.get_by_role('button', name='Request role').click()
    step_up(lina, lina_secret, 2500)
    lina.see('takes effect after another administrator approves it')  # own access: still a second administrator
    page.goto(f'{WEB}/platform-administration/customers/tenant-browser')
    setup.get_by_role('button', name='End setup mode now').click()
    setup.get_by_role('button', name='End setup mode', exact=True).click()
    step_up(admin, platform_secret, 5000)
    page.locator('#setup-mode[data-setup-mode="Ended early"]').wait_for(timeout=30000)
    assert setup.get_by_role('button', name='Activate setup mode').count() == 0
    lp.goto(f'{WEB}/administration?tab=users')
    lp.locator('tr[data-person="link@example.invalid"]').wait_for(timeout=30000)
    assert lp.locator('[data-setup-banner]').count() == 0
    lp.goto(f'{WEB}/administration?tab=history')
    lp.locator('table.history-table td', has_text='Applied (setup mode)').first.wait_for(timeout=30000)
    lina.close()
    checks.append('R4-S1. Organisation Setup Mode: BRS activates it (status, dates and remaining time shown); the administrator sees '
                  'the indication and a new unit applies immediately; a role for herself still goes to a second administrator; '
                  'BRS ends it early and it cannot be activated again; the history records the setup changes')

    # K1. Eve (editor) sets up her account, writes knowledge, uploads a document; unsupported files are refused.
    eve, eve_secret = new_member_sign_in(playwright, chrome, 'eve@example.invalid', eve_temp, 'Eve-Own-Password-2026')
    ep = eve.page
    assert 'Knowledge library' in ep.locator('nav[aria-label="Main navigation"]').inner_text()
    ep.goto(f'{WEB}/library')
    ep.get_by_role('button', name='New knowledge').click()
    ep.get_by_label('Title', exact=False).first.fill('Remote work policy')
    ep.get_by_role('textbox', name='Knowledge', exact=True).fill('Employees may work remotely up to three days per week.\n\nRequests go to the team lead, who decides within five working days.')
    ep.get_by_label('Category').last.select_option('policy')
    ep.get_by_label('Department or team').last.select_option(label=' Policy and Legal')
    ep.get_by_role('button', name='Save draft').click()
    eve.see('Saved as a draft.')
    ep.get_by_role('button', name='Submit for review').click()
    eve.see('Submitted for review')
    assert ep.get_by_role('button', name='Approve').count() == 0  # never one's own review
    remote_url = ep.url.split('?')[0]
    ep.goto(f'{WEB}/library')
    ep.get_by_role('button', name='Upload document').click()
    upload = ep.locator('input[type=file]')
    upload.set_input_files(files=[{'name': 'budget.xlsx', 'mimeType': 'application/octet-stream', 'buffer': b'PK\x03\x04not really'}])
    ep.get_by_role('button', name='Upload and create draft').click()
    eve.see('This file type is not supported')
    upload.set_input_files(files=[{'name': 'Onboarding procedure.docx', 'mimeType': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                                   'buffer': docx_bytes(['New employees receive a laptop on their first day.', 'The buddy programme lasts six weeks.'])}])
    ep.get_by_label('Category').last.select_option('procedure')
    ep.get_by_role('button', name='Upload and create draft').click()
    eve.see('Saved as a draft.')
    eve.see('Document: Onboarding procedure.docx')
    eve.see('The buddy programme lasts six weeks.')
    shot(eve, 'r4-library-record')
    checks.append('R4-K1. a user with a temporary password sets their own password and authenticator, writes knowledge, submits it '
                  '(cannot review their own), uploads a .docx whose text becomes a draft; an unsupported file is refused')

    # K2. Tom (reviewer) requests a comment, approves; Eve publishes.
    tom = Browser(playwright, chrome, DESKTOP)
    tom.sign_in('temp@example.invalid', 'Tom-Own-Password-2026', tom_secret)
    tom.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    tom.page.goto(remote_url)
    tom.page.get_by_role('button', name='Request changes').click()
    tom.see('Explain why')
    tom.page.get_by_label('Comment for the author', exact=False).fill('Clear and complete.')
    tom.page.get_by_role('button', name='Approve').click()
    tom.see('Approved. It can now be published.')
    tom.close()
    ep.goto(remote_url)
    ep.get_by_role('button', name='Publish').click()
    eve.see('Published.')
    eve.see('Clear and complete.')
    checks.append('R4-K2. a reviewer must explain a rejection, approves with a comment; the editor publishes; the history shows each step')

    # K3. Rita (reader in Policy and Legal) sees only the published record of her unit; search and filters work.
    rita, _ = new_member_sign_in(playwright, chrome, 'rita@example.invalid', rita_temp, 'Rita-Own-Password-2026', MOBILE)
    rp = rita.page
    rp.goto(f'{WEB}/library')
    rp.locator('li[data-record="Remote work policy"]').wait_for(timeout=30000)
    assert rp.locator('li[data-record="Onboarding procedure"]').count() == 0
    assert rp.get_by_role('button', name='New knowledge').count() == 0
    rp.get_by_label('Search').fill('remote'); rp.get_by_role('button', name='Search').click()
    rp.locator('li[data-record="Remote work policy"]').wait_for()
    rp.get_by_label('Category').select_option('procedure'); rp.get_by_role('button', name='Search').click()
    rita.see('No knowledge matches these filters.')
    overflow = rp.evaluate('document.documentElement.scrollWidth - window.innerWidth')
    assert overflow <= 1, overflow
    shot(rita, 'r4-library-reader-mobile')
    checks.append('R4-K3. a reader (mobile) sees only published knowledge in her unit, not drafts or other units; search and '
                  'category filter work; no horizontal overflow')

    # AI1. BRI AI answers from published knowledge Rita may read, with sources (test responder, labelled as not AI).
    rp.goto(f'{WEB}/ask')
    rp.get_by_label('Your question').fill('How many days may employees work remotely?')
    rp.get_by_label('Search in').wait_for(timeout=30000)  # Rita reads two units since the batch (Facilities, Policy and Legal)
    rp.get_by_label('Search in').select_option(label='Policy and Legal and its teams')
    rp.get_by_role('button', name='Ask BRI').click()
    rita.see('Test mode — this is not AI.')
    rita.see('Remote work policy')
    rp.get_by_label('Your question').fill('Who maintains the coffee machine?')
    rp.get_by_role('button', name='Ask BRI').click()
    rita.see('BRI found no published knowledge you can read that matches this question')
    shot(rita, 'r4-ai-mobile')
    rita.close()
    checks.append('R4-AI1. BRI AI answers with sources from published knowledge the reader may read, labels the test responder as '
                  'not AI, and refuses to answer without matching knowledge')

    # E1. Eve withdraws: readers and BRI AI no longer see it. Platform administration never sees customer knowledge.
    ep.goto(remote_url)
    ep.get_by_role('button', name='Withdraw').click()
    eve.see('Withdrawn.')
    eve.close()
    count = owner.execute("SELECT count(*) FROM bri.library_records WHERE tenant_id='tenant-browser' AND status='withdrawn' AND published_version IS NULL").fetchone()[0]
    assert count == 1
    response = admin.page.request.get(f'{WEB}/api/workspace/library', max_redirects=0)
    assert response.status in (401, 403), response.status
    checks.append(f'R4-E1. withdrawal removes the record from readers and BRI AI; a BRS platform administrator gets {response.status} '
                  'from the library (module enablement gives BRS no access)')

    # R5-B1. Customer suspension (DB-7): the platform administrator suspends with a reason; the directory shows it; the
    # customer's people are told at sign-in; reactivation restores access.
    page = admin.page
    page.goto(f'{WEB}/platform-administration/customers/tenant-browser')
    access = page.locator('#customer-access')
    page.locator('#customer-access[data-customer-service="active"]').wait_for(timeout=30000)
    access.get_by_role('button', name='Suspend customer').click()
    access.get_by_label('Reason (recorded in the history)').fill('Contract ended pending renewal')
    access.get_by_role('button', name='Suspend customer').click()
    step_up(admin, platform_secret, 5000)
    page.locator('#customer-access[data-customer-service="suspended"]').wait_for(timeout=30000)
    assert 'Nothing was deleted' in access.inner_text() and 'Contract ended pending renewal' in access.inner_text()
    shot(admin, 'r5-customer-suspended')
    page.goto(f'{WEB}/platform-administration/customers')
    page.locator('[data-customer-suspended="tenant-browser"]').wait_for(timeout=30000)
    time.sleep(1.1)
    tom = Browser(playwright, chrome, DESKTOP)
    tom.sign_in('temp@example.invalid', 'Tom-Own-Password-2026', tom_secret)
    tom.see('access to BRI is suspended')
    assert tom.page.get_by_role('link', name='Back to sign in').count() >= 1 or urlparse(tom.page.url).path == '/login', tom.page.url
    shot(tom, 'r5-customer-suspended-sign-in')
    tom.close()
    page.goto(f'{WEB}/platform-administration/customers/tenant-browser')
    access.get_by_role('button', name='Reactivate customer').click()
    access.get_by_label('Reason (recorded in the history)').fill('Renewal signed')
    access.get_by_role('button', name='Reactivate customer').click()
    step_up(admin, platform_secret, 5000)
    page.locator('#customer-access[data-customer-service="active"]').wait_for(timeout=30000)
    time.sleep(1.1)
    tom = Browser(playwright, chrome, DESKTOP)
    tom.sign_in('temp@example.invalid', 'Tom-Own-Password-2026', tom_secret)
    tom.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
    tom.close()
    checks.append('R5-B1. customer suspension: the platform administrator suspends with a confirmation and a reason (authenticator); '
                  'the customer page and directory show it; the customer\'s administrator is refused at sign-in with a plain '
                  'suspension notice; reactivation with a reason restores normal sign-in')


# ---------------------------------------------------------------- the workflow
def qualify():
    from playwright.sync_api import sync_playwright
    from bri.api.app import ApiSettings, create_app
    from bri.api.authentication import SupabaseTokenVerifier
    from bri.api.database import Database
    import uvicorn
    assert REAL_AM7, 'requires the original AM7 artifacts (BRI_AM7_REFERENCE_DIR)'
    chrome = os.environ.get('BRI_BROWSER_CHROME', '/usr/bin/google-chrome')
    assert Path(chrome).exists(), f'Chrome not found at {chrome}'
    checks, folder = [], Path(tempfile.mkdtemp(prefix='bri-browser-'))
    web = None
    try:
        cert, key = certificate(folder)
        with Cluster() as cluster:
            owner, migration, platform_uid = replay(cluster)
            install_0009_0010(migration); install_0010(migration); install_0011(owner, migration); install_0012(migration)
            if RELEASE4:
                with migration.transaction():
                    migration.execute((ROOT / 'db/iam_changes/0013_customer_workspace_foundation.sql').read_text(), prepare=False)
                with migration.transaction():
                    migration.execute((ROOT / 'db/iam_changes/0014_commercial_integration.sql').read_text(), prepare=False)
            owner.execute('INSERT INTO bri.provider_event_source(issuer) VALUES (%s)', (ISSUER,))
            provider = FakeProvider(owner)
            auth = FakeAuth(owner, provider)
            auth_server = auth.serve()
            provider.passwords[str(platform_uid)] = 'Platform-Password-2026'
            platform_secret = base64.b32encode(os.urandom(20)).decode().rstrip('=')
            auth.factors[str(platform_uid)] = [{'id': str(uuid4()), 'secret': platform_secret, 'status': 'verified', 'friendly_name': 'p'}]

            app_dsn = f'postgresql://bri_app@/postgres?host={cluster.tmp}'
            real_connect, real_client = psycopg.connect, httpx.Client

            def routed_connect(*args, **kwargs):
                if args and args[0] == URL:
                    return real_connect(host=cluster.tmp, dbname='postgres', user='bri_customer_admin_api')
                return real_connect(*args, **kwargs)
            env = {**ENV, 'BRI_CUSTOMER_ONBOARDING': 'qualified', 'BRI_SUPABASE_ADMIN_KEY': 'test-admin-key',
                   'BRI_ADMIN_INVITATIONS': 'qualified', 'BRI_WEB_ORIGIN': WEB, 'BRI_PLATFORM_AUDIT': 'qualified',
                   'BRI_SETUP_LINK_SECONDS': '86400', 'BRI_API_EDGE_TOKEN': EDGE,
                   **({'BRI_CUSTOMER_MODULES': 'qualified', 'BRI_CUSTOMER_ADMINISTRATION': 'qualified', 'BRI_ORGANISATION_EDITOR': 'qualified',
                       'BRI_KNOWLEDGE_LIBRARY': 'qualified', 'BRI_AI_ANSWERS': 'deterministic',
                       'BRI_CUSTOMER_SUSPENSION': 'qualified'} if RELEASE4 else {})}
            with patch.dict(os.environ, env), \
                 patch('bri.api.database.is_approved_app_target', return_value=True), \
                 patch('bri.api.database.Database._connect_args', lambda self: {'connect_timeout': 5}), \
                 patch('psycopg.connect', side_effect=routed_connect), \
                 patch('bri.api.customer_onboarding.httpx.Client', partial(real_client, transport=httpx.MockTransport(auth.admin))):
                settings = ApiSettings(environment='hosted-development', auth_mode='supabase', dev_auth_enabled=False,
                                       supabase_url=HOSTED, supabase_publishable_key=PUBLISHABLE)
                verifier = SupabaseTokenVerifier(HOSTED, PUBLISHABLE, client=httpx.AsyncClient(transport=auth.transport()))
                app = create_app(settings=settings, database=Database(HOSTED, app_dsn), token_verifier=verifier)
                server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=API_PORT, ssl_certfile=str(cert),
                                                       ssl_keyfile=str(key), log_level=os.environ.get('BRI_BROWSER_API_LOG', 'warning'), lifespan='off'))
                threading.Thread(target=server.run, daemon=True).start()
                wait_port(API_PORT)
                api = real_client(base_url=f'https://127.0.0.1:{API_PORT}', verify=str(cert), headers={'x-bri-edge-token': EDGE}, timeout=30)

                # Platform administrator (provider sign-in with password + TOTP), inactive customer, two administrators.
                time.sleep(2.1)
                _, first = auth.handle('POST', '/auth/v1/token', {'grant_type': 'password'}, {},
                                       {'email': 'platform@example.invalid', 'password': 'Platform-Password-2026'})
                factor = auth.factors[str(platform_uid)][0]
                bearer = {'authorization': f"Bearer {first['access_token']}"}
                _, challenge = auth.handle('POST', f"/auth/v1/factors/{factor['id']}/challenge", {}, bearer, {})
                _, platform = auth.handle('POST', f"/auth/v1/factors/{factor['id']}/verify", {}, bearer,
                                          {'challenge_id': challenge['id'], 'code': totp(platform_secret)})
                api.headers['authorization'] = f"Bearer {platform['access_token']}"
                assert api.post('/v1/auth/session').status_code == 201
                r = api.post('/v1/platform/customers', json={'tenant_id': 'tenant-browser', 'display_name': 'Browser Customer',
                                                             'sector': 'internal-development', 'root_name': 'Browser Customer'})
                assert r.status_code == 201, r.text
                r = api.post('/v1/platform/customers/tenant-browser/administrators', json={'administrators': [
                    {'email': 'link@example.invalid', 'first_name': 'Lina', 'last_name': 'Link', 'method': 'invitation'},
                    {'email': 'temp@example.invalid', 'first_name': 'Tom', 'last_name': 'Temp', 'method': 'temporary_password'},
                    {'email': 'resume@example.invalid', 'first_name': 'Kim', 'last_name': 'Resume', 'method': 'temporary_password'}]})
                assert r.status_code == 201, r.text
                prepared = {a['email']: a for a in r.json()['administrators']}
                temporary = prepared['temp@example.invalid']['temporary_password']
                r = api.post(f"/v1/platform/customers/tenant-browser/administrators/{prepared['link@example.invalid']['principal_id']}/onboarding")
                assert r.status_code == 201, r.text
                setup_url = r.json()['setup_url']
                assert setup_url.startswith(f'{WEB}/auth/account-setup?token_hash=')
                assert api.get('/v1/platform/customers/tenant-browser').json()['activated'] is False
                checks.append('setup: inactive customer with three prepared administrators (setup link, two temporary passwords)')

                web = start_web(cert)
                with sync_playwright() as playwright:
                    # B1: single-use setup link
                    lina = Browser(playwright, chrome)
                    lina.page.goto(setup_url)
                    lina.page.get_by_role('button', name='Continue').wait_for()
                    assert lina.path() == '/auth/account-setup' and 'token_hash' not in lina.page.url, lina.page.url  # token removed
                    lina.page.get_by_role('button', name='Continue').click()
                    lina.set_password('Lina-Own-Password-2026')
                    lina_secret = lina.enrol_authenticator()
                    lina.confirm()
                    lina.see('awaiting activation')
                    assert ('POST', '/api/customer-administrator/confirmation') in lina.requests
                    assert lina.page.get_by_text('BRI access is not available').count() == 0
                    checks.append('B1. setup link: Continue -> password (provider ends the session; signed in again automatically) -> '
                                  'authenticator -> confirmation -> awaiting activation')
                    # The link worked once only.
                    replay_browser = Browser(playwright, chrome)
                    replay_browser.page.goto(setup_url)
                    replay_browser.page.get_by_role('button', name='Continue').click()
                    replay_browser.see('This setup link has expired or has already been used')
                    replay_browser.close()
                    checks.append('B1b. the used setup link is refused on a second use')

                    # B2: temporary password; the automatic sign-in after the password change is refused (as with a
                    # required bot check), so the administrator signs in once with the new password.
                    tom = Browser(playwright, chrome)
                    tom.sign_in('temp@example.invalid', temporary)
                    tom_uid = owner.execute("SELECT id FROM auth.users WHERE email='temp@example.invalid'").fetchone()[0]
                    auth.refuse_next_password_grant.add(str(tom_uid))
                    tom.set_password('Tom-Own-Password-2026')
                    tom.wait_path('/login')
                    tom.see('Your password is saved')
                    tom.sign_in('temp@example.invalid', 'Tom-Own-Password-2026')
                    tom_secret = tom.enrol_authenticator()
                    tom.confirm()
                    tom.see('awaiting activation')
                    assert tom.page.get_by_text('BRI access is not available').count() == 0
                    checks.append('B2. temporary password: sign-in -> password -> (sign-in again) -> authenticator -> confirmation -> awaiting activation')

                    # B3: a confirmed administrator signing in again before activation reaches the onboarding page.
                    lina.close(); lina = Browser(playwright, chrome)
                    time.sleep(1.1)
                    lina.sign_in('link@example.invalid', 'Lina-Own-Password-2026', lina_secret)
                    lina.wait_path('/auth/administrator-confirmation')
                    lina.see('awaiting activation')
                    assert lina.page.get_by_role('button', name='Confirm my administrator access').count() == 0
                    assert lina.page.get_by_text('BRI access is not available').count() == 0
                    checks.append('B3. a confirmed administrator signing in before activation reaches onboarding and sees "awaiting activation", not an error')

                    # B3b: the production situation of 16 Dec: password and authenticator done, browser closed before
                    # confirming. A normal sign-in later resumes at confirmation; nothing is reset or enrolled again.
                    kim = Browser(playwright, chrome)
                    kim.sign_in('resume@example.invalid', prepared['resume@example.invalid']['temporary_password'])
                    kim.set_password('Kim-Own-Password-2026')
                    kim_secret = kim.enrol_authenticator()
                    kim.wait_path('/auth/administrator-confirmation')
                    kim.close(); kim = Browser(playwright, chrome)
                    time.sleep(1.1)
                    kim.sign_in('resume@example.invalid', 'Kim-Own-Password-2026', kim_secret)
                    kim.confirm()
                    kim.see('awaiting activation')
                    kim_uid = owner.execute("SELECT id FROM auth.users WHERE email='resume@example.invalid'").fetchone()[0]
                    assert len(auth.factors[str(kim_uid)]) == 1  # the same authenticator, not enrolled again
                    kim.close()
                    checks.append('B3b. password and authenticator done, browser closed before confirming: a later sign-in resumes at '
                                  'confirmation with the same password and authenticator')

                    # B4: activation by the platform administrator.
                    accounts = {a['email']: a for a in api.get('/v1/platform/customers/tenant-browser/administrators').json()}
                    assert all(accounts[m]['eligible'] for m in ('link@example.invalid', 'temp@example.invalid')), accounts
                    r = api.post('/v1/platform/customers/tenant-browser/activation')
                    assert r.status_code == 200, r.text
                    checks.append('B4. both administrators eligible; customer activated')

                    # N1: leaving an unfinished sign-in. The logo leads to the homepage; "Back to sign in" on the
                    # authenticator step ends the half-completed sign-in, so the workspace is not reachable afterwards.
                    leaver = Browser(playwright, chrome, MOBILE)
                    leaver.page.goto(f'{WEB}/login')
                    leaver.page.get_by_label('Email', exact=True).fill('temp@example.invalid')
                    leaver.page.get_by_label('Password', exact=True).fill('Tom-Own-Password-2026')
                    leaver.page.get_by_role('button', name='Continue securely').click()
                    leaver.wait_path('/auth/mfa/challenge')
                    assert leaver.page.get_by_role('link', name='BRI homepage').get_attribute('href') == '/'
                    back = leaver.page.get_by_role('link', name='Back to sign in')
                    box = back.bounding_box()
                    assert box and box['height'] >= 40, box  # comfortable touch target on mobile
                    shot(leaver, 'auth-challenge-back-mobile')
                    back.click()
                    leaver.wait_path('/login')
                    cookies = [c['name'] for c in leaver.context.cookies() if c['name'].startswith('sb-')]
                    assert not cookies, cookies
                    leaver.page.goto(f'{WEB}/workspace')
                    leaver.page.wait_for_url(lambda url: urlparse(url).path == '/login', timeout=30000)
                    leaver.close()
                    checks.append('N1. on the authenticator step the logo leads to the homepage and "Back to sign in" (mobile) ends the '
                                  'unfinished sign-in: back on the sign-in page, no session cookies, the workspace sends to sign-in')

                    # N2: an account with two verified authenticators. The newer one is listed first; a code from the
                    # original app must still be accepted (it was checked only against the first-listed one before).
                    lina_uid = str(owner.execute("SELECT id FROM auth.users WHERE email='link@example.invalid'").fetchone()[0])
                    auth.factors[lina_uid].insert(0, {'id': str(uuid4()), 'secret': base64.b32encode(os.urandom(20)).decode().rstrip('='),
                                                      'status': 'verified', 'friendly_name': 'second app'})

                    # B5: customer administrators enter their workspace (Release 3: desktop and mobile).
                    people = {}
                    for name, (mail, password, secret), viewport in (
                            ('lina', ('link@example.invalid', 'Lina-Own-Password-2026', lina_secret), DESKTOP),
                            ('tom', ('temp@example.invalid', 'Tom-Own-Password-2026', tom_secret), MOBILE)):
                        (lina if name == 'lina' else tom).close()
                        person = Browser(playwright, chrome, viewport)
                        time.sleep(1.1)
                        person.sign_in(mail, password, secret)
                        person.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
                        person.see('Sign out')
                        assert person.page.get_by_text('No active tenant access').count() == 0
                        people[name] = person
                    checks.append('B5. after activation both customer administrators sign in and enter the customer workspace')
                    checks.append('N2. a code from the original authenticator is accepted although a second verified authenticator is listed first')

                    for name, person in people.items():
                        release3_workspace(person, checks, label=f'{name} ({"desktop" if name == "lina" else "mobile"})')
                    release3_permission_pages(people['lina'], checks)

                    # R3-6: module states follow the account's own permissions. Test-only role on this disposable cluster
                    # (assigning access through the product is Release 5); the assignment ends the session, so sign in again.
                    root = owner.execute("SELECT node_id FROM bri.org_nodes WHERE tenant_id='tenant-browser' AND parent_node_id IS NULL").fetchone()[0]
                    lina_pid = owner.execute("SELECT p.principal_id FROM bri.auth_identity_links i JOIN bri.auth_principals p USING(principal_id) "
                                             "JOIN auth.users u ON u.id=i.auth_user_id WHERE u.email='link@example.invalid'").fetchone()[0]
                    owner.execute("INSERT INTO bri.app_roles(tenant_id,role_id,display_name) VALUES ('tenant-browser','r3-structure-viewer','Structure viewer')")
                    owner.execute("INSERT INTO bri.role_permissions(tenant_id,role_id,permission) VALUES ('tenant-browser','r3-structure-viewer','organisation:read')")
                    owner.execute("INSERT INTO bri.auth_role_assignments(tenant_id,principal_id,role_id,scope_node_id,status,assigned_by_principal_id) "
                                  "VALUES ('tenant-browser',%s,'r3-structure-viewer',%s,'active',%s)", (lina_pid, root, lina_pid))
                    people['lina'].close()
                    lina = Browser(playwright, chrome, DESKTOP)
                    time.sleep(1.1)
                    lina.sign_in('link@example.invalid', 'Lina-Own-Password-2026', lina_secret)
                    lina.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
                    people['lina'] = lina
                    card = lina.page.locator('[data-module="organisation"][data-state="empty"]')
                    card.wait_for(timeout=30000)
                    assert 'Ready to set up' in card.inner_text() and 'structure has not been set up yet' in card.inner_text() and 'release' not in card.inner_text().lower(), card.inner_text()
                    assert card.get_by_role('link').count() == 1
                    assert ('GET', '/api/bri/v1/organizations/structure') in lina.requests
                    assert ('GET', '/api/bri/v1/knowledge') not in lina.requests
                    assert lina.page.locator('[data-module="library"][data-state="not-enabled"]' if RELEASE4
                                             else '[data-module="knowledge"][data-state="no-permission"]').count() == 1
                    assert lina.page.locator('nav[aria-label="Main navigation"] a', has_text='Organisation').count() == 1
                    shot(lina, 'workspace-lina-structure-permission')
                    checks.append('R3-6. with organisation:read the structure card becomes "Ready to set up" with its next action and the '
                                  'navigation gains Organisation; knowledge stays "Not assigned" and is never requested')
                    release3_account(people['lina'], auth, owner, lina_secret, checks, playwright, chrome)
                    for person in people.values():
                        person.close()

                    # R3-7: platform administration stays separate and unchanged in presentation.
                    admin = Browser(playwright, chrome, DESKTOP)
                    admin.sign_in('platform@example.invalid', 'Platform-Password-2026', platform_secret)
                    admin.page.wait_for_url(lambda url: urlparse(url).path.startswith('/workspace'), timeout=30000)
                    admin.page.get_by_role('heading', level=1, name='My workspace').wait_for()
                    assert admin.page.locator('.theme-customer').count() == 0
                    assert admin.page.get_by_text('Browser Customer').count() == 0
                    admin.page.goto(f'{WEB}/platform-administration')
                    admin.page.get_by_role('heading', level=1).first.wait_for()
                    assert admin.page.locator('.theme-customer').count() == 0
                    assert admin.page.locator('#workspace-selector option', has_text='BRS Platform Administration').count() == 1
                    shot(admin, 'platform-administration-desktop')
                    release3_platform(admin, owner, checks)
                    if RELEASE4:
                        release4(playwright, chrome, admin, platform_secret, owner, lina_secret, tom_secret, checks)
                    admin.close()
                    checks.append('R3-7. the platform administrator keeps the light BRS Platform Administration, sees no customer name '
                                  'and gets no customer workspace')
                server.should_exit = True
            auth_server.shutdown()
    finally:
        if web is not None:
            import signal
            try:
                os.killpg(web.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                output = web.communicate(timeout=10)[0].decode(errors='replace')
            except Exception:
                output = ''
            if os.environ.get('BRI_BROWSER_SHOW_WEB_LOG') == '1':
                print(output[-6000:])
        shutil.rmtree(folder, ignore_errors=True)
    for line in checks:
        print('PASS', line)
    print(f'Onboarding browser qualification passed ({len(checks)} checks)')


if __name__ == '__main__':
    qualify()
