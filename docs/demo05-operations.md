# DEMO05 operational package (WP2 / WP3 / WP7)

Executable wrappers around the accepted migration files and existing 0044 AM7/AM8 routines. **Nothing here enables runtime, provisions hosted roles, sends mail, applies hosted SQL, or changes the prepared platform password/TOTP merely by installation, planning or testing.** Only `apply` is a hosted schema-write command and it requires a private interactive Owner decision. Generated appointment/onboarding SQL remains a separate supervised Owner procedure.

Fixed project: `bwqdyibvuecgthtatrtv`; database `postgres`; issuer `https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1`. Prepared platform: `ray@blackravenstudios.nl`, native UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`. Leave its existing credentials/factor unchanged. Same human may control Management, platform, and both customer mailboxes. These remain different authority namespaces/accounts.

## Local entry point

From the repository root:

```sh
export PYTHONPATH=.:src
PY=/mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python
PG_FIXTURE_BIN=/home/black/.hermes/cache/scratch/bri16.2.DGQrGAFq/pgserver/pginstall/bin
PG_BIN=/home/black/.local/share/bri-tools/postgresql17/root/usr/lib/postgresql/17/bin
PG17_LIB=/home/black/.local/share/bri-tools/postgresql17/root/usr/lib/x86_64-linux-gnu
REFERENCE=/home/black/.local/share/bri-dev-02-am8
STATE="$HOME/.local/state/bri-demo05"
umask 077
mkdir -p "$STATE"
chmod 700 "$STATE"
ops() { "$PY" -B scripts/demo05/operations.py "$@"; }
ops --help
```

Expected: `plan`, `prepare-rollout`, `apply`, `backup`, `rehearse-recovery`, `customer-prepare`, `customer-verify`. Missing cached toolchain: stop and arrange a supported PostgreSQL client; no substitute connection path. Never put credentials/proofs/passwords/TOTP codes in command arguments, chat, HARs, screenshots or logs. Hidden prompts accept only native access tokens and publishable keys, not refresh tokens or administrative keys. Clear the private clipboard afterward. Do not enable TLS key logging.

## 1. Initial platform appointment MUST precede rollout

Use **unchanged** `scripts/demo04/owner-appointment.md` sections A–D and `scripts/demo04/owner_appointment.py`. Its 33-pin rollout SHA remains `4b97b7c46977cbf8e0d72ffbe77c5b7381a7dcda0675e35af965577866b82133`; do not update it to accommodate a later ledger.

The actual Management account must privately reauthenticate in supported Dashboard, identify its signed-in account, observe that account's accepted/current **Owner** row in the project's exact organization, and refresh immediately before consent/permit. This is **manual authenticated UI observation**, not machine-attested reauthentication. A copied roster, DB password, email join, assertion flag or fixture signature is not equivalent. Optional existing Management-bearer read checks do not replace the human observation; no PAT is needed/created.

Only after separately authorizing temporary connection setup, the Owner privately provisions the exact restricted `bri_am7_platform_executor` login described there; no role provisioning is performed by DEMO05. Use the existing permanent native password/TOTP and fresh native AAL2 proof through the ordinary interface; expected pre-appointment workspace denial is not provider-auth failure. Prepare the request-bound 120-second packet, review/approve its exact hash, issue permit as Owner, reverify the original native bearer immediately before executing with the dedicated login, then **always reconcile** through the separate Owner login:

```sh
"$PY" -B scripts/demo04/owner_appointment.py prepare \
  --organization '<privately-observed-organization>' --owner '<observed-Owner-identifier>' \
  --out "$STATE/first-appointment-01"
