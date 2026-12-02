# DEMO-04 backend lane and operator handoff

## Implemented and qualified locally

The existing accepted parsers, quarantine implementations, SQL job transitions,
lineage, authorization and review/classification adapters remain authoritative.
No alternate parser, tenant selector, auth bypass, publication route or mock
release response was added.

`scripts/demo04/processing_once.py` runs **one** accepted fenced CSV/XLSX attempt
in a separate process against an owner-private, Unix-socket-only database. It
requires `BRI_DEMO04_LOCAL_PROCESSING_ENABLED=true` and
`BRI_ENVIRONMENT=local`; Supabase mode and inherited `PG*` settings are rejected.
It accepts only an explicit format, existing server-issued job UUID, private
socket directory and private format-specific quarantine root. It never accepts
a database URL or browser identity, provisions a role, scans arbitrary jobs,
returns source bytes, or activates a service.

```sh
# Local synthetic fixture only; run with the existing project environment.
BRI_ENVIRONMENT=local BRI_AUTH_MODE=disabled \
BRI_DEMO04_LOCAL_PROCESSING_ENABLED=true PYTHONPATH=src \
  <existing-venv>/bin/python scripts/demo04/processing_once.py \
  --format csv --job <server-issued-uuid> \
  --socket <owner-private-local-fixture-socket> \
  --quarantine <preprovisioned-0700-csv-root>
```

Use a separate quarantine root for XLSX. Roots must be outside the repository,
served trees and each other's format roots. Native storage checks enforce
ownership, modes, inode bindings and original digest/length. The existing
worker repository checks the restricted role at every transaction. Outcomes
are content-free `completed`, `skipped`, `failed`, `unavailable`, or `disabled`;
`unavailable` is not proof that an ambiguous completion transaction rolled back.

The new vertical tests use real signed fixture requests through a real loopback
listener, restricted roles in fresh PostgreSQL 16.2 clusters, private originals,
the separate command, a durable native proposal and protected HTTP status.
Repeated dispatch makes no second attempt. Original bytes are re-read and
compared; publication and record/version access remain absent. Provider identity
is the accepted synthetic provider fixture, **not hosted-provider qualification**.
The adjacent accepted review, catalogue, metadata and administration tests are
run separately in the focused qualification command below.

## Exact migration findings

`architecture/demo04-migration-manifest.json` pins all 33 installed baseline
source hashes (0001–0029 and supplemental 0044–0047), all eleven inspected
0030–0040 files, their direct lane dependencies and the proposed prerequisite.
The supplemental sources were read from the accepted AM8 checkout; their
hashes match the DEMO-03 frozen manifest. They are not copied into or modified
in this checkout.

| File | Actual responsibility | Direct lane dependencies |
| --- | --- | --- |
| 0030 | Governed CSV intake, worker lineage, validation, exact authorized reads | Existing 0001–0029 foundation |
| 0031 | CSV review queue/detail/decision workspace | 0030 |
| 0032 | **A15 reporting reader**, not XLSX or metadata | 0030 |
| 0033 | XLSX intake and processing only | Existing foundation |
| 0034 | XLSX review; independent publication and record/version access | 0033 |
| 0035 | A18 unified CSV/XLSX protected search helpers | 0030, 0034 |
| 0036 | A18 authorized exact search scope catalogue | 0030, 0034, 0035 |
| 0037 | Tenant classification catalogue | 0030, 0033, 0034 |
| 0038 | Classified initial upload/review wrappers | 0030, 0031, 0033, 0034, 0037 |
| 0039 | Exact-version metadata and correction proposal/decision paths | 0030, 0033, 0034, 0035, 0037, 0038 |
| 0040 | Current-revision consistency for correction decisions | 0033, 0038, 0039 |

### Compatibility is not optional

Installed 0045's `am7_prefix_matches` hashes **every** ledger row below 0044.
Its accepted digest is exactly the current 0001–0029 prefix:
`0409ebd96629ec2d7d448e44469e32c513b0f7296a8ed3d4df0325dc30655bf0`.
Adding even 0030 makes it false. Blindly applying this lane would break accepted
AM7 permit operations. The ordinary migration runner also rejects unknown
0044–0047 ledger entries because their files are outside `db/migrations`.

The proposed append-only
`scripts/demo04/migrations/0048_demo04_ingestion_compatibility.sql` is deliberately
**outside automatic discovery and unapproved for hosted execution**. It must
precede every 0030–0040 ledger addition. It locks and verifies the exact installed
baseline, preserves all 33 pinned accepted hashes, allows only an ordered,
checksummed 0030–0040 prefix plus its own ledger marker, rejects 0041/unknown
rows/drift, and adds no roles, grants, seeds or runtime enablement. Its own hash
is checked by the external runner rather than self-referential SQL.

Private PostgreSQL qualification checks the accepted old prefix before and
after adding 0030, every successor-approved recoverable prefix, unknown 0041,
installed-checksum drift, lane drift and a missing predecessor.

