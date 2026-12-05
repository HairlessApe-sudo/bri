# DEMO-06R split-custody appointment — prepared, not executed

The existing first-appointment routine and original 33-entry ledger remain unchanged. This corrects operational SQL custody, not database schema or native authorization. Bounded independent review **PASS** for final tree `b6fd257a2f91fcb9266ed6be28a50411ffdd96ac`; report `/home/black/.hermes/evidence/BRI/DEMO-06R/review-appointment-custody.md`. No privileged rearming, permit or appointment execution is authorized by this document.

## Authentication findings and canonical local URL

Use **http://localhost:3103/login**. On the running Next server, an exact-origin, bodyless, credential-free POST from `http://127.0.0.1:3103` to `/api/bri/v1/auth/session` reproducibly returns **403 Cross-origin request denied**. The identical probe using `http://localhost:3103` returns **401 Authentication required**, proving it passes the origin check. This happens before Supabase session lookup and FastAPI admission. The guard was not weakened and no production auth change was made. Existing localhost/127.0.0.1 cookies are different browser-origin state; use a new localhost sign-in, not a copied cookie or token from the old host.

Recovery reconciliation found exactly one new verified TOTP (`95c625b1-8d20-41d9-8aa8-cb0749899954`), old factor absent, unchanged UUID/email confirmation, and fresh password-plus-TOTP AAL2 sessions started at `2026-12-05T12:31:55Z` and `12:35:45Z` with TOTP events at `12:32:07Z` and `12:36:10Z`. The Owner reports the private enrollment ceremony completed its global logout and both tracked refresh denials. These later fresh sessions are not proof that ceremony logout failed. No password or TOTP reset is needed.

The reported Supabase HTTP 403 Session not found is distinct from the reproduced local origin rejection. A rejected revoked browser credential is consistent with the earlier global logout; the precise log entry cannot be assigned to an old/fresh request without its safe timestamp and endpoint. Current session rows establish recent successful fresh authentication, not the validity of every cookie in every tab. Send no token, cookie, request body or HAR to diagnose that log.

The browser's generic active-access message is produced for untyped 403 responses; the exact origin rejection is one established producer. After using localhost, the native identity is still unappointed (zero native mapping/appointment), so actual BRI admission remains a separate expected denial until the ceremony completes.

## Exact custody correction

Existing CLI:

    PYTHONPATH=.:src /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B scripts/demo04/owner_appointment.py prepare --custody restricted-migrator --organization gcqyotxtrpfnghvsdagi --owner blackravenstudios@outlook.com --out <new-private-packet-directory>

Do not run preparation until connections are ready and the reviewed execution scope is approved: the resulting request expires at most 120 seconds after creation. Normal password and verified TOTP must be less than 15 minutes old; exact original bearer is reverified before execution. Use private terminal prompts, never chat. No password, code, seed or bearer is written into packet files.

The original manual Dashboard Owner check and exact hash consent are retained. The request now explicitly binds `permit_issuer=bri_migrator`, `observer=postgres`, `role_administrator=postgres` and `executor=bri_am7_platform_executor` into the infrastructure digest and complete canonical consent. Project/UUID/designation, operation `appoint`, original rollout pin and native execution payload remain fixed.

Nine private files are emitted:

| File | Actual connection | Purpose |
| --- | --- | --- |
| request.json | private local only | Attributable exact manual consent/evidence; no raw bearer |
| custodian-permit.sql | restricted `bri_migrator` | Qualified actual login, real governance fence, existing exact short-lived permit and only two temporary executor grants |
| execute.sql | dedicated `bri_am7_platform_executor` | Byte-identical existing native `am7_execute` handoff; never execute as Owner/migrator |
| owner-disable.sql | authorized `postgres` role administrator | Close LOGIN and terminate remaining executor connections, including after ambiguous execution; no native permit/identity writes |
| owner-observe.sql | authorized `postgres` observer, READ ONLY | Full immutable audit/consumption/identity/grant/no-tenant receipt validation |
| custodian-retire.sql | restricted `bri_migrator` | Real fence; exact consumed-request/digest recheck; revoke only temporary command/schema authority |
| owner-final.sql | authorized `postgres` observer, READ ONLY | Full receipt plus NOLOGIN/no-session/no-command/schema-authority verification |
| custodian-cancel.sql | restricted `bri_migrator` | Real fence; only exact unconsumed request cancellation and temporary grant removal; refuses consumed/other permit |
| owner-cancel-final.sql | authorized `postgres` observer, READ ONLY | No consumed/permit and complete unused-authority retirement |

Custodian qualifications reject wrong `session_user/current_user`, role switching, elevated/inherited flags, wrong connection limit, and all membership edges except the exact provider-managed ADMIN-only edge. Owner observation is intentionally read-only; it does not pretend to take a write fence the Owner cannot execute. Forced-RLS audit visibility stays unchanged; the Owner validates the audit, while custodian retirement rechecks the exact immutable consumption binding. Closing the temporary LOGIN is distinct role administration, not a substitute for fenced grant/permit cleanup.

