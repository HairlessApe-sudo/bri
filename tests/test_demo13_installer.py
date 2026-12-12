"""DEMO-13 hosted installer: exact qualified order, pinned digests, no credentials in output."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from scripts.demo13 import customer_admin_install as inst  # noqa: E402


class Installer(unittest.TestCase):
    def test_core_order_is_the_binding_replay_order(self):
        source = (ROOT / 'tests/demo09_customer_lifecycle_pg.py').read_text()
        body = source[source.index('install(owner, migration, artifacts())'):source.index('return owner, migration, platform_uid')]
        replayed = re.findall(r"folder / '([0-9a-z_]+\.sql)'", body)
        self.assertEqual(replayed, [name for name, _ in inst.CORE])

    def test_0009_separate_and_not_in_core(self):
        self.assertFalse(any(name.startswith('0009') for name, _ in inst.CORE))
        self.assertEqual([n for n, _ in inst.INSIGHT], ['0009_platform_customer_insight.sql', '0009_platform_customer_insight_readback.sql'])

    def test_package_digests_stable_and_iam_manifest_accepted(self):
        out = subprocess.run([sys.executable, str(ROOT / 'scripts/demo13/customer_admin_install.py'), 'package'],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn(inst.ACCEPTED_IAM_MANIFEST, out)
        from scripts.demo08.customer_iam_install import artifacts, manifest
        self.assertEqual(manifest(artifacts())['sha256'], inst.ACCEPTED_IAM_MANIFEST)
        self.assertEqual(inst.manifest(inst.CORE)['sha256'], inst.manifest(inst.CORE)['sha256'])
        self.assertNotEqual(inst.manifest(inst.CORE)['sha256'], inst.manifest(inst.INSIGHT)['sha256'])

    def test_wrong_digest_refused_before_any_connection(self):
        r = subprocess.run([sys.executable, str(ROOT / 'scripts/demo13/customer_admin_install.py'), 'install', '--service-file', '/nonexistent',
                            '--owner-service', 'x', '--migrator-service', 'y', '--approve-install', '0' * 64],
                           capture_output=True, text=True, env={'PATH': '/usr/bin:/bin'})
        self.assertEqual(r.returncode, 2)
        self.assertIn('approval digest does not match', r.stdout)


if __name__ == '__main__':
    unittest.main()


class ServiceMechanism(unittest.TestCase):
    def test_uses_validated_private_service_not_env_local(self):
        src = (ROOT / 'scripts/demo13/customer_admin_install.py').read_text()
        self.assertIn('service_environment(Path(service_file), service, role)', src)
        self.assertNotIn('.env.local\')', src)
        self.assertNotIn('environment()', src)