The subsequent bounded **AM7 operation qualification passed 13 tests, zero skips**
against the complete 45-row ledger (33 preserved baseline entries, 0048 and all
0030–0040). It exercised appointment/retirement, two-account onboarding,
positive-evidence recovery, administrator withdrawal/session revocation/quorum
closure, audit-failure rollback and exact retry, signed consent/readback,
cancellation/replay, and current-rollout versus stale-rollout refusal. All 33
legacy checksum pins, existing routine ACLs/roles/memberships/RLS and 25 identity
routine definitions other than the intended prefix change remained intact.
No proposal or checksum change was needed. Evidence and reproducible private
harness: `/home/black/.hermes/evidence/BRI/DEMO-04-AM7-compatibility/`.
This satisfies the bounded changed-operation prerequisite, not actual hosted
PostgreSQL/provider/role-management qualification or migration permission.

## One practical Owner decision; do not infer consent

Request **one consolidated decision** for the fictional-only hosted-development
migration package, after independent review and backup/restore proof:

1. Approve the exact checksummed 0048 proposal followed by 0030–0040, using
   the accepted per-file transaction/checksum semantics and the existing 33-row
   identity baseline as immutable input. No 0041/A19.3, PDF, AM15, customer data,
   role assignment, hosted worker activation or privilege expansion is included.
2. Explicitly keep A15 reporting and A18 search runtime enablement **off**.
   Decision Support should compose existing protected legacy reads; this does
   not require accepting A15's hosted physical timing/availability risk. Merely
   installing inactive helpers is not their runtime qualification.
3. Keep hosted intake/review/classification writes off until the separate hosted
   DB role, storage, worker capacity and native auth/MFA/exact-scope integration
   prerequisites are implemented and qualified. The current accepted factories
   require a synthetic provider fixture and socket-only roles; changing that is
   a new qualification boundary, not a feature-flag flip.

If hosted A18/A15 execution later becomes essential, amend that same decision
with an explicit **fictional hosted-development only** physical timing and
availability scope, supporting measurement and capacity evidence. Do not treat
existing identity-risk acceptance as accepting this risk. No acceptance has
been made on the Owner's behalf here.

## Backup-safe application and recovery procedure (not executed)

- Recheck exact project `bwqdyibvuecgthtatrtv` from non-secret API and DB endpoint
  identifiers before connecting. Re-read all ledger checksums and verify all
  33 source pins plus the proposed package. Stop on mismatch or unknown rows.
- Obtain an Owner-controlled, recoverable backup with verified restore into an
  isolated target and a recorded recovery point/retention. A restricted dump
  that sees zero rows under FORCE RLS is **not** a backup. Do not relax RLS or
  assume provider PITR/backups exist. Include private originals in a consistent
  recovery inventory; do not expose them in evidence.
- Qualify full installed 0044–0047 identity operations and the proposed successor
  together on a private clone. Confirm exact function ACL preservation, no
  membership/grant drift, forced RLS and rollback behavior. The current prefix
  test alone does not satisfy this gate.
- An explicitly scoped application runner must validate the union of pinned
  main and supplemental ledger sources. The unchanged generic runner is not
  suitable for this hosted ledger; do not bypass its unknown-version checks.
- Apply 0048 first in **one runner-owned transaction**, including its checksum
  ledger insertion. Its SQL contains neither `BEGIN/COMMIT` nor a self-inserted
  ledger row. Read back the exact ledger/hash and prefix result after commit.
- Then apply 0030 through 0040 in manifest order, one file plus checksum ledger
  insertion per atomic transaction. Keep processing, A15/A18 and public writes
  disabled throughout. Read back each exact committed target before proceeding.
- On failure, roll back that file transaction. Preserve previously committed
  checksums and identity state. The offline planner accepts only the full
  baseline plus the successor and an exact ordered lane prefix; resume only at
  the reported next file. Never delete ledger rows, checksum-bless edited SQL,
  or attempt an improvised destructive down migration. Use the rehearsed
  restore procedure if roll-forward cannot safely proceed.

`migration_plan.py` is strictly **offline**; it has no database connection,
credentials or apply mode. Example with a private read-only ledger export:

```sh
python scripts/demo04/migration_plan.py \
  --reference-root <accepted-supplemental-checkout> \
  --ledger <private-version-checksum-array.json>
```

It validates source bytes and exact ledger/prefix shape, prints the ordered
pending package, and always reports `hosted_apply_authorized: false`.

## Focused qualification

Use the existing venv and cached PostgreSQL 16.2 binary, not a new permanent DB:

```sh
BRI_TEST_PG_BIN=<cached-pg16.2>/bin PYTHONPATH=src:tests \
  <existing-venv>/bin/python -m unittest \
  test_demo04_migration_plan test_demo04_migration_compatibility_postgres \
  test_demo04_processing test_demo04_processing_postgres \
  test_csv_intake_api test_xlsx_intake_api \
  test_csv_review_workspace_api test_xlsx_governance_api \
  test_knowledge_metadata_contract test_knowledge_metadata_api \
  test_knowledge_metadata_postgres test_knowledge_administration_postgres -q
```

The UI-facing machine inventory is `architecture/demo04-backend-contract.json`.
There are no changed release API routes or new proxy flags. Actual browser
qualification belongs to the UI integration lane; backend HTTP tests are not
represented as browser or hosted success.
