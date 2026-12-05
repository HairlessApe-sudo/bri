"""Bounded CSV process; resource limits are NOT a filesystem/network sandbox."""
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from bri.ingestion.csv_intake import (BoundedCsv, CsvIntakeError, IntakeReason,
    MAX_CSV_BYTES, MAX_CSV_ROWS, MAX_CSV_COLUMNS, MAX_EXTRACTED_BYTES)

_MAX_REPLY=64*1024*1024


def parse_csv(content):
    if type(content) is not bytes or len(content)>MAX_CSV_BYTES:
        raise CsvIntakeError(IntakeReason.BYTE_LIMIT)
    with tempfile.TemporaryFile() as output:
        child=subprocess.Popen([sys.executable,'-I','-S','-B',str(Path(__file__).with_name('_csv_child.py')),str(os.getpid())],
            stdin=subprocess.PIPE,stdout=output,stderr=subprocess.DEVNULL,
            env={'LANG':'C.UTF-8'},close_fds=True,start_new_session=True)
        try:
            child.communicate(content,timeout=10)
        except BaseException:
            try:
                os.killpg(child.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
            raise CsvIntakeError(IntakeReason.INVALID_CSV) from None
        if child.returncode!=0 or output.tell()>_MAX_REPLY:
            raise CsvIntakeError(IntakeReason.INVALID_CSV)
        output.seek(0)
        raw=output.read(_MAX_REPLY+1)
    try:
        result=json.loads(raw)
        if type(result) is dict and set(result)=={'error'}:
            raise CsvIntakeError(IntakeReason(result['error']))
        if type(result) is not dict or set(result)!={'text','digest','header','ranges'}:
            raise ValueError
        text=result['text']
        if type(text) is not str or len(text.encode('utf-8'))>MAX_EXTRACTED_BYTES:
            raise ValueError
        data=json.loads(text)
        if (type(data) is not dict or list(data)!=['headers','rows']
                or type(data['headers']) is not list or not 1<=len(data['headers'])<=MAX_CSV_COLUMNS
                or any(type(x) is not str or not x.strip() for x in data['headers'])
                or len(set(data['headers']))!=len(data['headers']) or type(data['rows']) is not list
                or len(data['rows'])>MAX_CSV_ROWS
                or any(type(row) is not list or len(row)!=len(data['headers'])
                       or any(type(x) is not str for x in row) for row in data['rows'])
                or json.dumps(data,ensure_ascii=False,separators=(',',':'))!=text
                or sha256(text.encode()).hexdigest()!=result['digest']):
            raise ValueError
        ranges=[result['header'],*result['ranges']]
        if len(result['ranges'])!=len(data['rows']):
            raise ValueError
        previous=0
        for pair in ranges:
            if (type(pair) is not list or len(pair)!=2 or any(type(x) is not int for x in pair)
                    or not previous<pair[0]<=pair[1]<=len(content)):
                raise ValueError
            previous=pair[1]
        if ranges[0][0]!=1:
            raise ValueError
        return BoundedCsv(text,result['digest'],tuple(result['header']),tuple(tuple(p) for p in result['ranges']))
    except CsvIntakeError:
        raise
    except (ValueError,TypeError,KeyError,RecursionError):
        raise CsvIntakeError(IntakeReason.INVALID_CSV) from None
