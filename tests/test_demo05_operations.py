import copy
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class RolloutTests(unittest.TestCase):
    def test_exact_pins_order_prefix_and_drift(self):
        from scripts.demo05.operations.rollout import build_plan
        manifest = json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text())
        ledger = [{'version': r['version'], 'checksum': r['sha256']} for r in manifest['baseline']]
        plan = build_plan(manifest, ledger)
        self.assertEqual(len(plan['pending']), 12)
        self.assertEqual(plan['pending'][0], '0048_demo04_ingestion_compatibility')
        self.assertEqual(plan['pending'][1], '0030_governed_csv_intake')
        self.assertFalse(any(v.startswith('0041') for v in plan['pending']))
        for bad in (ledger + [{'version':'0049_unknown','checksum':'a'*64}], ledger[1:], ledger + [{'version':manifest['lane'][1]['version'],'checksum':manifest['lane'][1]['sha256']}]):
            with self.assertRaises(ValueError):
                build_plan(manifest, bad)
        changed = copy.deepcopy(manifest)
        changed['lane'][0]['sha256'] = 'a'*64
        with self.assertRaises(ValueError):
            build_plan(changed, ledger)

class ExecutionTests(unittest.TestCase):
    def test_owner_schema_consent_binds_backup_and_exact_sql(self):
        from scripts.demo05.operations.cli import rollout_approval
        plan = {'plan_sha256':'a'*64}
        binding = {'backup':{'dump_sha256':'b'*64},'recovery':{'isolated_restore':True}}
        first = rollout_approval(plan,binding,'original SQL')
        self.assertNotEqual(first,rollout_approval(plan,binding,'changed SQL'))
        other = copy.deepcopy(binding)
        other['backup']['dump_sha256'] = 'c'*64
        self.assertNotEqual(first,rollout_approval(plan,other,'original SQL'))

    def test_service_rejects_tls_key_logging_before_connection(self):
        from scripts.demo05.operations.execution import service_environment
        from unittest.mock import patch
        with patch.dict('os.environ',{'SSLKEYLOGFILE':'/must-not-open'}):
            with self.assertRaisesRegex(ValueError,'TLS'):
                service_environment(Path('/must-not-read'),'owner')

    def test_target_is_exact_before_any_connection(self):
        from scripts.demo05.operations.execution import validate_service
        direct = dict(host='db.bwqdyibvuecgthtatrtv.supabase.co',port='5432',dbname='postgres',user='postgres',sslmode='verify-full',sslrootcert='/private/ca')
        self.assertEqual(validate_service(direct), direct)
        migration = dict(direct,user='bri_migrator')
        self.assertEqual(validate_service(migration,role='bri_migrator'),migration)
        with self.assertRaises(ValueError):
            validate_service(direct,role='bri_migrator')
        with self.assertRaises(ValueError):
            validate_service(migration)
        for field, value in [('host','evil.pooler.supabase.com'),('port','6543'),('sslmode','require'),('user','bri_app'),('dbname','other'),('passfile','relative-passfile')]:
            with self.assertRaises(ValueError):
                validate_service(dict(direct, **{field:value}))
        with self.assertRaises(ValueError):
            validate_service(dict(direct, options='-c search_path=evil'))

    def test_sql_is_bound_per_file_atomic_and_gates_appointment(self):
        from scripts.demo05.operations.execution import rollout_sql
        from scripts.demo05.operations.rollout import build_plan
        m = json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text())
        ledger = [{'version':r['version'],'checksum':r['sha256']} for r in m['baseline']]
        plan = build_plan(m, ledger)
        sql = rollout_sql(plan)
        self.assertEqual(sql.count('COMMIT;'), 12)
        self.assertEqual(sql.count('INSERT INTO bri.schema_migrations'),12)
        self.assertIn("c.operation='appoint'",sql)
        self.assertIn('rolcanlogin',sql)
        self.assertIn('LOCK TABLE bri.schema_migrations',sql)
        self.assertIn("session_user <> 'bri_migrator'",sql)
        self.assertNotIn('SET LOCAL ROLE',sql)
        self.assertLess(sql.index('am7_prefix_matches'),sql.index('-- migration 0030'))
        self.assertNotIn('0041_',sql)
        self.assertIn('postflight',sql)
        # DEMO-09 0008: each migration transaction re-applies the governance gate patch
        # between the migration text and its ledger row (same transaction, before COMMIT).
        self.assertEqual(sql.count('-- governance gate patch (0008)'), 12)
        gate = (ROOT/'db/iam_changes/0008_governance_gate_patch.sql').read_text()
        self.assertIn(gate, (ROOT/'db/iam_changes/0008_administrator_suspension_recovery.sql').read_text())
        for version in ('0030', '0036', '0037'):
            start = sql.index('-- migration ' + version)
            patch, ledger, commit = (sql.index('-- governance gate patch (0008)', start),
                                     sql.index('INSERT INTO bri.schema_migrations', start), sql.index('COMMIT;', start))
            self.assertLess(patch, ledger); self.assertLess(ledger, commit)

class ExtensionTests(unittest.TestCase):
    def test_explicit_extension_does_not_bless_future_rows(self):
        from scripts.demo05.operations.rollout import build_plan, MANIFEST_SHA256
        m = json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text())
        full = [{'version':r['version'],'checksum':r['sha256']} for r in m['baseline']+m['prerequisites']+m['lane']]
        row = dict(version='0049_transport',path='scripts/demo05/candidate.sql',sha256='a'*64,source='repository')
        ext = dict(base_manifest_sha256=MANIFEST_SHA256,append=[row])
        self.assertEqual(build_plan(m,full,ext)['pending'],['0049_transport'])
        self.assertEqual(build_plan(m,full+[dict(version=row['version'],checksum=row['sha256'])],ext)['pending'],[])
        with self.assertRaises(ValueError):
            build_plan(m,full+[dict(version='0050_unknown',checksum='b'*64)],ext)

class CLITests(unittest.TestCase):
    def test_plan_cli_no_credentials_and_apply_refuses_without_approval(self):
        import subprocess,sys,tempfile
        m = json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text())
        with tempfile.TemporaryDirectory() as td:
            ledger = Path(td)/'ledger.json'
            ledger.write_text(json.dumps([{'version':r['version'],'checksum':r['sha256']} for r in m['baseline']]))
            cmd = [sys.executable,'-B',str(ROOT/'scripts/demo05/operations.py')]
            result = subprocess.run(cmd+['plan','--ledger',str(ledger),'--reference-root','/home/black/.local/share/bri-dev-02-am8'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(len(json.loads(result.stdout)['pending']),12)
            denied = subprocess.run(cmd+['apply'],capture_output=True,text=True)
            self.assertNotEqual(denied.returncode,0)

if __name__ == '__main__':
    unittest.main()
