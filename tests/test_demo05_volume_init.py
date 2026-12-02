import importlib.util
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

SCRIPT = Path(__file__).parents[1] / 'scripts/demo05/init_volume.py'


def load():
    assert SCRIPT.exists(), 'standalone initializer is missing'
    spec = importlib.util.spec_from_file_location('volume_init', SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def env(mount='/data'):
    return dict(RAILWAY_PROJECT_ID='project-fixture', RAILWAY_ENVIRONMENT_ID='environment-fixture', RAILWAY_SERVICE_ID='service-fixture',
                RAILWAY_RUN_UID='0',
                RAILWAY_VOLUME_NAME='empty-fixture', RAILWAY_VOLUME_MOUNT_PATH=mount,
                DEMO05_VOLUME_INIT_APPROVAL=f'project-fixture/environment-fixture/service-fixture/empty-fixture:{mount}:EMPTY:10001:0700')


def denied(m, fn):
    try:
        fn()
    except (m.Refusal, OSError):
        return
    assert False, 'unsafe ceremony accepted'


def test_approval_is_exact_and_provider_bound():
    m = load()
    e = env()
    assert m.approval(e) == ('project-fixture', 'environment-fixture', 'service-fixture', 'empty-fixture', '/data')
    for key in ('RAILWAY_PROJECT_ID', 'RAILWAY_ENVIRONMENT_ID', 'RAILWAY_SERVICE_ID', 'RAILWAY_VOLUME_NAME', 'RAILWAY_VOLUME_MOUNT_PATH'):
        changed = dict(e, **{key: '/other' if key == 'RAILWAY_VOLUME_MOUNT_PATH' else 'other'})
        denied(m, lambda: m.approval(changed))


def test_requires_real_root_before_filesystem_access():
    m = load()
    with patch.object(os, 'getuid', return_value=10001), patch.object(os, 'geteuid', return_value=10001):
        denied(m, lambda: m.initialize(env()))


def test_requires_explicit_temporary_root_override():
    m = load()
    e = env()
    e.pop('RAILWAY_RUN_UID')
    with patch.object(os, 'getuid', return_value=0), patch.object(os, 'geteuid', return_value=0), patch.object(os, 'open', side_effect=AssertionError('filesystem reached without root override')):
        denied(m, lambda: m.initialize(e))


def test_secrets_and_unknown_environment_denied_before_filesystem():
    m = load()
    with patch.object(os, 'getuid', return_value=0), patch.object(os, 'geteuid', return_value=0), patch.object(os, 'open', side_effect=AssertionError('filesystem reached with unapproved environment')):
        for key in ('DATABASE_URL', 'PGPASSWORD', 'RAILWAY_API_TOKEN', 'SUPABASE_KEY', 'ARBITRARY'):
            denied(m, lambda: m.initialize(dict(env(), **{key: 'synthetic'})))


def test_noncanonical_mount_paths_refused():
    m = load()
    for path in ('/', '/tmp/child', '/../data', '/data/', 'data'):
        denied(m, lambda: m.approval(env(path)))


def run_docker_checks():
    """Explicit local-only acceptance: synthetic bind fixtures, no provider calls."""
    import json
    import shutil
    import subprocess
    image = 'demo05-volume-init:local'
    scratch = Path(tempfile.mkdtemp(prefix='demo05-volume-init-', dir=os.environ['TMPDIR']))
    target = scratch / 'volume'
    target.mkdir(mode=0o700)
    code = Path(__file__).parents[1] / 'src'
    base = ['docker', 'run', '--rm', '--network', 'none', '--read-only',
            '--mount', f'type=bind,src={target},dst=/data', image]

    def run(args=(), *, prepare=None, user=None, expect=0, extra_env=None):
        cmd = base.copy()
        index = cmd.index(image)
        opts = []
        if user:
            opts += ['--user', user]
        if prepare is not None:
            opts += ['--entrypoint', 'python']
        else:
            for k, v in dict(env(), **(extra_env or {})).items():
                opts += ['-e', f'{k}={v}']
        cmd[index:index] = opts
        cmd += ['-I', '-B', '-c', prepare] if prepare is not None else list(args)
        p = subprocess.run(cmd, text=True, capture_output=True)
        assert p.returncode == expect, (p.returncode, p.stdout, p.stderr)
        return p.stdout.strip()

    cases = 0
    try:
        run(extra_env=env('/tmp'), expect=1)
        cases += 1
        run(prepare="import os; os.chown('/data',0,0); os.chmod('/data',0o755); open('/data/synthetic-sentinel','w').write('fixture')")
        run(expect=1)
        assert run(prepare="import os,stat; assert open('/data/synthetic-sentinel').read() == 'fixture'; assert stat.S_IMODE(os.stat('/data').st_mode) == 0o755; os.unlink('/data/synthetic-sentinel'); print('nonempty refused unchanged')") == 'nonempty refused unchanged'
        cases += 1
        receipt = run()
        parsed = json.loads(receipt)
        assert parsed['uid'] == parsed['gid'] == 10001
        print('fresh:', receipt)
        cases += 1
        assert run() == receipt
        print('exact empty replay: PASS')
        cases += 1
        # A live competing initializer owns this inode lock; do not wait/retry.
        lock_cmd = base.copy()
        lock_cmd[lock_cmd.index(image):lock_cmd.index(image)] = ['--entrypoint', 'python']
        lock_cmd += ['-c', "import fcntl,time; f=open('/data/.demo05-init.lock','r+'); fcntl.flock(f,fcntl.LOCK_EX); print('LOCKED',flush=True); time.sleep(3)"]
        holder = subprocess.Popen(lock_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            assert holder.stdout is not None
            assert holder.stdout.readline().strip() == 'LOCKED'
            run(expect=1)
            cases += 1
        finally:
            holder.communicate(timeout=20)
            assert holder.returncode == 0
        run(prepare="import os; os.rmdir('/data/csv'); os.symlink('/etc','/data/csv')")
        run(expect=1)
        cases += 1
        run(prepare="import os; os.unlink('/data/csv'); os.mkdir('/data/csv',0o700); os.chown('/data/csv',10001,10001)")
        run(prepare="import os; os.chmod('/data/xlsx',0o755)")
        run(expect=1)
        cases += 1
        run(prepare="import os; os.chmod('/data/xlsx',0o700)")
        run(prepare="open('/data/.demo05-init.receipt.json','w').write('tampered')")
        run(expect=1)
        cases += 1
        run(prepare="open('/data/.demo05-init.receipt.json','w').write(" + repr(receipt + '\n') + ")")
        run(user='10001:10001', expect=1)
        cases += 1
        run(extra_env={'DATABASE_URL': 'synthetic'}, expect=1)
        cases += 1
        run(extra_env={'RAILWAY_SERVICE_ID': 'other'}, expect=1)
        cases += 1
        run(extra_env={'RAILWAY_ENVIRONMENT_ID': 'other'}, expect=1)
        cases += 1
        # No writes by a mismatched/credential-bearing invocation.
        assert run() == receipt
        cases += 1
        print(run(prepare="import os,stat; print([(p,os.stat(p).st_uid,os.stat(p).st_gid,oct(stat.S_IMODE(os.stat(p).st_mode))) for p in ['/data','/data/csv','/data/xlsx']])"))
        # Import the real ordinary adapter in a separate nonroot, networkless container.
        cmd = base.copy()
        i = cmd.index(image)
        cmd[i:i] = ['--user', '10001:10001', '--workdir', '/source', '--entrypoint', 'python', '--mount', f'type=bind,src={code},dst=/source,readonly']
        cmd += ['-B', '-c', "import sys,os; sys.path.insert(0,'/source'); from pathlib import Path; from bri.hosted_ingestion.storage import PrivateVolume; v=PrivateVolume(Path('/data'),approved=True); print('PrivateVolume OPEN uid='+str(os.geteuid()))"]
        p = subprocess.run(cmd, text=True, capture_output=True)
        assert p.returncode == 0, (p.stdout, p.stderr)
        print(p.stdout.strip())
        cases += 1
        run(prepare="open('/data/unexpected','w').close()")
        run(expect=1)
        cases += 1
        run(prepare="import os; os.unlink('/data/unexpected'); os.symlink('/etc','/data/csv-link')")
        run(expect=1)
        cases += 1
        # Cleanup only exact synthetic entries produced above, then partial-state check.
        run(prepare="import os; os.unlink('/data/csv-link'); os.unlink('/data/.demo05-init.receipt.json')")
        run(expect=1)
        cases += 1
        # Inject a write failure after lock/format creation: never auto-resume it.
        run(prepare="import os; os.unlink('/data/.demo05-init.lock'); os.rmdir('/data/csv'); os.rmdir('/data/xlsx'); os.chown('/data',0,0)")
        crash = "import runpy; from unittest.mock import patch; m=runpy.run_path('/init_volume.py'); e=" + repr(env()) + ";\nwith patch('os.write',side_effect=OSError('synthetic interruption')):\n try: m['initialize'](e)\n except OSError: print('injected interruption')\n"
        assert run(prepare=crash) == 'injected interruption'
        run(expect=1)
        assert run(prepare="import os; assert os.stat('/data').st_uid==0; assert os.stat('/data/.demo05-init.receipt.json').st_size==0; print('partial preserved')") == 'partial preserved'
        cases += 1
        print(f'{cases} Docker checks passed; fixture={scratch}')
    finally:
        run(prepare="import os; [os.unlink('/data/'+n) for n in os.listdir('/data') if n not in ('csv','xlsx')]; os.rmdir('/data/csv'); os.rmdir('/data/xlsx'); os.chown('/data'," + str(os.getuid()) + ',' + str(os.getgid()) + ")")
        shutil.rmtree(scratch)
        print('owned synthetic fixture removed')


if __name__ == '__main__':
    import sys
    tests = [v for k, v in list(globals().items()) if k.startswith('test_')]
    for test in tests:
        test()
    print(f'{len(tests)} unit checks passed')
    if sys.argv[1:] == ['--docker']:
        run_docker_checks()
