"""Offline persistent-backend packaging acceptance; no provider credentials."""
import json
import os
import subprocess
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RailwayPackagingTests(unittest.TestCase):
    def test_persistent_start_reuses_guarded_adapter(self):
        entry = (ROOT / 'deploy/backend.py').read_text()
        self.assertIn('from api.index import app', entry)
        self.assertIn('resolve_server_bind', entry)
        self.assertIn('proxy_headers=False', entry)
        self.assertNotIn('load_dotenv', entry)
        self.assertNotIn('migrate', entry)
        self.assertNotIn('seed', entry)

    def test_configured_hosted_database_requires_full_tls_verification(self):
        for query in ('', '?sslmode=require', '?sslmode=verify-full&sslmode=require'):
            env = {'PATH': os.environ.get('PATH', ''),
                   'DATABASE_URL': 'postgresql://bri_app:unused@invalid/postgres' + query}
            result = subprocess.run([sys.executable, '-m', 'deploy.backend'], cwd=ROOT,
                                    env=env, capture_output=True, text=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('hosted DATABASE_URL requires sslmode=verify-full', result.stderr)

    def test_railway_requires_readiness_not_liveness(self):
        config = json.loads((ROOT / 'railway.json').read_text())
        self.assertEqual(config['build']['builder'], 'DOCKERFILE')
        self.assertEqual(config['deploy']['healthcheckPath'], '/ready')
        self.assertNotIn('preDeployCommand', config['deploy'])
        self.assertEqual(config['deploy']['numReplicas'], 1)

    def test_container_is_nonroot_and_copy_is_allowlisted(self):
        docker = (ROOT / 'Dockerfile').read_text()
        self.assertIn('USER 10001:10001', docker)
        self.assertNotIn('COPY . ', docker)
        self.assertIn('"deploy.backend"', docker)
        ignore = (ROOT / '.dockerignore').read_text()
        self.assertTrue(ignore.startswith('**\n'))
        self.assertNotIn('!.env', ignore)

    def test_exact_approved_remote_supabase_root_is_process_scoped(self):
        import hashlib
        import ssl
        certificate = ROOT / 'deploy/supabase-root-2021.crt'
        self.assertTrue(certificate.is_file())
        der = ssl.PEM_cert_to_DER_cert(certificate.read_text())
        self.assertEqual(hashlib.sha256(der).hexdigest(),
                         '807025ad50d4ed219d2c9c7d299c004f824eb00cf7f65afef607d07b72e6cafa')
        docker = (ROOT / 'Dockerfile').read_text()
        self.assertIn('PGSSLROOTCERT=/app/deploy/supabase-root-2021.crt', docker)
        self.assertIn('COPY deploy/supabase-root-2021.crt', docker)
        self.assertNotIn('update-ca-certificates', docker)

    def test_railway_frontend_is_separate_from_services_experiment(self):
        config = json.loads((ROOT / 'web/vercel.railway.json').read_text())
        self.assertEqual(config['framework'], 'nextjs')
        self.assertNotIn('services', config)
        self.assertNotIn('bindings', config)
        self.assertNotIn('env', config)


if __name__ == '__main__':
    unittest.main()
