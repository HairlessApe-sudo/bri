"""Opt-in reproduction of hosted readiness failure categories on a disposable TLS
PostgreSQL. Uses the deployed code path (Database.healthcheck) with synthetic
credentials and the image's pinned Supabase root CA.

  PYTHONPATH=.:src:tests python -m tests.demo09_readiness_repro_pg
"""
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from bri.api import db_diagnostics
from bri.api.database import Database, DatabaseUnavailable
from tests.demo09_customer_lifecycle_pg import Cluster, ROOT

CA = ROOT / 'deploy/supabase-root-2021.crt'


def main():
    logging.basicConfig(level=logging.WARNING, format='%(message)s')
    with Cluster() as cluster:
        tls = Path(cluster.tmp) / 'tls'
        tls.mkdir()
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', '/CN=localhost', '-keyout', tls / 'server.key', '-out', tls / 'server.crt'],
                       check=True, capture_output=True)
        os.chmod(tls / 'server.key', 0o600)
        if os.geteuid() == 0:
            subprocess.run(['chown', '-R', 'postgres', str(tls)], check=True)
        port = 55432
        hba = cluster.data / 'pg_hba.conf'
        hba.write_text('local all all trust\nhostssl all all 127.0.0.1/32 scram-sha-256\n')
        if os.geteuid() == 0:
            subprocess.run(['chown', 'postgres', str(hba)], check=True)
        cluster._run('pg_ctl', '-D', str(cluster.data), '-l', f'{cluster.tmp}/log', '-m', 'fast', '-w', '-o',
                     f"-k {cluster.tmp} -c listen_addresses=127.0.0.1 -p {port} -c ssl=on "
                     f"-c ssl_cert_file={tls / 'server.crt'} -c ssl_key_file={tls / 'server.key'}", 'restart')
        import psycopg
        admin = psycopg.connect(host=cluster.tmp, port=port, dbname='postgres', user='postgres', autocommit=True)
        admin.execute("SET password_encryption='scram-sha-256'")
        admin.execute("CREATE ROLE bri_app LOGIN PASSWORD 'right-password'")
        results = {}
        for label, url, cafile in (
            ('server not signed by Supabase CA', f'postgresql://bri_app:right-password@localhost:{port}/postgres?sslmode=verify-full', CA),
            ('wrong password (CA matches server)', f'postgresql://bri_app:wrong-password@localhost:{port}/postgres?sslmode=verify-full', tls / 'server.crt'),
            ('root certificate missing', f'postgresql://bri_app:right-password@localhost:{port}/postgres?sslmode=verify-full', Path('/nonexistent.crt')),
            ('healthy', f'postgresql://bri_app:right-password@localhost:{port}/postgres?sslmode=verify-full', tls / 'server.crt'),
        ):
            db_diagnostics._LAST.clear()
            with patch.dict(os.environ, {'PGSSLROOTCERT': str(cafile)}), \
                 patch('bri.api.database.is_approved_app_target', return_value=True):
                try:
                    Database('https://bwqdyibvuecgthtatrtv.supabase.co', url, connect_timeout=3).healthcheck()
                    results[label] = 'ready'
                except DatabaseUnavailable as exc:
                    results[label] = 'unavailable: ' + db_diagnostics.categorise(exc)[0]
            print(f'{label:40s} -> {results[label]}')
        assert results['server not signed by Supabase CA'] == 'unavailable: tls_certificate_verification', results
        assert results['wrong password (CA matches server)'] == 'unavailable: password_authentication_failed', results
        assert results['root certificate missing'] == 'unavailable: tls_root_certificate_missing', results
        assert results['healthy'] == 'ready', results
        print('PASS readiness reproduction: each failure category is identified; healthy TLS connection is ready')


if __name__ == '__main__':
    main()
