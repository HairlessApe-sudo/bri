#!/usr/bin/env python3
"""Start the fixed local BRI candidate; never provisions or migrates anything."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit, urlunsplit

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from bri.api.database import is_approved_app_target

NODE = Path.home() / '.hermes/tools/node-26.12.1-linux-x64/bin/node'
NATIVE_ENV = Path('/mnt/c/Users/black/Documents/BRS/BRI/.env.local')
WEB_ENV = Path('/home/black/.local/share/bri-demo-01/web/.env.local')


def make_environments(base, web, ca):
    api = base.get('SUPABASE_URL', '')
    raw = base.get('DATABASE_URL', '')
    key = web.get('NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY', '')
    if (not is_approved_app_target(api, raw)
            or web.get('NEXT_PUBLIC_SUPABASE_URL', '').rstrip('/') != api.rstrip('/')
            or not isinstance(key, str) or not key.startswith('sb_publishable_')
            or not Path(ca).is_file()):
        raise ValueError('Approved local application configuration is unavailable')
    parsed = urlsplit(raw)
    clean = {k: os.environ[k] for k in ('HOME', 'USER', 'PATH', 'LANG', 'TMPDIR') if k in os.environ}
    backend = dict(clean, PYTHONPATH='.:src', BRI_ENVIRONMENT='hosted-development',
                   BRI_AUTH_MODE='supabase', BRI_DEV_AUTH_ENABLED='false',
                   SUPABASE_URL=api, SUPABASE_PUBLISHABLE_KEY=key,
                   DATABASE_URL=urlunsplit(parsed._replace(query='sslmode=verify-full')),
                   PGSSLROOTCERT=str(ca))
    frontend = dict(clean, NEXT_TELEMETRY_DISABLED='1', BRI_UI_AUTH_MODE='supabase',
                    BRI_API_ORIGIN='http://127.0.0.1:8001', BRI_WEB_ORIGIN='http://localhost:3103',
                    NEXT_PUBLIC_SUPABASE_URL=api, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=key)
    return backend, frontend


def command(mode):
    if mode == 'frontend':
        return [str(NODE), str(ROOT/'web/node_modules/next/dist/bin/next'),
                'dev', '--hostname', '127.0.0.1', '--port', '3103']
    if mode == 'backend':
        return [sys.executable, '-B', '-m', 'uvicorn', 'deploy.backend:app',
                '--host', '127.0.0.1', '--port', '8001', '--no-access-log',
                '--no-proxy-headers', '--no-server-header']
    raise ValueError('Unknown local runtime mode')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('check', 'frontend', 'backend'))
    args = parser.parse_args()
    if any(os.getenv(k) for k in ('SSLKEYLOGFILE', 'LD_PRELOAD', 'LD_AUDIT')):
        raise ValueError('Unsafe process instrumentation is enabled')
    backend, frontend = make_environments(
        dotenv_values(NATIVE_ENV, interpolate=False), dotenv_values(WEB_ENV, interpolate=False),
        ROOT/'deploy/supabase-root-2021.crt')
    if not NODE.is_file() or not (ROOT/'web/node_modules/next/dist/bin/next').is_file():
        raise ValueError('Pinned local Node dependencies are unavailable')
    if args.mode == 'check':
        print('Configuration valid: fixed native project, restricted role, verify-full TLS; workflows remain OFF.')
        print('Browser: http://localhost:3103; backend: http://127.0.0.1:8001')
        return
    argv = command(args.mode)
    os.chdir(ROOT/'web' if args.mode == 'frontend' else ROOT)
    os.execve(argv[0], argv, frontend if args.mode == 'frontend' else backend)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError):
        print('Local runtime stopped: configuration/dependencies unavailable; no credentials displayed.', file=sys.stderr)
        sys.exit(1)