# After the private Owner review/permit action in the unchanged runbook:
"$PY" -B scripts/demo04/owner_appointment.py verify --packet "$STATE/first-appointment-01"
```

Use the runbook's exact `owner-permit.sql` → dedicated executor `execute.sql` → Owner `reconcile.sql` commands. Existing 0044 enforces the restricted executor, exact single-use request/payload, atomic native/platform/audit/consumption/permit removal and EXECUTE revocation. Reconciliation checks the committed correlated receipt, zero customer access, revokes authority, sets NOLOGIN, terminates sessions and reads retirement back. An ambiguous response is not rollback: **never automatically retry or make a replacement appointment**. For a proven unused request only, use that packet's `cancel.sql`; a committed request must be reconciled, never cancelled.

The rollout wrapper additionally refuses to run until this exact native appointment/audit exists and platform executor LOGIN, sessions, schema/function privileges and all permits have been retired. No later migration can be used to dodge this order.

## 2. Target verification, private backup and isolated recovery

Prepare a mode-0600 libpq service file and private passfile using the existing approved credential store. No credentials in this document. The service must explicitly specify database `postgres`, port `5432`, TLS `verify-full` and an absolute trusted CA path. Allowed target/user pairs are exactly:

* `db.bwqdyibvuecgthtatrtv.supabase.co` / `postgres`;
* `aws-1-eu-west-1.pooler.supabase.com` / `postgres.bwqdyibvuecgthtatrtv`.

No wildcard pooler acceptance, transaction pooler, hostaddr, options, inherited defaults or embedded password. Backup requires the Owner database login above. Configure a **separate** migration service with the same exact endpoint/database/TLS settings and user `bri_migrator` (direct) or `bri_migrator.bwqdyibvuecgthtatrtv` (pooler). `apply` accepts only this existing restricted login; it does not use Owner `SET ROLE` as a substitute for provider-supported migration login authority. Optional absolute `passfile` must be a private owned regular file. The helper validates the service before any connection and clears inherited PG connection overrides in subprocesses. Service credentials establish database connectivity, **not Management Owner authority**. Read-only backup access must itself already be authorized.

```sh
# Prepared and independently qualified PostgreSQL17.12 tools; no install needed.
# ops injects the exact reviewed library directory for this exact binary path.
# For a direct tool invocation, supply that same exact library path explicitly.
env -u SSLKEYLOGFILE -u LD_PRELOAD -u LD_AUDIT LD_LIBRARY_PATH="$PG17_LIB" "$PG_BIN/pg_dump" --version
SERVICE_FILE="$HOME/.config/bri/pg_service.conf"
SERVICE=bri-demo05-owner
ops backup --service-file "$SERVICE_FILE" --service "$SERVICE" \
  --pg-bin "$PG_BIN" --out "$STATE/backup-01"
ops rehearse-recovery --backup "$STATE/backup-01" --pg-bin "$PG_BIN"
```

Expected: private `backup.dump` (**custom-format `--schema=bri --strict-names` application archive only**), `backup.json` (archive SHA, server major, exact ledger, role names, exact `archive_scope` and catalog dependency closure), `ledger.json`; then exclusive `recovery.json` binding that same archive hash and exact app-only scope after successful restoration/readback. It does **not** dump managed `auth`, `storage`, `extensions` or other project schemas. Backup reads the target's `server_version_num` and requires **the same major** from `pg_dump --version` before creating output or invoking a dump. The PostgreSQL17 target therefore refuses cached pg_dump16. Recovery separately checks matching `pg_restore` and `initdb` major before starting its isolated cluster. Prepared17.12 tools and their libpq/OpenSSL/Unix-only recovery qualification are documented in `docs/demo05-pg17-tools.md`; no installation is needed. The wrapper injects only the exact reviewed `PG17_LIB` for the exact prepared17 binary directory and rejects other nonempty `LD_*` settings, alternate/compound library paths and TLS key logging. Cached16 remains for the old disposable fixtures only. Directories 0700, files 0600. No row contents, archive, credentials or provider proofs are printed. Backup does read-only pre/post metadata checks around `pg_dump`; take the backup in a quiesced deployment window. It does not claim an arbitrary concurrent application-data snapshot matches earlier operator observations.

Recovery always starts a **new disposable local cluster on a private Unix socket, no TCP listener**; it has no supplied remote restore DSN. It creates only the selected `bri` namespace in the empty recovery database, then uses a strict `pg_restore --schema=bri` filter, no ownership/ACL replay and NOLOGIN placeholder roles. It verifies the exact ledger, catalog dependency closure and absence of managed provider schemas before emitting the scope-bound receipt, then tears the cluster down. Source preflight rejects catalog-tracked references from `bri` into other application/provider schemas or extension membership before any archive/output creation. `pg_depend` does not exhaustively analyze deferred/dynamic procedural function bodies: pinned source review and the actual isolated application checks remain necessary. On the named prior47 snapshot, actual17.12 recovery verified an application data row, all47 ledger entries and `am7_prefix_matches(true)`, while seeded `auth`/`storage`/`extensions`/`public` provider-only probes were excluded. An added external FK was correctly rejected before dumping.

This proves **bri application archive recovery only**, not restoration of hosted provider services, role passwords, production ACLs, Auth, storage objects or workers. **The Owner must separately establish provider full-project backup/PITR and recovery readiness before schema approval; the app-only receipt is not a substitute.** Do not dump all Supabase-managed schemas and attempt to restore them into this local rehearsal. Missing app dependency closure or failed app restore is a real stop; never produce a success receipt or perform a destructive hosted recovery to get around it. Unset inherited PG settings before this local rehearsal. A failed/incomplete output directory is retained privately; do not reuse it.

## 3. Exact schema plan and apply AFTER explicit Owner approval

```sh
ops plan --ledger "$STATE/backup-01/ledger.json" --reference-root "$REFERENCE"
ops prepare-rollout --ledger "$STATE/backup-01/ledger.json" \
  --reference-root "$REFERENCE" --backup "$STATE/backup-01" \
  --out "$STATE/rollout-01"
