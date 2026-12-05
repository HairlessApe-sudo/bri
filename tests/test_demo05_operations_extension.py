import json
from pathlib import Path
import unittest
from scripts.demo05.operations.rollout import ROOT, build_plan

class ExtensionGeneration(unittest.TestCase):
    def test_exact_deterministic_predecessor_and_explicit_extension(self):
        from scripts.demo05.operations.hosted_compatibility import generate
        sql, ext = generate()
        self.assertEqual(sql,(ROOT/'scripts/demo05/migrations/0049_0_hosted_ingestion_compatibility.sql').read_text())
        self.assertEqual(ext,json.loads((ROOT/'scripts/demo05/hosted-extension.json').read_text()))
        self.assertEqual([r['version'] for r in ext['append']],['0049_0_hosted_ingestion_compatibility','0049_hosted_ingestion_boundary'])
        self.assertEqual(sql.count('CREATE OR REPLACE FUNCTION'),1)
        self.assertNotIn('GRANT ',sql)
        self.assertNotIn('CREATE ROLE',sql)
        m = json.loads((ROOT/'architecture/demo04-migration-manifest.json').read_text())
        full = [{'version':r['version'],'checksum':r['sha256']} for r in m['baseline']+m['prerequisites']+m['lane']]
        self.assertEqual(len(build_plan(m,full,ext)['after']),47)
        self.assertEqual(len(build_plan(m,full,ext)['pending']),2)

class ClientVersion(unittest.TestCase):
    def test_backup_17_target_stops_16_client_before_dump_or_files(self):
        import subprocess
        from unittest.mock import patch
        from scripts.demo05.operations.recovery import backup
        responses = [subprocess.CompletedProcess([],0,json.dumps(dict(database='postgres',user='postgres',server_version_num=170006)).encode(),b''),
                     subprocess.CompletedProcess([],0,b'pg_dump (PostgreSQL) 16.2\n',b'')]
        with patch('scripts.demo05.operations.recovery.service_environment',return_value={}), \
             patch('scripts.demo05.operations.recovery.subprocess.run',side_effect=responses), \
             patch('scripts.demo05.operations.recovery.write_packet',side_effect=AssertionError('output created')), \
             patch('scripts.demo05.operations.recovery.run_private',side_effect=AssertionError('dump reached')):
            with self.assertRaisesRegex(ValueError,'Matching PostgreSQL'):
                backup(Path('/not-read'),'fixture',Path('/not-created'),Path('/fixture-bin'))

    @unittest.skipUnless(__import__('os').getenv('BRI_TEST_PG_BIN'),'requires existing client for version refusal')
    def test_17_archive_refuses_16_restore_before_initdb(self):
        import os,tempfile
        from hashlib import sha256
        from unittest.mock import patch
        from scripts.demo04.owner_appointment import write_packet
        from scripts.demo05.operations.recovery import rehearse, APPLICATION_ARCHIVE_SCOPE
        from scripts.demo05.operations.rollout import PROJECT
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)/'backup'
            raw = b'fixture archive never restored'
            metadata = dict(project_ref=PROJECT,server_major=17,archive_scope=APPLICATION_ARCHIVE_SCOPE,external_dependencies=[],dump_sha256=sha256(raw).hexdigest(),roles=[],ledger=[])
            write_packet(directory,{'backup.dump':raw.decode(),'backup.json':json.dumps(metadata)})
            with patch('scripts.demo05.operations.recovery.run_private',side_effect=AssertionError('initdb/restore reached')):
                with self.assertRaisesRegex(ValueError,'Matching PostgreSQL'):
                    rehearse(directory,Path(os.environ['BRI_TEST_PG_BIN']))

    def test_dump_major_must_match_target_before_output_or_dump(self):
        from scripts.demo05.operations.recovery import validate_backup_versions
        self.assertEqual(validate_backup_versions(170006,'pg_dump (PostgreSQL) 17.6'),17)
        self.assertEqual(validate_backup_versions(160002,'pg_dump (PostgreSQL) 16.2'),16)
        for server,client in [(170006,'pg_dump (PostgreSQL) 16.2'),(160002,'pg_dump (PostgreSQL) 17.6'),(170006,'not a client')]:
            with self.assertRaises(ValueError):
                validate_backup_versions(server,client)