## Explicit privileged approval required before rearming

The prepared approval scope is ONLY:

1. Rearm the existing retired `bri_am7_platform_executor` with fresh private temporary database credentials, LOGIN, connection limit 1, all existing restriction flags retained, only the unchanged permitted provider edge. Set a 15-minute password-validity deadline and retain mandatory NOLOGIN retirement; password validity alone is not retirement. No initial BRI grants or permit.
2. Prepare private verify-full connections to the exact project as `postgres` observer/role administrator, actual restricted `bri_migrator` custodian, and dedicated executor. Do not copy unrestricted credentials to the runtime or browser. Delete extra private credential copies after reconciliation.
3. Following fresh Dashboard Owner observation and **separate exact request-hash consent**, allow the custodian to issue only the native first-appointment permit and schema USAGE/one existing function EXECUTE for the dedicated executor.
4. Run that existing exact native appointment once, reconcile its immutable audit and native identity, revoke command/schema authority, disable temporary LOGIN and verify no executor sessions. On noncommit, permit cancellation is allowed only for this exact unconsumed request under the same real fence; any ambiguity is reconciled, never retried blindly.

This scope does not include migrations, new permanent grants, customer onboarding/invitations/activation, knowledge permissions, seeding or deployment. It does not appoint the account until the separate hash consent and existing SQL succeed. No second physical person is required; Management Owner identity remains distinct from native Auth identity and database login roles.

## Execution order after approvals and private connections

Use existing qualified PG17 client/loader and private `PGSERVICEFILE` configuration. Exact proposed service names: `bri-demo06-owner`, `bri-demo06-custodian`, `bri-demo06-executor`. These are planned names, not presently provisioned connections. Do not re-enable the old suspended launcher.

1. Prepare the new split packet through the private existing CLI. Read the canonical request; type `approve first platform appointment <actual displayed SHA256>` only if it matches all intended scope.
2. As custodian, apply `custodian-permit.sql`.
3. Run existing `owner_appointment.py verify --packet ...` with the exact original native bearer in its hidden prompt.
4. As dedicated executor, apply `execute.sql` exactly once.
5. ALWAYS close the temporary LOGIN with `owner-disable.sql`, including after a lost response. Then run `owner-observe.sql` without retrying execution.
6. If the exact committed receipt is confirmed, apply fenced `custodian-retire.sql`, then read `owner-final.sql`. Preserve the nonsecret immutable request/audit receipt privately.
7. If the exact receipt is absent, do not assume noncommit. The exact `custodian-cancel.sql` independently refuses consumed requests/another permit; only a successfully cancelled unconsumed request can pass `owner-cancel-final.sql`. Any mismatch/unavailable observation stops with authority closed and journal retained.

Only after final native readback and authority retirement, sign in freshly at localhost with password plus new TOTP. Fresh post-appointment primary/MFA evidence may be required by the existing binding-change cutoff; do not reuse an old session to evade it. Verify the supported platform workspace, not a fictional preview or customer data page.

## Focused actual qualification

`tests/test_demo06_appointment_custody.py` uses a new private socket PostgreSQL cluster and accepted unchanged 33 pinned sources. Its Owner observer is **NOSUPERUSER**, BYPASSRLS plus existing read privilege, with no lock EXECUTE, fence UPDATE or permit INSERT. The actual restricted migrator has only its existing owner custody. Provider membership/grantor semantics are modeled with supported role DDL, not catalog edits.

The focused run plus existing shared CLI regressions passed **14 tests, zero skips**, exit 0. It reproduces the old Owner permission failure; checks wrong-login/role-drift denial; exercises real fenced issuance/cancellation; injects audit failure to prove atomic rollback; rejects changed payload; executes the existing command; models lost acknowledgement without retry; validates independent Owner-only audit visibility; closes/revokes authority; and denies replay. The real split prepare/verify CLI path was exercised with signed fictional provider responses and private output files, not live proof or actual Owner consent. No broad historical suite or hosted write was run.

Initial fixture failures were a provider-bootstrap grantor setup mismatch and an assertion mistaking the explanatory phrase SET ROLE for an actual SQL statement. Both were corrected in the isolated test fixture. A later negative test exposed missing generator-level issuer/designated-user checks; those checks were added before the final green run. No accepted native SQL or original ledger changed.

Final candidate tree is `b6fd257a2f91fcb9266ed6be28a50411ffdd96ac`. After the 14-test green run, a focused CLI regression caught legacy filenames in the split-mode completion guidance; only that static guidance and its assertions changed, and the modified CLI test passed. The SQL/generator bytes were unchanged. The independent reviewer confirmed both snapshots, ran all 14 initial focused tests and the final changed CLI test, and returned **PASS** with no remaining material findings. Neither review nor passing tests authorizes rearming or execution.
