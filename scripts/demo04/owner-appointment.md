# DEMO04 — supervised one-time Owner appointment

**Prepared, not executed.** Python verifies/readies a private packet; only the Owner's subsequent explicit SQL actions can issue/execute a permit. No hosted writes, permissions, PATs, migrations or credentials were changed by this work. This is not a permanent appointment subsystem.

Fixed target: project `bwqdyibvuecgthtatrtv`, database `postgres`, issuer `https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1`, operation `appoint`, native UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80` (prepared `ray@blackravenstudios.nl`). **Leave that user's permanent password and existing TOTP unchanged.** No customer access is appointed.

## A. Owner's private Dashboard check

1. In the supported Supabase Dashboard, sign out/in or reauthenticate the existing **Management** account with its normal credentials/MFA. Do this yourself; no passwords, tokens or TOTP codes in chat, arguments or logs. Do not create a PAT.
2. Identify the signed-in account in the account menu. Navigate to the organization containing the exact project above. In **Organization settings → Team**, inspect that same account's accepted/current membership: it must be **Owner**, not Administrator/Developer/invited. Check the project belongs to that organization. Refresh immediately before consent and permit issuance; stop if authority changes.
3. Record the exact organization slug and observed signed-in account identifier privately. This is **manual observation of an authenticated provider UI**, not machine-attested reauthentication. A DB-admin password, copied roster, assertion flag or email-to-role join cannot replace it. The same human may control Management and the designated native identity; no second Owner/person is required.

An **already existing** supported Management bearer may additionally be supplied at the hidden prompt. It triggers documented GETs of `/v1/profile`, `/v1/projects/{ref}` and `/v1/organizations/{slug}/members`: exact `gotrue_id`/`user_id`, project/org and one `Owner` row must match. In that mode `--owner` is the exact Management ID, not an email. Denial, mismatched namespace, pagination, duplicate or downgraded role stops the attempt; there is no fallback after API failure. No genuine Management bearer/namespace was qualified by the fictional tests. The supported manual Dashboard observation remains required and works without a PAT.

## B. Temporary executor: pending Owner action, not already provisioned

An implementation-time **read-only** catalog lookup found no `bri_am7_platform_executor` role. The installed routine naming it does not provision it. The Owner must arrange this exact restricted temporary login privately; packet issuance fails without it.

**Order:** this one-time packet pins the current 33-row rollout. Complete and retire the first appointment before any separately approved ingestion-lane migration. The expanded 45-row ledger has passed bounded private AM7 operation checks, but this packet intentionally refuses a different rollout. Do not edit its digest pin or reuse an earlier signed receipt; a later ceremony needs the exact separately qualified installed-rollout evidence.

The current WSL shell has no `psql` on PATH. The already exercised client is available without installing another dependency:

```sh
export PATH="/home/black/.hermes/cache/scratch/bri16.2.DGQrGAFq/pgserver/pginstall/bin:$PATH"
command -v psql
```

If that cached toolchain has been removed, stop and arrange a supported PostgreSQL client rather than running a substitute SQL path. Configure private libpq services `bri-demo04-owner` and `bri-demo04-executor`. Pin database `postgres`, TLS `verify-full` with the trusted existing CA, and either:

- Direct host `db.bwqdyibvuecgthtatrtv.supabase.co:5432`, users `postgres` / `bri_am7_platform_executor`.
- Exactly `aws-1-eu-west-1.pooler.supabase.com:5432`, users `postgres.bwqdyibvuecgthtatrtv` / `bri_am7_platform_executor.bwqdyibvuecgthtatrtv`.

Verify these non-secret identifiers before connecting. Keep credentials in the private credential store/passfile, never DSNs/passwords in command arguments. **Only after the Owner authorizes this temporary setup**, their private interactive console may run:

```sh
psql 'service=bri-demo04-owner' -X -v ON_ERROR_STOP=1
```

```sql
CREATE ROLE bri_am7_platform_executor LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 1;
\password bri_am7_platform_executor
```

`\password` prompts privately for the **new temporary executor role**, not the native account. Configure the private executor passfile/service accordingly. If the role exists, inspect it instead of resetting it. Grant no memberships, table rights or broad function rights. The accepted routine independently rejects unexpected effective privileges; only the exact provider-managed `postgres` ← `supabase_admin` edge is allowed. Do not weaken that check or remove provider-managed memberships to force execution. If provider role administration creates a different edge, stop before a permit and have the Owner correct only its own temporary-role configuration.

These are **future Owner-write instructions**, not actions taken by the agent. If the Owner does not authorize temporary connection authority, no appointment runs.

## C. Native proof, exact approval, private packet

Use the existing project Python environment with `httpx`/`psycopg`. From repository root:

```sh
umask 077
mkdir -p "$HOME/.local/state/bri-demo04"
chmod 700 "$HOME/.local/state/bri-demo04"
PYTHONPATH=.:src /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B scripts/demo04/owner_appointment.py prepare \
  --organization '<exact-Dashboard-organization-slug>' \
  --owner '<privately-observed-Owner-account-identifier>' \
  --out "$HOME/.local/state/bri-demo04/appointment-<new-local-label>"
