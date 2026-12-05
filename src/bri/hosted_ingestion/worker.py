"""One trusted server-selected job; no public dispatch or browser job input."""
from uuid import UUID, uuid4
import re

from bri.api.database import DatabaseUnavailable
from bri.ingestion.csv_intake import ClaimedCsvJob, CsvIntakeError
from .parser import parse_csv
from bri.ingestion.xlsx_intake import ClaimedXlsxJob, XlsxIntakeDispatcher
from bri.ingestion.xlsx_strict import MAX_INPUT_BYTES


class CsvRepository:
    def __init__(self, commands):
        self.commands = commands

    def claim(self, job, correlation):
        row = self.commands.call('csv_claim', (job, correlation))
        if row is None:
            return None
        j, tenant, key, digest, count, attempt = row
        if (j != job or not isinstance(tenant,str) or not tenant or type(count) is not int
                or not 1<=count<=5000000 or not re.fullmatch('[0-9a-f]{64}',digest)
                or type(attempt) is not int or not 1<=attempt<=3):
            raise DatabaseUnavailable('Invalid hosted claim')
        return ClaimedCsvJob(j,tenant,str(key),digest,count,attempt)

    def complete(self, *args):
        if self.commands.call('csv_complete', args) != ('proposed',):
            raise DatabaseUnavailable('Hosted completion not acknowledged')

    def fail(self, *args):
        if self.commands.call('csv_fail', args) not in (('ready',),('failed',)):
            raise DatabaseUnavailable('Hosted failure not acknowledged')


class XlsxRepository:
    def __init__(self, commands):
        self.commands = commands

    def claim(self, job, correlation):
        row = self.commands.call('xlsx_claim', (job, correlation))
        if row in (None,(None,)):
            return None
        d = row[0]
        if (type(d) is not dict or set(d) != {'job_id','tenant_id','artifact_key','byte_count','original_sha256','attempt'}
                or UUID(d['job_id']) != job or not isinstance(d['tenant_id'],str) or not d['tenant_id']
                or type(d['byte_count']) is not int or not 1<=d['byte_count']<=MAX_INPUT_BYTES
                or not re.fullmatch('[0-9a-f]{64}',d['original_sha256'])
                or type(d['attempt']) is not int or not 1<=d['attempt']<=3):
            raise DatabaseUnavailable('Invalid hosted claim')
        key = str(UUID(d['artifact_key']))
        return ClaimedXlsxJob(job,d['tenant_id'],key,d['byte_count'],d['original_sha256'],d['attempt'])

    def complete(self, *args):
        if self.commands.call('xlsx_complete', args) != ('proposed',):
            raise DatabaseUnavailable('Hosted completion not acknowledged')

    def fail(self, *args):
        if self.commands.call('xlsx_fail', args) not in (('ready',),('failed',)):
            raise DatabaseUnavailable('Hosted failure not acknowledged')


class Worker:
    def __init__(self, volume, commands, fmt):
        if fmt not in ('csv','xlsx') or commands.role != f'bri_{fmt}_worker':
            raise ValueError('Dedicated worker credentials required')
        self.volume, self.commands, self.fmt = volume, commands, fmt

    def once(self):
        # Whole-attempt lock: worker replicas/processes cannot oversubscribe
        # parser capacity on this same-service volume. SQL leases survive restart.
        try:
            with self.volume.lock(exclusive=True, name='.worker.lock', nonblocking=True):
                return self._once()
        except BlockingIOError:
            return 'busy'

    def _once(self):
        row = self.commands.call('next_job', (self.fmt,))
        if row in (None,(None,)):
            return 'idle'
        job = row[0]
        if not isinstance(job,UUID) or not job.int:
            raise DatabaseUnavailable('Invalid hosted selection')
        if self.fmt == 'csv':
            repo = CsvRepository(self.commands)
            correlation = uuid4()
            claimed = repo.claim(job,correlation)
            if claimed is None:
                return 'idle'
            try:
                raw = self.volume.csv.read_verified(claimed.tenant_id,claimed.storage_key,
                                                    claimed.sha256,claimed.byte_count)
                parsed = parse_csv(raw)
            except CsvIntakeError as exc:
                repo.fail(job,claimed.attempt,exc.reason.value,exc.transient,correlation)
                return 'failed'
            # Never fail an ambiguous completion; reconcile by native lease/status.
            repo.complete(job,claimed.attempt,parsed.text,parsed.extracted_sha256,
                          parsed.first_line,parsed.last_line,correlation)
            return 'completed'
        outcome = XlsxIntakeDispatcher(self.volume.xlsx,XlsxRepository(self.commands)).dispatch(job,uuid4())
        return 'idle' if outcome.value == 'not_claimed' else outcome.value
