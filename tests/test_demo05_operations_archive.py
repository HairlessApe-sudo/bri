"""Application-only backup scope and exact prepared-tool environment boundaries."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

class ToolEnvironment(unittest.TestCase):
    def test_only_exact_prepared17_library_path_is_accepted(self):
        from scripts.demo05.operations.execution import pg_environment, PG17_BIN, PG17_LIB
        env = pg_environment(PG17_BIN,{'PATH':'/usr/bin'})
        self.assertEqual(env['LD_LIBRARY_PATH'],str(PG17_LIB))
        self.assertEqual(pg_environment(PG17_BIN,{'LD_LIBRARY_PATH':str(PG17_LIB)})['LD_LIBRARY_PATH'],str(PG17_LIB))
        for extra in ({'LD_LIBRARY_PATH':'/unreviewed'}, {'LD_LIBRARY_PATH':str(PG17_LIB)+':/unreviewed'}, {'LD_PRELOAD':'/unreviewed.so'}, {'LD_AUDIT':'/unreviewed.so'}):
            with self.assertRaises(ValueError):
                pg_environment(PG17_BIN,extra)
        with self.assertRaises(ValueError):
            pg_environment(Path('/other/bin'),{'LD_LIBRARY_PATH':str(PG17_LIB)})
        from scripts.demo05.operations.execution import run_private
        with patch('scripts.demo05.operations.execution.subprocess.run',side_effect=AssertionError('unreviewed loader reached subprocess')):
            with self.assertRaises(ValueError):
                run_private([str(PG17_BIN/'pg_dump'),'--version'],{'LD_PRELOAD':'/unreviewed.so'})

class ArchiveScope(unittest.TestCase):
    def test_backup_flags_and_metadata_are_application_only(self):
        import subprocess,tempfile
        from scripts.demo05.operations.recovery import backup, APPLICATION_ARCHIVE_SCOPE
        from scripts.demo05.operations.execution import PG17_BIN, PG17_LIB
        before = dict(database='postgres',user='postgres',server_version_num=170012,ledger=[],roles=[],appointment=None,external_dependencies=[])
        responses = [subprocess.CompletedProcess([],0,json.dumps(before).encode(),b''),
                     subprocess.CompletedProcess([],0,b'pg_dump (PostgreSQL) 17.12\n',b''),
                     subprocess.CompletedProcess([],0,json.dumps(before).encode(),b'')]
        with __import__('tempfile').TemporaryDirectory() as td:
            out = Path(td)/'backup'
            with patch('scripts.demo05.operations.recovery.service_environment',return_value={}), \
                 patch('scripts.demo05.operations.recovery.subprocess.run',side_effect=responses) as reads, \
                 patch('scripts.demo05.operations.recovery.run_private') as dump:
                result = backup(Path('/not-read'),'fixture',out,PG17_BIN)
            argv,env = dump.call_args.args
            self.assertIn('--schema=bri',argv)
            self.assertIn('--strict-names',argv)
            self.assertEqual(env['LD_LIBRARY_PATH'],str(PG17_LIB))
            self.assertTrue(all(c.kwargs['env']['LD_LIBRARY_PATH']==str(PG17_LIB) for c in reads.call_args_list))
            self.assertEqual(result['archive_scope'],APPLICATION_ARCHIVE_SCOPE)
            self.assertEqual(result['external_dependencies'],[])
            self.assertEqual(json.loads((out/'backup.json').read_text())['archive_scope'],APPLICATION_ARCHIVE_SCOPE)

    def test_scope_and_dependency_closure_bind_backup_to_recovery(self):
        from scripts.demo05.operations.recovery import validate_archive_scope, APPLICATION_ARCHIVE_SCOPE
        backup = dict(archive_scope=APPLICATION_ARCHIVE_SCOPE,external_dependencies=[],dump_sha256='a'*64)
        receipt = dict(archive_scope=APPLICATION_ARCHIVE_SCOPE,external_dependencies=[],backup_sha256='a'*64)
        validate_archive_scope(backup,receipt)
        for side in ('backup','receipt'):
            for change in ({'archive_scope':{'schemas':['bri','auth']}},{'external_dependencies':[{'schema':'auth'}]}):
                b,r = copy.deepcopy(backup),copy.deepcopy(receipt)
                (b if side=='backup' else r).update(change)
                with self.assertRaises(ValueError):
                    validate_archive_scope(b,r)
        with self.assertRaises(ValueError):
            validate_archive_scope(backup,dict(receipt,backup_sha256='b'*64))

if __name__ == '__main__':
    unittest.main()