```

Authenticate with the prepared account's existing password/TOTP through the ordinary login interface. Before appointment, **BRI workspace/native-session admission may still be denied; that is expected and is not proof the provider password/TOTP failed**. The packet needs the fresh provider AAL2 session, not a pre-existing BRI platform appointment. Obtain its current AAL2 access token from the successful provider MFA verification response in your private browser/devtools and paste it **only into the hidden local prompt**. Supply the project's publishable key, not an admin secret. Clear the clipboard afterward; do not export browser logs, save a HAR, or record the populated developer tools. The script does not perform login, generate a TOTP or accept refresh tokens.

The existing live `/auth/v1/user` verifier checks the exact bearer, verified current TOTP/AAL2, issuer/sub/SID/exp/iat. The packet adds exact designation, structured password/TOTP times (password age <15 minutes; password ≤ TOTP ≤ now), token SHA-256, and repeat provider verification after Dashboard observation and consent. No refresh substitutes approved evidence.

Perform section A at the Dashboard prompt. Review the displayed canonical request: random request/challenge, Owner/manual provenance, exact operation/project/database/executor/native UUID/SID, proof times/token digest, pinned accepted ledger/infrastructure digests and expiry. The Owner types the displayed literal **`approve first platform appointment <canonical-request-SHA256>`**. Cancellation, mismatch, expiry or failed provider recheck emits no packet. This is real **manual Owner approval**, not an offline signature claimed as real Owner proof.

A new mode-0700 directory contains mode-0600 `request.json`, `owner-permit.sql`, `execute.sql`, `reconcile.sql`, `cancel.sql`; no bearer/password/code. Retain `request.json` privately: its approval digest is stored with consumption. Validity is at most 120 seconds, capped by native expiry/password freshness. Have commands ready; never edit/extend expiry.

## D. Owner permit → executor → committed readback/retirement

Review generated SQL against the displayed canonical request and retained approval. Refresh the authenticated Dashboard Owner view again. Then the Owner/operator runs:

```sh
PACKET="$HOME/.local/state/bri-demo04/appointment-<new-local-label>"
psql 'service=bri-demo04-owner' -X -v ON_ERROR_STOP=1 -f "$PACKET/owner-permit.sql"
PYTHONPATH=.:src /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B scripts/demo04/owner_appointment.py verify --packet "$PACKET" && \
  psql 'service=bri-demo04-executor' -X -v ON_ERROR_STOP=1 -f "$PACKET/execute.sql"
# ALWAYS reconcile, including when the executor response was lost:
psql 'service=bri-demo04-owner' -X -v ON_ERROR_STOP=1 -f "$PACKET/reconcile.sql"
```

Permit SQL checks the exact 33-entry accepted 0001–0029 + 0044–0047 ledger, restricted executor, no existing appointment/permit and deadline under the existing governance fence. It grants only schema USAGE/existing routine EXECUTE and one exact short-lived permit. `verify` rechecks the **original** native bearer/proof immediately before execution. The dedicated login—not `SET ROLE`—runs existing `bri.am7_execute(uuid,jsonb)` in READ COMMITTED. Its exact OID/rights/payload/request/freshness/single-use checks and atomic native-link/platform-grant/audit/consumption/permit-removal/EXECUTE-revocation remain unchanged.

Reconciliation independently verifies the committed request/audit/approval/infrastructure/rollout digests, exact native active platform identity, no tenant memberships/role assignments, and missing permit. It retires remaining schema/function authority, sets executor `NOLOGIN`, terminates residual sessions, then verifies retirement and reads the immutable request/audit receipt. Preserve that receipt privately. **Missing response is not rollback: never automatically retry or prepare a replacement appointment.**

If reconciliation finds no exact committed receipt, inspect the same request as Owner. For an **unconsumed** request only:

```sh
psql 'service=bri-demo04-owner' -X -v ON_ERROR_STOP=1 -f "$PACKET/cancel.sql"
```

Cancellation refuses consumed requests/another permit, removes only this exact unused permit and retires the executor. Inconsistent readback or failed retirement is a stop, not permission to retry. Once an unused attempt is cancelled/retired, a new attempt requires a genuinely new Owner ceremony.

## Verification / remaining action

```sh
PYTHONPATH=.:src:tests BRI_TEST_PG_BIN='<existing-private-PostgreSQL-bin>' \
  python -B -m unittest test_demo04_appointment test_demo04_appointment_postgres -v
```

Fictional signed-provider tests plus a new private socket PostgreSQL cluster exercise the generated SQL as-is against read-only accepted migration references, separate Owner/executor logins, altered-payload denial, complete rollback at a failed audit insertion, committed readback, replay denial, unused-permit cancellation and retirement. They do **not** prove a genuine Owner login/consent, hosted appointment or OS credential isolation. No historical qualification suite or held AM15 code is loaded.

Ordinary authentication is unchanged: live provider/current verified TOTP, native active account, exact application session/operation checks, known-revocation barriers and original-session eight-hour cap remain. The accepted development detection latency does not require another acceptance or sealed mechanism. **Remaining action:** the Owner's private Dashboard/temporary-authority/consent/execute/reconcile sequence above.