```

From the original 33-entry ledger, expected pending sequence is **0048 compatibility first, then 0030 through 0040 in the manifest's order**: 12 files, 45 final ledger rows. `0041` is excluded. The immutable original manifest byte SHA is `7dcd1ca3e9681ce31a9b52e36c31a3f1952b9f14b09f3a0163c873ac1028f393`. Every baseline, supplemental reference and pending source checksum is checked; missing, unknown, duplicate, changed or non-prefix ledger entries stop. Original manifest blocker strings are preserved historical approval/proposal provenance, not a new auth-risk acceptance request.

Packet generation requires the matching private backup hash and isolated-recovery receipt. Review `plan.json`, `apply.sql`, `backup-binding.json` privately. Only after the Owner approves the **schema scope**:

```sh
ops apply --packet "$STATE/rollout-01" --reference-root "$REFERENCE" \
  --service-file "$SERVICE_FILE" --service bri-demo05-migrator --pg-bin "$PG_BIN"
```

The helper validates exact target before connecting, recomputes plan/SQL, displays pending scope/backup digest, requires a fresh manual Dashboard Owner observation and literal `approve schema rollout <displayed-approval-digest>`. This digest binds project, exact plan, SQL bytes, backup metadata and recovery receipt. It is not a machine proof of a real Dashboard session. Cancellation/mismatch performs no database action.

Each file executes using the actual restricted `bri_migrator` login in a runner-owned transaction: exact ledger lock/preflight, original appointment-consumption/native identity/retirement guard, migration role flags/membership checks, source SQL, checksum ledger INSERT, exact postflight and AM7 prefix check, COMMIT. The Owner backup query independently verifies the correlated immutable `platform.am7.appoint` audit before packet preparation; the migration role intentionally is not granted unrestricted audit SELECT. No `SET ROLE` workaround, audit-policy widening, or ownership change is introduced. No transaction or ledger ownership is moved into source migrations. The helper then independently reads the committed exact ledger through a new read-only subprocess. `PASS exact committed ledger postflight` is not hosted runtime enablement. All storage/worker/provider/runtime and reporting/search gates remain separate and unchanged.

Failure stops at the first file. Its transaction rolls back; previous files may already have committed. After an ambiguous response, read the exact current ledger with the target-verified backup command into a **new** private directory, check the exact recoverable prefix, rehearse its backup, then prepare/approve only remaining files. Never remove committed ledger entries, downgrade files, checksum-bless drift, automatically retry the old packet or restore the hosted database as a casual retry mechanism.

### Current hosted-boundary compatibility proposal (45 → 46 → 47)

`scripts/demo05/hosted-extension.json` now lists **two explicit ordered candidates**:

1. `0049_0_hosted_ingestion_compatibility` — owned by the operations package; narrow compatibility predecessor.
2. `0049_hosted_ingestion_boundary` — backend-owned source, untouched by this package.

The predecessor exact-preflights the complete 45-row ledger, pins **all 45 existing checksums including 0048**, and replaces only `bri.am7_prefix_matches(boolean)` with the same owner/ACL. It accepts only recoverable 46-row (itself) and 47-row (itself plus the exact frozen backend checksum) installed prefixes. Its own selfhash is checked externally by the runner/extension, avoiding self-reference. It introduces no role, RLS, other identity-routine or old migration changes.

```sh
ops plan --ledger "$STATE/backup-02/ledger.json" --reference-root "$REFERENCE" \
  --extension scripts/demo05/hosted-extension.json
