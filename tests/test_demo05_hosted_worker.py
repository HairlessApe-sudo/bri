"""Bounded credential-free CSV subprocess and default-off hosted contracts."""
import unittest
from unittest.mock import patch


class ParserTests(unittest.TestCase):
    def test_worker_parent_fence_rejects_replaced_supervisor(self):
        import json, os, subprocess, sys
        from pathlib import Path
        path=Path(__file__).resolve().parents[1]/'scripts/demo05/worker.py'
        code="import json,runpy,sys; print(json.dumps({'accepted':runpy.run_path(sys.argv[1])['_fence_parent']()}))"
        result=subprocess.run([sys.executable,'-c',code,str(path)],
            env={'BRI_DEMO05_PARENT_PID':str(os.getpid()+1000000)},capture_output=True,text=True,timeout=5)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),{'accepted':False})

    def test_worker_environment_drops_app_credentials_and_pins_parent(self):
        import os
        from bri.hosted_ingestion.runtime import worker_environment
        env={'BRI_DEMO05_HOSTED_INGESTION_ENABLED':'true','BRI_DEMO05_HOSTED_WORKER_ENABLED':'true',
             'BRI_DEMO05_VOLUME_APPROVED':'true','BRI_DEMO05_VOLUME_ROOT':'/synthetic',
             'RAILWAY_VOLUME_MOUNT_PATH':'/synthetic','DATABASE_URL':'must-not-inherit',
             'SUPABASE_PUBLISHABLE_KEY':'must-not-inherit','PRIVATE_CANARY':'must-not-inherit'}
        for fmt in ('CSV','XLSX'):
            env[f'BRI_DEMO05_{fmt}_WORKER_DATABASE_URL']=f'postgresql://bri_{fmt.lower()}_worker:synthetic@db.bwqdyibvuecgthtatrtv.supabase.co:5432/postgres?sslmode=verify-full'
        with patch.dict('os.environ',env,clear=True),patch('bri.hosted_ingestion.runtime._volume'):
            child=worker_environment()
        for key in ('DATABASE_URL','SUPABASE_PUBLISHABLE_KEY','PRIVATE_CANARY'):
            self.assertNotIn(key,child)
        self.assertEqual(child.get('BRI_DEMO05_PARENT_PID'),str(os.getpid()))

    def test_csv_child_dies_when_controller_is_killed(self):
        import ctypes, os, signal, subprocess, sys, time
        from pathlib import Path
        path=Path(__file__).resolve().parents[1]/'src/bri/hosted_ingestion/_csv_child.py'
        libc=ctypes.CDLL(None,use_errno=True)
        self.assertEqual(libc.prctl(36,1,0,0,0),0)  # temporary child-subreaper, reap own test orphan
        code="import os,subprocess,sys,time; p=subprocess.Popen([sys.executable,'-I',sys.argv[1],str(os.getpid())],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); print(p.pid,flush=True); time.sleep(20)"
        controller=subprocess.Popen([sys.executable,'-c',code,str(path)],stdout=subprocess.PIPE,text=True)
        child_pid=None
        try:
            child_pid=int(controller.stdout.readline())
            time.sleep(0.2)
            self.assertTrue(Path('/proc',str(child_pid)).exists())
            controller.kill()
            controller.wait()
            deadline=time.monotonic()+3
            reaped=False
            while time.monotonic()<deadline:
                pid,status=os.waitpid(child_pid,os.WNOHANG)
                if pid==child_pid:
                    self.assertTrue(os.WIFSIGNALED(status))
                    self.assertEqual(os.WTERMSIG(status),signal.SIGKILL)
                    reaped=True
                    break
                time.sleep(0.01)
            self.assertTrue(reaped,'CSV parser survived controller loss')
        finally:
            if controller.poll() is None:
                controller.kill(); controller.wait()
            controller.stdout.close()
            if child_pid and Path('/proc',str(child_pid)).exists():
                os.kill(child_pid,signal.SIGKILL)
                try: os.waitpid(child_pid,0)
                except ChildProcessError: pass
            libc.prctl(36,0,0,0,0)

    def test_csv_child_rejects_lost_parent_before_reading_input(self):
        import os, subprocess, sys
        from pathlib import Path
        path=Path(__file__).resolve().parents[1]/'src/bri/hosted_ingestion/_csv_child.py'
        child=subprocess.Popen([sys.executable,'-I',str(path),str(os.getpid()+1000000)],
            stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={'LANG':'C.UTF-8'})
        try:
            self.assertNotEqual(child.wait(timeout=2),0)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            child.stdin.close()

    def test_backend_hosted_flag_requires_explicit_volume_approval(self):
        import os, subprocess, sys
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([sys.executable,'-c','import deploy.backend'],
            env={'PATH':os.environ.get('PATH',''),'PYTHONPATH':str(root/'src')+':'+str(root),
                 'BRI_DEMO05_HOSTED_INGESTION_ENABLED':'true'},cwd=root,
            capture_output=True,text=True,timeout=10)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('operator approval',result.stderr)

    def test_worker_supervisor_bounds_restarts_and_stops_service(self):
        import os, sys, time
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from bri.hosted_ingestion.supervisor import run_with_worker
        class Server:
            should_exit=False
            def run(self):
                deadline=time.monotonic()+15
                while not self.should_exit and time.monotonic()<deadline:
                    time.sleep(0.01)
        with TemporaryDirectory() as directory:
            count=Path(directory)/'attempts'
            code="import pathlib,sys; p=pathlib.Path(sys.argv[1]); p.open('a').write('attempt\\n'); raise SystemExit(1)"
            server=Server()
            with self.assertRaises(RuntimeError):
                run_with_worker(server,[sys.executable,'-c',code,str(count)],{'LANG':'C.UTF-8'})
            self.assertTrue(server.should_exit)
            self.assertEqual(count.read_text().splitlines(),['attempt']*3)

    def test_worker_entrypoint_is_default_off_without_reading_credentials(self):
        import os, subprocess, sys
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([sys.executable,str(root/'scripts/demo05/worker.py'),'--once'],
            env={'PATH':os.environ.get('PATH',''),'PYTHONPATH':str(root/'src')},
            capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,3,result.stderr)
        self.assertEqual(result.stdout.strip(),'{"status": "disabled"}')

    def test_csv_child_uses_accepted_parser(self):
        from bri.hosted_ingestion.parser import parse_csv
        from bri.ingestion.csv_intake import extract_bounded_csv
        raw=b'field\nfictional\n'
        import subprocess
        with patch('bri.hosted_ingestion.parser.subprocess.Popen',wraps=subprocess.Popen) as launched:
            self.assertEqual(parse_csv(raw),extract_bounded_csv(raw))
        self.assertIn('-S',launched.call_args.args[0])
        self.assertEqual(launched.call_args.kwargs['env'],{'LANG':'C.UTF-8'})

    def test_csv_invalid_child_input_is_stable_failure(self):
        from bri.hosted_ingestion.parser import parse_csv
        from bri.ingestion.csv_intake import CsvIntakeError, IntakeReason
        with self.assertRaises(CsvIntakeError) as caught:
            parse_csv(b'bad,bad\n')
        self.assertEqual(caught.exception.reason,IntakeReason.INVALID_HEADERS)

    def test_hosted_factory_is_default_off(self):
        from bri.hosted_ingestion.app import create_app
        self.assertEqual(create_app().routes,[])

    def test_disabled_runtime_does_not_read_credentials_or_construct_volume(self):
        from bri.hosted_ingestion.runtime import from_environment
        with patch.dict('os.environ',{},clear=True):
            self.assertEqual(from_environment().routes,[])
