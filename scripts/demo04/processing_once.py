#!/usr/bin/env python3
"""One private synthetic job; never an HTTP route, daemon or hosted worker."""
from __future__ import annotations

import json
import os


def main() -> int:
    if (os.environ.get('BRI_DEMO04_LOCAL_PROCESSING_ENABLED') != 'true'
            or os.environ.get('BRI_ENVIRONMENT') != 'local'
            or os.environ.get('BRI_AUTH_MODE') == 'supabase'):
        print(json.dumps({'status': 'disabled'}))
        return 3
    import argparse
    from contextlib import contextmanager
    from pathlib import Path
    from uuid import UUID, uuid4

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--format', choices=('csv', 'xlsx'), required=True)
    parser.add_argument('--job', type=UUID, required=True)
    parser.add_argument('--socket', type=Path, required=True)
    parser.add_argument('--quarantine', type=Path, required=True)
    args = parser.parse_args()
    try:
        # Never let inherited libpq settings select a different connection,
        # password/service file, database or network endpoint.
        if any(key.startswith('PG') for key in os.environ) or not args.job.int:
            raise ValueError('Private explicit configuration required')
        import psycopg
        from bri.api.csv_intake import _restricted, _WorkerRepo, _Worker
        from bri.ingestion.csv_intake import LocalCsvQuarantine, CsvIntakeProcessor
        from bri.api.xlsx_intake import _WorkerRepository
        from bri.ingestion.xlsx_intake import LocalXlsxQuarantine, XlsxIntakeDispatcher

        socket = args.socket.resolve(strict=True)
        role = 'bri_csv_worker' if args.format == 'csv' else 'bri_xlsx_worker'

        @contextmanager
        def connection():
            with psycopg.connect(host=str(socket), dbname='postgres', user=role, port=5432,
                                 connect_timeout=5, autocommit=True) as db:
                yield db

        scope = _restricted(connection, socket, 'postgres', 5432, role)
        root = Path(__file__).resolve().parents[2]
        if args.format == 'csv':
            store = LocalCsvQuarantine(args.quarantine, excluded_roots=(root,))
            outcome = _Worker(CsvIntakeProcessor(store, _WorkerRepo(scope))).dispatch(args.job).value
            outcome = 'skipped' if outcome == 'not_claimed' else outcome
        else:
            store = LocalXlsxQuarantine(args.quarantine, excluded_roots=(root,))
            outcome = XlsxIntakeDispatcher(store, _WorkerRepository(scope)).dispatch(args.job, uuid4()).value
        outcome = 'skipped' if outcome == 'not_claimed' else outcome
        if outcome not in ('completed', 'skipped', 'failed'):
            raise ValueError('Unrecognized worker acknowledgement')
        print(json.dumps({'status': outcome}))
        return 0 if outcome != 'failed' else 1
    except Exception:
        # In particular, do not publish paths, identity, bytes, SQL, claims,
        # parser diagnostics or an assertion that an ambiguous commit failed.
        print(json.dumps({'status': 'unavailable'}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
