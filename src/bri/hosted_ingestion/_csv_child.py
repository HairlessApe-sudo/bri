"""Internal credential-free CSV parser child; never an HTTP entrypoint."""
import json
from pathlib import Path
import resource
import sys

# -I ignores PYTHONPATH. Import only the deployment's fixed source tree.
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from bri.ingestion.csv_intake import CsvIntakeError, MAX_CSV_BYTES, extract_bounded_csv


def main():
    import ctypes
    import os
    import signal
    # Linux hosted worker only. Fail closed if parent-death fencing is absent;
    # this direct child never spawns descendants. It is not a full sandbox.
    if (len(sys.argv)!=2 or not sys.argv[1].isdigit()
            or ctypes.CDLL(None,use_errno=True).prctl(1,signal.SIGKILL,0,0,0)!=0
            or os.getppid()!=int(sys.argv[1])):
        raise SystemExit(2)
    resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU,(5,5))
    resource.setrlimit(resource.RLIMIT_FSIZE,(64*1024*1024,64*1024*1024))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    raw=sys.stdin.buffer.read(MAX_CSV_BYTES+1)
    try:
        result=extract_bounded_csv(raw)
        payload={'text':result.text,'digest':result.extracted_sha256,
                 'header':result.header_line_range,'ranges':result.source_line_ranges}
    except CsvIntakeError as exc:
        payload={'error':exc.reason.value}
    sys.stdout.write(json.dumps(payload,ensure_ascii=True,separators=(',',':')))


if __name__=='__main__':
    main()