# Expected from complete45: exactly the two pending candidates above.
# Use that same --extension for prepare-rollout and later customer-prepare.
```

A deterministic **proposal generator**, never an authorization, is available:

```sh
"$PY" -B -m scripts.demo05.operations.hosted_compatibility
```

It reads the current backend boundary bytes and rewrites only the operations-owned predecessor and explicit extension manifest. **Parent must regenerate, review and rerun the focused 47-row qualification whenever backend source changes before freeze**. It is unsafe to update only the manifest's backend hash: the predecessor embeds that same backend checksum. Unknown/drifting files fail plan/source checks instead of being silently blessed. No original 33-pin appointment packet or historical migration is repinned.

The new focused private rehearsal exercises 45 → 46 → 47 through the operations helper, both recoverable prefixes, every historical pin's drift denial, unknown/boundary/self-presence negatives, unchanged existing function definitions except prefix, preserved prefix owner/ACL and predecessor role/membership/RLS invariants. It then executes actual AM7 onboarding, audit rollback, retirement and replay on all 47 rows. Accepted AM8 Ed25519 fixture verification binds the actual full47 ledger and rejects a correctly signed stale45 approval; it does not pretend a fixture signature is real Owner consent.

### Future >0048 transport/storage candidates

Do not amend old pins or silently glob new SQL. `plan`, `prepare-rollout`, and `customer-prepare` accept an **explicit separately reviewed** `--extension <private-reviewed-JSON>`:

```json
{
  "base_manifest_sha256": "7dcd1ca3e9681ce31a9b52e36c31a3f1952b9f14b09f3a0163c873ac1028f393",
  "append": [
    {"version":"0049_example_reviewed_successor","path":"scripts/demo05/migrations/0049_example_reviewed_successor.sql","sha256":"<actual-64-lowercase-hex-source-sha>","source":"repository"}
  ]
}
```

This is schema only, **not an approved candidate or a usable checksum**. Entries must be unique, increasing >0048, repository-contained, exact checksum; extensions cannot replace the original baseline/prerequisite/lane. Only explicit extension entries become known. Unknown later installed rows and checksum drift still stop. A proposed successor must preserve/explicitly qualify AM7 compatibility in its own approved transaction: unchanged 0048 deliberately rejects additional versions, so merely listing a 0049 file is insufficient and postflight fails closed. Qualification and Owner decision for actual new backend SQL belong to the parent/backend workstream. No existing first-appointment packet is repinned.

## 4. Two intended customers: real-mailbox gate, then native AM7 onboarding

Exact mailbox order: `blackravenstudios@outlook.com`, then `ray.fluffy@outlook.com`. No Zilvermeer, no platform customer authority, no mail from this package. **Leave `BRI_CUSTOMER_INVITE_SETUP` default OFF.** The accepted default-off initial-setup UI, explicit Owner authorization of actual account creation/mail/template/origin and actual first-mailbox supervised delivery/setup qualification remain in `scripts/demo04/customer_OPERATOR_README.md`. Fixture tests/roster presence/confirmed-email flags do not qualify real mailbox delivery. Do not enable setup or issue either invitation as an incidental test. Reconcile unexpected existing accounts; never blindly overwrite credentials or resend.

After the separately authorized/qualified invitation/setup path, each account holder performs ordinary fresh password/TOTP sign-in. Two different native subjects are required, neither the platform subject; two humans are not required. No invitation token establishes BRI membership. Use live native AAL2 tokens at hidden local prompts only. The wrapper verifies through the accepted provider verifier and separately binds the provider's current verified user ID and **exact** confirmed email; JWT email claims, user metadata and manual timestamps are not accepted as that binding.

Before the short-lived ceremony, arrange (only with explicit Owner authorization) a **new temporary** dedicated `bri_am7_noordlicht_executor` login using the same restricted setup as the platform executor in the unchanged Owner runbook, substituting only this role name: LOGIN, NOINHERIT, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS, CONNECTION LIMIT 1; private `\\password`; no memberships/table rights/broad routine rights. Configure its exact direct/pooler target privately. Existing 0044 checks effective privileges, including only the accepted exact provider-managed edge. No role is created by the wrapper. Do not reactivate/reuse a retired role without a new explicit temporary-authority decision.

After the exact reviewed schema rollout is complete, capture a new target-verified backup/ledger (e.g. `backup-02`), then:

```sh
ops customer-prepare --organization '<observed-organization>' --owner '<observed-Owner>' \
  --ledger "$STATE/backup-02/ledger.json" --reference-root "$REFERENCE" \
  --out "$STATE/noordlicht-01"
