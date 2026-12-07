import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('demo08_local', ROOT/'scripts/demo08/local_runtime.py')

class LocalRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert SPEC is not None and SPEC.loader is not None
        cls.module = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(cls.module)

    def settings(self):
        return {'DATABASE_URL':'postgresql://bri_app.bwqdyibvuecgthtatrtv:fixture@aws-1-eu-west-1.pooler.supabase.com:5432/postgres', 'SUPABASE_URL':'https://bwqdyibvuecgthtatrtv.supabase.co'}, {'NEXT_PUBLIC_SUPABASE_URL':'https://bwqdyibvuecgthtatrtv.supabase.co','NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY':'sb_publishable_fixture'}

    def test_exact_native_settings_and_no_privileged_browser_configuration(self):
        base, web = self.settings()
        base['SUPABASE_SECRET_KEY']='never-copy'
        with patch.dict(os.environ, {'INHERITED_SECRET':'never-copy','BRI_UI_GOVERNED_WORKFLOWS':'qualified'}, clear=True):
            backend, frontend = self.module.make_environments(base, web, ROOT/'deploy/supabase-root-2021.crt')
        self.assertIn('sslmode=verify-full', backend['DATABASE_URL'])
        self.assertEqual(backend['BRI_AUTH_MODE'],'supabase')
        self.assertEqual(backend['BRI_DEV_AUTH_ENABLED'],'false')
        self.assertEqual(frontend['BRI_WEB_ORIGIN'],'http://localhost:3103')
        self.assertEqual(frontend['BRI_API_ORIGIN'],'http://127.0.0.1:8001')
        self.assertNotIn('DATABASE_URL',frontend)
        self.assertNotIn('SUPABASE_SECRET_KEY',frontend)
        for env in (backend,frontend):
            self.assertNotIn('INHERITED_SECRET',env)
            self.assertNotIn('BRI_UI_GOVERNED_WORKFLOWS',env)

    def test_other_project_owner_role_transport_and_browser_secret_are_rejected(self):
        for key,value in [('DATABASE_URL','postgresql://postgres:fixture@aws-1-eu-west-1.pooler.supabase.com:5432/postgres'),('SUPABASE_URL','https://other.supabase.co'),('DATABASE_URL','postgresql://bri_app.bwqdyibvuecgthtatrtv:fixture@untrusted.test:5432/postgres')]:
            base,web=self.settings();base[key]=value
            with self.assertRaises(ValueError):self.module.make_environments(base,web,ROOT/'deploy/supabase-root-2021.crt')
        base,web=self.settings();web['NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY']='sb_secret_not_public'
        with self.assertRaises(ValueError):self.module.make_environments(base,web,ROOT/'deploy/supabase-root-2021.crt')

    def test_launcher_preserves_exact_loopback_hostname_and_absolute_argv0(self):
        frontend=self.module.command('frontend')
        backend=self.module.command('backend')
        self.assertEqual(frontend[frontend.index('--hostname')+1],'127.0.0.1')
        self.assertEqual(backend[backend.index('--host')+1],'127.0.0.1')
        self.assertEqual(frontend[0],str(self.module.NODE))
        self.assertTrue(Path(backend[0]).is_absolute())
        self.assertIn('--no-proxy-headers',backend)
        self.assertNotIn('0.0.0.0',frontend+backend)

if __name__=='__main__':unittest.main()
