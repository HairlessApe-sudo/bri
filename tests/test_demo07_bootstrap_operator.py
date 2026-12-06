import unittest
from unittest.mock import patch

class BootstrapOperatorTests(unittest.TestCase):
    def test_tls_logging_refused_before_any_credential_read(self):
        from scripts.demo07 import bootstrap
        with patch.dict('os.environ',{'SSLKEYLOGFILE':'/forbidden'},clear=True),patch.object(bootstrap,'environment') as load:
            self.assertEqual(bootstrap.main(['inspect']),2)
            load.assert_not_called()
    def test_package_has_two_exact_hashed_fragments(self):
        from scripts.demo07 import bootstrap
        manifest=bootstrap.package()
        self.assertEqual(len(manifest['files']),2)
        self.assertEqual(len(manifest['sha256']),64)
        self.assertEqual(manifest['project'],'bwqdyibvuecgthtatrtv')
    def test_execute_needs_explicit_account_installation_and_approval(self):
        from scripts.demo07 import bootstrap
        with patch.object(bootstrap,'environment') as load:
            with self.assertRaises(SystemExit):bootstrap.main(['execute'])
            load.assert_not_called()

if __name__=='__main__':unittest.main()
