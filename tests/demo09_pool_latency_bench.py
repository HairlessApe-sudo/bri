"""Opt-in lab benchmark: per-request database checks with and without the pool.

Disposable cluster with TLS + SCRAM password auth, reached through a local TCP
relay that adds a fixed one-way delay (default 15 ms, i.e. ~30 ms RTT, roughly
NL -> AWS eu-west-1). Measures the two checks every protected request performs
(principal resolution + live session), sequentially, as the API does.
Lab evidence of mechanism, not a production measurement.
Run: PYTHONPATH=.:src:tests python -m tests.demo09_pool_latency_bench [one_way_ms]
"""
import asyncio
import os
import secrets
import socket
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

from tests.demo09_customer_lifecycle_pg import ISSUER, Cluster, replay
from tests.demo09_pool_pg import seed


def relay(target_port, delay):
    loop = asyncio.new_event_loop()
    sock = socket.socket(); sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]; sock.listen()

    async def pipe(reader, writer):
        try:
            while data := await reader.read(65536):
                await asyncio.sleep(delay)
                writer.write(data); await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()

    async def handle(reader, writer):
        upstream_reader, upstream_writer = await asyncio.open_connection('127.0.0.1', target_port)
        await asyncio.gather(pipe(reader, upstream_writer), pipe(upstream_reader, writer))

    async def serve():
        server = await asyncio.start_server(handle, sock=sock)
        async with server:
            await server.serve_forever()
    threading.Thread(target=lambda: loop.run_until_complete(serve()), daemon=True).start()
    return port


def main():
    from bri.api.database import Database
    one_way = float(sys.argv[1]) / 1000 if len(sys.argv) > 1 else 0.015
    with Cluster() as cluster:
        owner, _, _ = replay(cluster)
        users = seed(owner)
        password = secrets.token_urlsafe(24)
        owner.execute("SET password_encryption='scram-sha-256'")
        owner.execute(f"ALTER ROLE bri_app PASSWORD '{password}'")
        cert, key = f'{cluster.tmp}/server.crt', f'{cluster.tmp}/server.key'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=localhost',
                        '-keyout', key, '-out', cert], check=True, capture_output=True)
        if cluster.as_root:
            subprocess.run(['chown', 'postgres', cert, key], check=True)
        os.chmod(key, 0o600)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0)); pg_port = s.getsockname()[1]
        hba = Path(cluster.data) / 'pg_hba.conf'
        hba.write_text('local all all trust\nhostssl all all 127.0.0.1/32 scram-sha-256\n')
        for setting in (f"listen_addresses='127.0.0.1'", f"port={pg_port}", "ssl=on", f"ssl_cert_file='{cert}'", f"ssl_key_file='{key}'"):
            owner.execute(f'ALTER SYSTEM SET {setting}')
        owner.close()
        cluster._run('pg_ctl', '-D', str(cluster.data), '-l', f'{cluster.tmp}/log', '-o', f"-k {cluster.tmp}", '-w', 'restart')
        port = relay(pg_port, one_way)
        dsn = f'postgresql://bri_app:{password}@127.0.0.1:{port}/postgres?sslmode=require'
        uid, sid = users['tenant-pool-a']
        results = {}
        for mode in ('direct', 'pooled'):
            env = {'BRI_DB_POOL': 'qualified' if mode == 'pooled' else ''}
            with patch.dict(os.environ, env), patch('bri.api.database.is_approved_app_target', return_value=True), \
                 patch('bri.api.database.Database._connect_args', lambda self: {'connect_timeout': 10, 'sslmode': 'require'}):
                db = Database('https://bwqdyibvuecgthtatrtv.supabase.co', dsn)
                db.auth_session_is_active(uid, sid)  # warm (pool fill / first handshake)
                samples = []
                for _ in range(15):
                    start = time.perf_counter()
                    assert db.resolve_authenticated_principal(uid, ISSUER, uid) is not None
                    assert db.auth_session_is_active(uid, sid) is True
                    samples.append((time.perf_counter() - start) * 1000)
                db.close_pool()
            results[mode] = samples
        print(f'one-way delay {one_way*1000:.0f} ms (~{2*one_way*1000:.0f} ms RTT), TLS + SCRAM, 15 requests each')
        for mode, samples in results.items():
            print(f'{mode:7s} principal+session per request: median {statistics.median(samples):6.1f} ms, '
                  f'p90 {sorted(samples)[13]:6.1f} ms, min {min(samples):6.1f} ms')
        print(f'saving per protected request: {statistics.median(results["direct"]) - statistics.median(results["pooled"]):.0f} ms')


if __name__ == '__main__':
    main()
