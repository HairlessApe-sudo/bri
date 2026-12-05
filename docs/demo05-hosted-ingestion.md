# DEMO05 WP4/WP5: hosted ingestion candidate (default off)

**Candidate only, fictional data only. No hosted enablement or deployment approval.**
No hosted database, role, grant, bucket, volume, model, mailbox or paid resource
was changed by this implementation. A15/A18 hosted-reader acceptance remains
closed; 0041 is excluded. This work does not claim A19.3 sandbox qualification.
The ordinary private CSV/XLSX factories, Unix-socket restrictions and mock-only
provider guards were not edited.

## Smallest supported storage choice

Use one approved Railway service and one dedicated private POSIX volume, shared
by the API and a **separate supervised worker process in the same service**.
Do not deploy the worker as a second Railway service or add replicas. The
operator must approve volume provisioning/cost, custody, backup, retention and
filesystem qualification before any enablement. Nothing here provisions a
volume or changes the non-root container user.

Primary references consulted:

* [Supabase S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication):
  generated S3 access keys bypass RLS. User JWT session-token access supports
  RLS, but the dedicated identity's credential lifecycle and policies have not
  been qualified here. Neither privileged storage keys nor custom signed JWTs
  are substituted for that missing qualification.
* [Railway volume reference](https://docs.railway.com/volumes/reference.md):
  one volume per service, no replicas with volumes, and no overlapping active
  deployments mounted to that service. These are platform architecture limits,
  not evidence of kernel sandboxing, host fencing or a tested recovery SLA.

Accordingly there is **no Supabase Storage adapter or external object-store HTTP
request** in this candidate. The expressly authorized private-volume alternative
is the implemented storage path. It must not be reported as Supabase Storage
qualification or as an HTTP storage-service acceptance result.

## Endpoint and environment contract

`docs/demo05-hosted-contract.json` is the early sibling handoff. The surface is:

| Method | Path | Successful native response |
|---|---|---|
| POST | `/v1/sources/csv` | 202 `{ "id": "uuid", "state": "ready/native state" }` |
| GET | `/v1/sources/csv/{job_id}` | 200 `{ "id": "uuid", "state": "native state" }` |
| POST | `/v1/intake/xlsx` | 202 same two-key receipt |
| GET | `/v1/intake/xlsx/{job_id}` | 200 same two-key receipt |

Uploads use the accepted raw CSV/XLSX media types, `X-Node-ID` and UUID
`Idempotency-Key`. They are not multipart or browser-supplied storage-key APIs.
The server verifies the provider bearer using the actual `SupabaseTokenVerifier`,
requires AAL2/TOTP, resolves one native tenant/principal and a live native session,
and checks `source:submit`. Native SQL rechecks current exact scope and authority
under its existing locks, including at readiness and worker completion.
No fixture authentication factory is mounted.

`deploy.backend:app` preserves the accepted native API for session and legacy
workflows. Only the two intake path families dispatch to the new assembly when
`BRI_DEMO05_HOSTED_INGESTION_ENABLED=true`. With the flag absent/false, the
entrypoint is unchanged. The standalone new factory is also default-off with no
routes. It neither mounts staged readers nor changes their acceptance gates.
No endpoint starts a worker, selects a tenant, reads originals or reveals object
keys. Intake responses are no-store and diagnostics are sanitized. 503 does not
establish that a preceding reservation/storage write did not commit.

Before operator-approved enablement, configure privately:

* Existing `DATABASE_URL` restricted `bri_app` login, approved project only.
* `SUPABASE_URL=https://bwqdyibvuecgthtatrtv.supabase.co`, public
  `SUPABASE_PUBLISHABLE_KEY`, native `BRI_AUTH_MODE=supabase`, hosted-development
  environment and no development authentication.
* `BRI_DEMO05_CSV_DATABASE_URL` / `BRI_DEMO05_XLSX_DATABASE_URL`: respectively
  `bri_csv_intake` / `bri_xlsx_submitter` logins.
* `BRI_DEMO05_CSV_WORKER_DATABASE_URL` / `BRI_DEMO05_XLSX_WORKER_DATABASE_URL`:
  respectively `bri_csv_worker` / `bri_xlsx_worker` logins.
* All DB URLs require a password, exact approved direct host or exact pinned
  session-pooler host/reference, database `postgres`, port 5432 and only
  `sslmode=verify-full`. The checked-in Supabase CA is supplied explicitly.
* `BRI_DEMO05_VOLUME_ROOT`: an already provisioned 0700 mount root owned by
  container UID 10001, outside application/web trees, with existing separate
  0700 `csv` and `xlsx` child directories. `RAILWAY_VOLUME_MOUNT_PATH` must equal
  it and `os.path.ismount` must succeed. `BRI_DEMO05_VOLUME_APPROVED=true` is a
  separate trusted operator assertion, not consent to create/cost a resource.
* `BRI_DEMO05_HOSTED_WORKER_ENABLED=true` separately opts into worker supervision.
  Both feature flags default off. Never set them merely to satisfy a UI probe.

The runtime rejects service-role/secret-key configuration and ambient `PG*`
connection overrides (only the exact pinned `PGSSLROOTCERT` setting is allowed),
as well as any `SSLKEYLOGFILE` setting before loading DB credentials or making a
connection. The worker receives a constructed environment containing its two
restricted DB URLs, a trusted parent PID, and volume/enablement settings, **not**
native identity/intake
credentials, provider keys, user tokens or arbitrary ambient secrets. The parser
children receive no database or provider credentials.

## New proposed permission boundary, not a rollout

`scripts/demo05/migrations/0049_hosted_ingestion_boundary.sql` stays **outside
`db/migrations` and automatic migration discovery**. It is not part of the
previously qualified AM7 rollout and does not change that rollout's ledger pins.
Its hosted application and full supplemental-ledger compatibility remain held
for a separately reviewed operator decision.

The candidate assumes separately approved, already provisioned four restricted
logins. It creates no login, membership or BYPASSRLS authority. Apply only as the
migration owner in a caller-owned atomic transaction, with independently
qualified ledger/checksum handling; the SQL does not self-record a ledger row.
No permission is granted on existing fixture-attested CSV/XLSX routines.

Instead it grants narrowly named `bri.hosted_*` wrappers to the matching login.
The wrappers have fixed SQL, qualified private references, pinned search paths,
explicit role checks and constrained ACLs. Existing native routines retain their
locks, reservation bindings, attempt fences, lease limits, authority rechecks,
immutable evidence, audit and proposal semantics. They are called by the wrapper
owner, not by newly granting runtime execution on those original entrypoints.
Each command additionally checks login/session identity, restricted role flags,
no object ownership, no effective membership (except the exact documented
provider-managed non-inheriting/non-SET postgres edge), and the absence of
original CSV/XLSX execution rights. A fixture grant accidentally left on a worker
causes runtime refusal rather than silently accepting fixture authority.

`bri.hosted_worker_tenants` is empty by default, forced-RLS, with no runtime table
rights. Only migration-owner custody can enroll an exact `(worker login, tenant)`.
The selection query derives tenant from the stored job and exact enrollment.
Claim/complete/fail wrappers lock that exact enrollment for the transaction; an
arbitrary foreign UUID cannot bypass it. Worker logins cannot alter enrollment,
read raw jobs, publish, grant read access or perform Owner operations.

## Durable storage and recovery

The new adapters reuse the accepted local immutable byte implementations without
weakening them: server-generated SQL object UUIDs, opaque tenant hashing (and
XLSX tenant/job hashing), no-overwrite publication, private ownership/modes,
no-follow access, original SHA-256 and exact byte-count verification, and fsync.
CSV object UUIDs are unique job reservations; XLSX artifacts are also explicitly
job-bound. Neither identifiers nor filenames come from a browser storage path.
The owning service OS account is trusted; 0400 does not protect from that account.

A shared storage flock fences all installs/reads against exclusive staging
cleanup. Cleanup inspects at most 1000 entries and removes at most 100 old,
owner-owned, regular, **single-link** `.pending-<32hex>` files, never younger than
24 hours. Limits are explicit arguments. Symlinks, unknown names, recent files,
linked staging and every original object remain untouched. This is bounded
best-effort staging cleanup, not an exhaustive inventory or deletion policy.

Reservation and storage/readiness are separate commits. Failed storage or an
unacknowledged/failed readiness commit leaves the same durable creating
reservation and any installed original available for **identical-key replay**.
It does not delete the original, generate a replacement command or claim that
503 means no commit. The tests force a **deferred commit-time** readiness-audit
failure, observe `creating` from a separate DB connection, verify retained bytes,
and recover the same job with no duplicate reservation. A separate real
filesystem-permission failure occurs after reservation, returns 503 with a
creating job, and recovers that same job after permissions are restored.

No destructive original-object cleanup is implemented. Jobs and evidence are
immutable; deleting a creating/failed original without a reviewed authoritative
retention protocol would race a legitimate retry. Retention/quota monitoring and
any original deletion are operator gates, not silently granted runtime powers.

## Worker, resource bounds and restart semantics

`python scripts/demo05/worker.py --once` is default-off and emits only sanitized
outcomes. With both enable flags and approved configuration, ordinary deployment
starts the same script as a separate process. It polls both formats, selects jobs
server-side and never takes a caller-selected job/tenant argument. One private
volume worker lock bounds whole-attempt admission. The supervisor allows three
starts total, then stops API admission on permanent worker failure; shutdown
terminates/reaps the supervised process. Platform restart policy is separate.

Native leases and attempt fencing remain authoritative. Tests abandon a committed
claim, show a separate worker cannot reclaim its live lease, explicitly expire
that lease **only in the disposable fixture**, and show a new process completes
under attempt 2 while attempt-1 completion is stale. An ambiguous completion
exception does not cause a competing fail transition.

CSV parsing runs the accepted parser in a credential-free isolated-Python child
with 512 MiB address-space, 5-second CPU, 10-second wall and 64 MiB response/file
bounds, no core dump and bounded, semantically validated canonical output.
A Linux parent-death fence kills the non-spawning direct child if its controller
dies; tests actually kill/reap a controller and independently reap the killed
child, and test the pre-read parent-loss race. These controls are **not a
filesystem/network sandbox**. XLSX reuses the accepted bounded strict parser
supervisor and complete canonical-result validator unchanged. This does not
qualify A19.3, a hardened process tree, Railway kernel behavior or hosted sandbox
isolation. Those broader claims remain UNVERIFIED.

## Verification and remaining gates

The focused tests run real disposable socket-only PG16 clusters, restricted
logins, a real signed-provider-fixture HTTP listener, original files on an isolated
private POSIX directory and separate CSV/XLSX worker processes. Provider transport
is the accepted signed fixture, **not live Supabase Auth**. The production
configuration path has no test socket escape hatch; test bootstrap constructs
restricted scopes explicitly. The fixture starts from automatic 0001–0040 plus
this candidate SQL directly; it does not qualify the hosted 45-row rollout plus
0049, nor install 0049 in a persistent ledger.

```sh
BRI_TEST_PG_BIN=/home/black/.hermes/cache/scratch/bri16.2.DGQrGAFq/pgserver/pginstall/bin \
PYTHONPATH=src:tests /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -m unittest \
  test_demo05_hosted_postgres test_demo05_hosted_xlsx \
  test_demo05_hosted_worker test_demo05_hosted_storage \
  test_demo04_processing test_demo04_processing_postgres -v
```

Coverage includes native signed CSV/XLSX intake → stored originals → separate
worker → proposed status; exact-key replay/conflict; no publication/read grants;
missing/foreign worker scope denial; disabled startup; no old fixture EXECUTE;
commit-time readiness failure/recovery; leases/stale fences; cleanup bounds;
parent loss and bounded supervisor restart. Final frozen-tree evidence is recorded
separately by the handoff verification, not inferred from documentation.

Before hosted enablement: independent review of these changed trust boundaries;
explicit volume/cost/custody approval and non-root provisioning; full proposed
ledger/ACL and restricted provider-role qualification; actual Railway mount and
same-service process/lifecycle qualification; provider/native-session signed
browser journey; backup/recovery/retention/quota and resource/isolation decisions.
No live writes, migrations, role/grant changes, invitations, bucket/volume creation
or expenditure are authorized by the existence of this candidate. The parent must
also decide explicit opt-in aggregate registration for the four new hosted test
modules; existing qualification runners were deliberately not edited here.
