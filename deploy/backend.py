"""Persistent hosted entrypoint; share the pre-import hosted guard."""
import os
from urllib.parse import parse_qs, urlsplit

# Validate transport before the adapter imports application/environment code.
if os.environ.get("DATABASE_URL"):
    try:
        modes = parse_qs(urlsplit(os.environ["DATABASE_URL"]).query, keep_blank_values=True).get("sslmode", [])
    except ValueError:
        modes = []
    if modes != ["verify-full"]:
        raise RuntimeError("hosted DATABASE_URL requires sslmode=verify-full")

from api.index import app as native_app
import logging
from bri.api import db_diagnostics

logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(name)s %(message)s')
db_diagnostics.startup_report(os.environ.get('SUPABASE_URL', ''), os.environ.get('DATABASE_URL', ''))
from bri.api.server import resolve_server_bind
import uvicorn

app = native_app
if os.environ.get('BRI_DEMO05_HOSTED_INGESTION_ENABLED') == 'true':
    from bri.hosted_ingestion.runtime import from_environment
    ingestion_app = from_environment()
    governed_csv_reads = os.environ.get('BRI_DEMO05_GOVERNED_CSV_READ_ENABLED') == 'true'

    class HostedAssembly:
        async def __call__(self, scope, receive, send):
            path = scope.get('path', '')
            import re
            intake = scope['type'] == 'http' and (
                any(path == prefix or path.startswith(prefix + '/') for prefix in (
                    '/v1/sources/csv', '/v1/intake/xlsx', '/v1/knowledge-administration',
                    '/v1/knowledge-metadata', '/v1/knowledge/proposals/csv', '/v1/knowledge/proposals/xlsx'))
                or (governed_csv_reads and scope.get('method') == 'GET' and (
                    path in ('/v1/knowledge', '/v1/knowledge/search') or re.fullmatch(
                        r'/v1/(?:knowledge|sources)/csv:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', path))))
            # Keep accepted native sessions/legacy workflow; explicit CSV-only
            # reads are A13, not A15 inventory, A18 merging or XLSX publication.
            await (ingestion_app if intake else native_app)(scope, receive, send)

    app = HostedAssembly()


# The edge gate is also enforced inside the native app; repeat it at the outermost
# layer so assembled routes (held ingestion) can never bypass it.
_EDGE_TOKEN = os.environ.get('BRI_API_EDGE_TOKEN', '')
if _EDGE_TOKEN:
    import hmac
    _inner = app

    class EdgeGate:
        async def __call__(self, scope, receive, send):
            if scope['type'] == 'http' and scope.get('path') not in ('/live', '/ready'):
                supplied = dict(scope.get('headers') or []).get(b'x-bri-edge-token', b'')
                if not hmac.compare_digest(supplied, _EDGE_TOKEN.encode()):
                    await send({'type': 'http.response.start', 'status': 404,
                                'headers': [(b'content-type', b'application/json'), (b'cache-control', b'no-store')]})
                    await send({'type': 'http.response.body', 'body': b'{"detail":"Not Found"}'})
                    return
            await _inner(scope, receive, send)

    app = EdgeGate()


def main() -> None:
    host, port = resolve_server_bind(os.environ)
    if (os.environ.get('BRI_DEMO05_HOSTED_INGESTION_ENABLED') == 'true'
            and os.environ.get('BRI_DEMO05_HOSTED_WORKER_ENABLED') == 'true'):
        from bri.hosted_ingestion.runtime import worker_environment
        from bri.hosted_ingestion.supervisor import run_with_worker
        from pathlib import Path
        import sys
        server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, workers=1, access_log=False,
                                               proxy_headers=False, server_header=False))
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / 'scripts/demo05/worker.py')]
        run_with_worker(server, command, worker_environment())
    else:
        uvicorn.run(app, host=host, port=port, workers=1, access_log=False,
                    proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
