#!/usr/bin/env python3
"""Dedicated same-service worker. No HTTP listener, user job IDs or tenant input."""
import argparse
import json
import os
import signal
import time


def _fence_parent():
    import ctypes
    expected=os.environ.get('BRI_DEMO05_PARENT_PID',str(os.getppid()))
    if not expected.isdigit() or int(expected)<=0:
        return False
    return (ctypes.CDLL(None,use_errno=True).prctl(1,signal.SIGKILL,0,0,0)==0
            and os.getppid()==int(expected))


def main():
    if (os.environ.get('BRI_DEMO05_HOSTED_INGESTION_ENABLED')!='true'
            or os.environ.get('BRI_DEMO05_HOSTED_WORKER_ENABLED')!='true'):
        print(json.dumps({'status':'disabled'}))
        return 3
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once',action='store_true')
    args=parser.parse_args()
    try:
        if not _fence_parent():
            raise ValueError('Hosted worker supervisor changed')
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[2] / 'src'))
        from bri.hosted_ingestion.runtime import workers_from_environment
        workers=workers_from_environment()
        stop=False
        def terminate(signum,frame):
            nonlocal stop
            stop=True
        signal.signal(signal.SIGTERM,terminate)
        signal.signal(signal.SIGINT,terminate)
        errors=0
        while not stop:
            outcomes={}
            try:
                for worker in workers:
                    if stop:
                        break
                    outcomes[worker.fmt]=worker.once()
                errors=0
            except Exception:
                errors+=1
                if args.once or errors>=3:
                    print(json.dumps({'status':'unavailable'}))
                    return 2
            if args.once:
                print(json.dumps({'status':'finished','outcomes':outcomes}))
                return 0
            # Bounded idle/error delay, signal responsive; no per-job logs.
            for _ in range(10):
                if stop:
                    break
                time.sleep(0.1)
        return 0
    except Exception:
        print(json.dumps({'status':'unavailable'}))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
