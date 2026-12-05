"""Same-service bounded worker supervision; trusted fixed command only."""
import os
import signal
import subprocess
from threading import Event, Thread


def run_with_worker(server, command, env):
    """Three starts maximum; permanent worker failure stops API admission.

    This is not a multi-service/shared-volume design. Platform lifecycle,
    persistence, kernel isolation and restart policy require qualification.
    """
    stopped,failed=Event(),Event()
    process=None

    def launch():
        return subprocess.Popen(command,env=env,stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True,start_new_session=True)

    def monitor():
        nonlocal process
        for attempt in range(3):
            if stopped.is_set():
                return
            try:
                process=launch()
            except OSError:
                process=None
            while process is not None and process.poll() is None:
                if stopped.wait(0.1):
                    return
            if stopped.is_set():
                return
            if attempt<2 and stopped.wait(2**attempt):
                return
        failed.set()
        server.should_exit=True

    watcher=Thread(target=monitor,name='bri-hosted-worker-supervisor',daemon=True)
    watcher.start()
    try:
        server.run()
    finally:
        stopped.set()
        watcher.join(timeout=5)
        if process is not None and process.poll() is None:
            try:
                os.killpg(process.pid,signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
    if failed.is_set():
        raise RuntimeError('Hosted worker unavailable; service stopped')