# Include --extension <exact-reviewed-extension> only when that successor is approved/installed.
```

The helper independently verifies the prepared platform proof and both email-bound customer proofs; requires a fresh actual Dashboard Owner observation, explicit real mailbox qualification/operator acknowledgement, exact native admin activation request review and literal `approve Noordlicht native onboarding <request-digest>`; then repeats verification without token substitution. It emits only private `request.json`, `owner-permit.sql`, `execute.sql`, `reconcile.sql`, `cancel.sql`, capped at 120 seconds and all native freshness/expiry windows. No provider/DB write occurs.

Immediately review/refresh the Owner Dashboard view, then perform the separately authorized private SQL sequence using the exact reviewed libpq Owner/executor services (these raw commands do not call the Python service validator; verify the service targets first as in the unchanged Owner runbook):

```sh
PACKET="$STATE/noordlicht-01"
env -u SSLKEYLOGFILE -u LD_PRELOAD -u LD_AUDIT LD_LIBRARY_PATH="$PG17_LIB" "$PG_BIN/psql" 'service=bri-demo05-owner' -X -v ON_ERROR_STOP=1 -f "$PACKET/owner-permit.sql"
ops customer-verify --packet "$PACKET" && \
  env -u SSLKEYLOGFILE -u LD_PRELOAD -u LD_AUDIT LD_LIBRARY_PATH="$PG17_LIB" "$PG_BIN/psql" 'service=bri-demo05-noordlicht-executor' -X -v ON_ERROR_STOP=1 -f "$PACKET/execute.sql"
