# DEMO-02 focused auth/account integration review

Baseline: `33b4699e7b9e993bee6e8e0d166dcaf1d46cf591`, branch `demo/demo-02`. This is a focused local source review, not live identity qualification, broad security acceptance, or appointment approval.

## Account information

`web/src/app/(workspace)/account/page.tsx` now obtains the request's provider-verified user with the existing server Supabase client (`auth.getUser()`). Only ID, email and email-confirmation status are selected into the view. Tokens, SID, user/app metadata, factor records and raw diagnostics are not passed to client components or rendered. React escapes text. Synthetic mode explicitly has no provider identity. Missing user, provider errors and exceptions render a generic unavailable state rather than a fixture identity.

The existing workspace layout remains the admission gate. Identity information does not supply BRI authority; the platform branch still replaces customer child routes with its bounded platform workspace. No profile mutation or account-recovery affordance was added. Password, TOTP and Sign out flows were not modified. Request-local dynamic rendering is explicit.

## Contract mismatch and smallest existing reuse

The inherited frontend calls the server-only `GET /v1/me/workspace` (`web/src/lib/backend-proxy.mjs:188`), and the workspace layout admits only its exact customer/platform response. The DEMO baseline Python app has `/v1/me/tenants` but no `/v1/me/workspace`. Thus valid provider login alone does not make ordinary workspace entry functional. The existing fail-closed frontend behavior must remain; do not infer admission from the provider user, tenant list or a browser-selected role.

The sibling AM8 worktree `/home/black/.local/share/bri-dev-02-am8` already contains the matching minimal implementation, observed as uncommitted changes against `79c9fa9`:

- `src/bri/api/app.py`: `DatabaseProtocol.read_noordlicht_status`; typed authentication outcomes; no-store for workspace replies; fixed bodyless/queryless `/v1/me/workspace` read. Customer admission performs the existing protected tenant transaction; platform admission calls the bounded aggregate reader. The session-start typed failure outcomes match the inherited frontend.
- `src/bri/api/database.py`: `read_noordlicht_status` binds canonical UUIDs and the verified issuer, insists on `bri_app`, sets transaction read-only and a three-second timeout, then calls the existing database function.
- `tests/test_am7_workspace_api.py` and the small remote-auth fixture delta exercise the exact response, verified-context handoff, denial reasons, active session and tenant-operability checks. The matching PostgreSQL test is `tests/test_am7_workspace_postgres.py`.
- Required existing SQL contract: `db/identity_changes/0047_platform_workspace_status.sql`, function `bri.read_am7_noordlicht_status(uuid,uuid,text,uuid)`. This is not a new grant/appointment endpoint. It independently rechecks active native link, principal, platform grant and session, excludes customer membership and unfinished credential operations, and exposes only activation/eligibility enums for fixed synthetic Noordlicht.

**Coordinated extraction completed:** only the reviewed AM8 app/database read-support hunks and focused API/neutral-session-refusal tests were extracted. The three changed tracked Python files are byte-identical to their AM8 source, and the workspace API test is copied exactly. No scripts, migration lanes, appointment commands, SQL files, or unrelated backend changes were imported. DB0047 is reported installed by the parent; no persistent database was contacted. Missing SQL support still fails unavailable, never falls back to elevated reads.

## Local HTTP transport delta

The parent-owned `backendOrigin` change permits HTTP only with `NODE_ENV=development`, no truthy `VERCEL`, and an exact loopback hostname (`127.0.0.1`, `localhost`, `[::1]`). Existing URL validation rejects credentials, paths, query/hash and trailing-dot aliases; non-loopback HTTP remains rejected and production requires HTTPS. No TLS certificate validation was disabled. The focused transport test checks local acceptance and production/Vercel/remote/credentialed-origin rejection. Loopback-only server binding remains necessary.

## Exact remaining owner action (not executed or authorized)

The existing appointment command is `bri.am7_execute(request uuid, submitted jsonb)` with operation `appoint`, invoked only through restricted `bri_am7_platform_executor`, after separately authorized exact Owner consent/custody and the one scoped permit. Its payload contains only `operation` and `platform` verified proof; the intended native Auth user is exactly `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`. That UUID is not a Management Owner ID and naming it is not consent or proof of a fresh native session. Existing native issuer/password/TOTP/session evidence must be verified by the accepted boundary, never synthesized or exposed.

This action creates only the first native platform principal/link and active platform grant; it does not activate a tenant, appoint customer administrators, or grant customer memberships. Existing routine consumes the permit and records correlated immutable audit evidence; authoritative readback and executor retirement are required. The AM8 live path explicitly remains HOLD; fixture commands are not a live execution recipe. No password/MFA change, appointment, permit, hosted mutation, migration, SID sealing, AM15, or risk approval was performed.

## Local verification

- `node --test tests/account-page.test.mjs tests/auth-flow.test.mjs tests/backend-proxy.test.mjs tests/demo-transport.test.mjs`: 29 passed, 0 failed, 0 skipped.
- `./node_modules/.bin/tsc --noEmit`: exit 0.
- New account tests execute the transpiled actual async page and React server renderer with an injected provider boundary: verified safe fields, synthetic no-call behavior, missing user/provider errors/exception redaction.
- Backend extraction RED: existing workspace API tests returned 404 and the missing typed mapping outcome failed before implementation. After exact extraction: 46 focused API/session/identity unit tests passed.
- Frozen qualification: `/home/black/.hermes/cache/scratch/demo02-wp2-frozen-_rsyedas`, file manifest `owned-sha256.json`. The snapshot uses exact DEMO candidate `src` and focused tests, with existing AM8 PostgreSQL fixtures/scripts/SQL copied into scratch only. No AM8 migration/appointment support was added to the product tree.
- Final frozen run: `unshare -Un --map-current-user env -i HOME=/home/black PATH=/usr/bin:/bin TMPDIR=/home/black/.hermes/cache/scratch PYTHONPATH=.:src:tests BRI_TEST_PG_BIN=/home/black/.hermes/cache/scratch/bri16.2.DGQrGAFq/pgserver/pginstall/bin /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B -m unittest -v test_am7_workspace_api test_remote_auth_api test_database_sessions test_database_identity test_am7_workspace_postgres`: **49 passed, 0 failed, 0 skipped** in PostgreSQL 16.2 with external network unavailable and private Unix sockets only.
- The three existing PostgreSQL cases exercise signed native fixture JWTs through the actual token verifier, restricted `bri_app` adapter, fixed platform SQL aggregate and ordinary HTTP endpoint: both platform/customer admission, inactive session, wrong issuer/actor, denied direct relations, suspended platform grant, not-activated status, and eligibility loss after provider-negative replacement evidence. Fixture provider transport is in-process; this is not hosted provider continuity or browser qualification.
- Initial diagnostic attempts: generic Hermes Python lacked `psycopg`, resolved by using the existing project venv; `unshare -Urn` mapped UID to root and initdb refused, resolved with `--map-current-user`. The final command above completed with no skips/errors.
- No hosted call or persistent migration was made. Parent owns UI/browser checks.
