"""Deterministic proposal generator. Never edits the backend boundary or old pins.

Run explicitly after any backend change, then requalify both generated outputs.
"""
from hashlib import sha256
import json
from .rollout import ROOT, MANIFEST_SHA256, ledger_digest

SELF = '0049_0_hosted_ingestion_compatibility'
BOUNDARY = '0049_hosted_ingestion_boundary'
SELF_PATH = f'scripts/demo05/migrations/{SELF}.sql'
BOUNDARY_PATH = f'scripts/demo05/migrations/{BOUNDARY}.sql'


def generate():
    raw = (ROOT/'architecture/demo04-migration-manifest.json').read_bytes()
    if sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise ValueError('Original manifest drift')
    manifest = json.loads(raw)
    rows = sorted(manifest['baseline']+manifest['prerequisites']+manifest['lane'],key=lambda r:r['version'])
    if len(rows) != 45:
        raise ValueError('Exact 45-pin predecessor required')
    boundary_hash = sha256((ROOT/BOUNDARY_PATH).read_bytes()).hexdigest()
    values = ',\n'.join(" ('%s','%s')" % (r['version'],r['sha256']) for r in rows)
    baseline_digest = ledger_digest([dict(version=r['version'],checksum=r['sha256']) for r in rows])
    text = f"""-- PROPOSAL ONLY: explicit extension, not automatic discovery or hosted approval.
-- Generated from immutable original 45 pins and the exact boundary bytes below.
-- Refresh generator outputs AND requalify if backend boundary source changes.
-- Runner owns transaction and this file's checksum ledger INSERT; no selfhash.
LOCK TABLE bri.schema_migrations IN EXCLUSIVE MODE;
DO $preflight$ BEGIN
 IF bri.am7_prefix_matches(true) IS DISTINCT FROM true OR
 (SELECT encode(sha256(convert_to(string_agg(version||':'||checksum,E'\\n' ORDER BY version COLLATE "C"),'UTF8')),'hex') FROM bri.schema_migrations)
 IS DISTINCT FROM '{baseline_digest}'
 THEN RAISE EXCEPTION 'Hosted compatibility requires exact complete 45-pin predecessor'; END IF;
END $preflight$;
CREATE OR REPLACE FUNCTION bri.am7_prefix_matches(installed boolean) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
WITH expected(version,checksum) AS (VALUES
{values}
), actual AS (SELECT version,checksum FROM bri.schema_migrations)
SELECT CASE WHEN installed THEN
 (SELECT count(*) FROM actual) IN (46,47)
 AND (SELECT count(*) FROM actual a JOIN expected e USING(version) WHERE a.checksum=e.checksum)=45
 AND (SELECT count(*) FROM actual WHERE version='{SELF}' AND checksum COLLATE "C" ~ '^[0-9a-f]{{64}}$')=1
 AND NOT EXISTS(SELECT FROM actual a LEFT JOIN expected e USING(version)
   WHERE a.version NOT IN ('{SELF}','{BOUNDARY}') AND (e.version IS NULL OR a.checksum IS DISTINCT FROM e.checksum))
 AND NOT EXISTS(SELECT FROM actual WHERE version='{BOUNDARY}' AND checksum IS DISTINCT FROM '{boundary_hash}')
 AND ((SELECT count(*) FROM actual)=46 AND NOT EXISTS(SELECT FROM actual WHERE version='{BOUNDARY}')
   OR (SELECT count(*) FROM actual)=47 AND EXISTS(SELECT FROM actual WHERE version='{BOUNDARY}' AND checksum='{boundary_hash}'))
ELSE
 (SELECT count(*) FROM actual)=29
 AND (SELECT count(*) FROM actual a JOIN expected e USING(version)
      WHERE e.version COLLATE "C"<'0030' AND a.checksum=e.checksum)=29
END
$$;
-- CREATE OR REPLACE preserves the original function owner and ACL.
-- No other identity routine, role, membership, RLS or old migration changes.
"""
    extension = dict(base_manifest_sha256=MANIFEST_SHA256,append=[
        dict(version=SELF,path=SELF_PATH,sha256=sha256(text.encode()).hexdigest(),source='repository'),
        dict(version=BOUNDARY,path=BOUNDARY_PATH,sha256=boundary_hash,source='repository')])
    return text,extension


if __name__ == '__main__':
    text,extension = generate()
    (ROOT/SELF_PATH).write_text(text)
    (ROOT/'scripts/demo05/hosted-extension.json').write_text(json.dumps(extension,indent=2)+'\n')
    print(json.dumps({'status':'proposal-regenerated-requalification-required','pins':extension['append']},indent=2))