# ALWAYS use a separate Owner connection for committed reconciliation:
env -u SSLKEYLOGFILE -u LD_PRELOAD -u LD_AUDIT LD_LIBRARY_PATH="$PG17_LIB" "$PG_BIN/psql" 'service=bri-demo05-owner' -X -v ON_ERROR_STOP=1 -f "$PACKET/reconcile.sql"
```

`customer-verify` rechecks **all three original tokens/proofs**, not just the current platform token, immediately before execution. Existing `bri.am7_execute` performs the action-time platform/native session/expiry/known-revocation checks and the exact `onboard` operation for `tenant-synth-noordlicht`. Its accepted 0044 implementation creates/validates the **two explicit admin/emergency-admin accounts**, records verified native TOTP eligibility, activates the tenant, removes its temporary platform membership/activation-role assignments, commits the immutable correlated audit/consumption and retires permit/EXECUTE atomically. No organization/knowledge grants are inferred.

Reconciliation independently verifies exact audit/approval/infrastructure/rollout digests, activation, two exact native active eligible admin memberships, absence of platform memberships/assignments and permit, then revokes remaining authority, sets NOLOGIN, terminates sessions, checks retirement and reads the receipt. `governance_eligible` is used for the Owner readback: `eligible_client_admin()` requires actual native governance context and must not be used as if a bare Owner SQL session were a customer. Test fixtures cover unchanged Zilvermeer across all tenant-scoped relations/views; this is not a claim of hosted execution. The operator must independently verify ordinary native admission/current account state after the real ceremony; no fixture stands in for it.

For **proven unconsumed** attempts only, Owner may explicitly run that exact `cancel.sql`. Committed/unknown outcomes require exact-request reconciliation; no automatic retry/resend/replacement. A failed retirement is a stop. Already-active Noordlicht is not a reason to run `onboard` again; existing accepted AM7/AM8 recovery operations are separate, and this wrapper intentionally does not invent a recovery authority path.

## Verification and remaining real gates

**Current backend0049 is still changing.** The prior23-test full47 result remains evidence for its frozen input only. This app-archive/tool-environment delta deliberately does not regenerate the predecessor/manifest or chase current backend checksums. Parent regenerates once after backend handoff, reviews the final coherent candidate and runs the affected full47 tests then.

The new archive delta can be exercised now against the named prior47 SQL snapshot, without reading the actively changing boundary:

```sh
PYTHONPATH=.:src:tests \
DEMO05_PG17_APP_TEST=1 \
DEMO05_PG17_APP_SNAPSHOT=/home/black/.hermes/cache/scratch/demo05-operations-47-review.rqQ3Hr/export \
"$PY" -B -m unittest test_demo05_operations_archive test_demo05_operations_pg17_archive -v
```

Expected: three scope/tool-environment tests plus two actual PostgreSQL17.12 integration tests; five passed, no provider connection, and both disposable clusters stopped/removed. The integration checks actual app-row recovery, full47 prefix/ledger, absence of seeded provider probes and refusal of a real external FK before any archive. `DEMO05_PG17_APP_TEST=1` is explicit opt-in; a default discovery skip is not qualification. `DEMO05_PG17_APP_SNAPSHOT` must name an exact coherent frozen SQL export; after final backend handoff parent may point it at that newly reviewed export instead. No install or project-venv mutation is required.

For parent’s final coherent-candidate qualification **after** predecessor/extension regeneration:

```sh
# Existing system Python supplies cryptography; existing project site-packages
# supply httpx/psycopg. No dependency installation or project venv mutation.
# Run this aggregate from the exact final reviewed frozen export.
PYTHONPATH=/usr/lib/python3/dist-packages:.:src:tests:/mnt/c/Users/black/Documents/BRS/BRI/.venv/lib/python3.14/site-packages \
DEMO05_PG17_APP_TEST=1 DEMO05_PG17_APP_SNAPSHOT="$PWD" \
BRI_TEST_PG_BIN="$PG_FIXTURE_BIN" /usr/bin/python3 -B -m unittest \
  test_demo05_operations test_demo05_operations_customers test_demo05_operations_postgres \
  test_demo05_operations_extension test_demo05_operations_extension_postgres \
  test_demo05_operations_archive test_demo05_operations_pg17_archive test_demo04_appointment -v
```

The new private integration rehearsal uses unchanged first-appointment SQL, a fresh socket-only PG16 cluster, actual generated rollout/ledger transactions, real `pg_dump`/isolated `pg_restore`, and actual generated onboard/reconcile SQL under separate Owner/executor logins. It checks refusal before appointment, explicit consent denial/no change, exact 45-row rollout/readback, replay denial, onboarding rollback on audit failure, two eligible native admins, no retained platform customer assignments, all tenant-scoped Zilvermeer snapshots unchanged, one-use retirement and exact restored ledger. Native HTTP tests use synthetic signed provider fixtures; no real Owner login, mailbox, provider AAL2 or hosted execution is claimed.

Reuse **unchanged** `/home/black/.hermes/evidence/BRI/DEMO-04-AM7-compatibility/{qualification-summary.json,input-hashes.json,qualification.log}`: 13 selected AM7/AM8 tests passed, zero failures/errors/skips, 45-row fixture ledger, 33 legacy pins and 25 identity routines unchanged except prefix; legacy routine ACLs/roles/memberships/RLS unchanged. That historical bounded suite was inspected, **not rerun**. Its fixture digest labels differ from the production-style ledger byte digest; do not replace the initial 33-pin packet hash with those fixture labels. DEMO05 checks the original manifest and source hashes directly and adds only focused wrapper rehearsals.

Unavoidable live gates: actual Owner Dashboard authority/consent; explicitly authorized temporary connection setup; fresh genuine native AAL2 proofs; actual intended-mailbox delivery/setup qualification and approvals; target-specific backup/provider recovery prerequisites; exact schema decision; independent real committed readbacks/retirement. Existing accepted development authentication latency is unchanged and **not being reopened for acceptance**. Hosted transport/storage/worker qualification and future candidate approval remain separate. No hosted apply, role provisioning, appointment, account mutation, invite/mail or configuration enablement was performed by this implementation.
