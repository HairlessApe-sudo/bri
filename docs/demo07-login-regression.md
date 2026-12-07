# DEMO-07 Checkpoint B login regression — OPEN pending repeated browser acceptance

2026-12-07. No authentication/authorization implementation changed. Runtime configuration corrected; signed-browser lifecycle not yet verified.

## Exact current rejection

Owner's failed attempt is present in existing `[BRI_SESSION_ADMISSION]` output: trace `c0282fa6-6f91-42d9-8879-13cb046cf8de`, build `demo07-session-diag-20261207-1`, stage `guard`, status403, reason `cross-origin`, originMatches/canonical false, backendRequestId null. Endpoint: POST `/api/bri/v1/auth/session`; route handler `proxyRequest`, calling `prepareProxyRequest`, then `assertSameOriginMutation` in `web/src/lib/backend-proxy.mjs`. It throws `BackendRequestError('Cross-origin request denied',403)` because Origin differs from the framework Request URL's origin. This precedes cookie/session lookup and upstream dispatch: neither native admission nor workspace authorization produced this failure.

## Established cause and comparison

Accepted baseline commit `21a8366e2f4bc221c925c1aa089314fc4d952682`; Checkpoint B commit `934b8c0bb1999d39e11e27618d51c109ccb11086`. Session bridge source and exact-origin guard are byte-identical across those commits. The previous working frontend process record (`proc_486b0693d108`) launched Next with `--hostname 127.0.0.1 --port 3103`. During B activation the agent instead used `--hostname 0.0.0.0 --port 3103`. This was an operator/runtime configuration regression, not evidence that the workspace registry or role gates denied access.

Actual credential-free HTTP differential on that failing B runtime, same Host and Origin per row:

- browser localhost:403 cross-origin denial;
- browser127.0.0.1:403 cross-origin denial;
- browser0.0.0.0:401 Authentication required.

The wildcard bind changed the effective origin Next assigned to Request. No request should use0.0.0.0 as a browser workaround. Restoring the previous127.0.0.1 launch while retaining the browser URL `http://localhost:3103` changes the real canonical POST and DELETE from403 to401 without a session. Unrelated-origin POST remains403. No CSRF/origin guard relaxed, Host/Origin forwarded as authority, cookie rewrite or role change.

This explains the present recorded failure. The earlier historical403 is still not established as having the same cause.

## Preservation and effective runtime

Accepted baseline export preserved at `/home/black/.hermes/cache/scratch/bri-authenticated-baseline-21a8366-kukz7mh1/app`; source commit remains in Git/remote. Original backend8000/PID49741 is retained. Current B backend8001/PID64485 has exactly equal existing DATABASE_URL, PGSSLROOTCERT, SUPABASE_URL, publishable key, auth/environment and development-auth values to baseline backend, compared only in memory without disclosing any values. Shared project and restricted credentials unchanged.

All653 tracked regular files in the running reviewed B export were independently compared to its original archive after correction and remain unchanged. Current frontend launch `proc_78320bc66928` uses the same export, public Supabase configuration and backend8001; only hostname changed. Actual listener readback: frontend PID67929 on127.0.0.1:3103; backend PID64485 on127.0.0.1:8001. Public browser URL stays `http://localhost:3103`.

Diagnostic backendPinned=false is an old hardcoded comparison with port8000, not evidence of a wrong project; actual B backend is intentionally8001. Do not infer identity/configuration from that historical flag alone.

## Regression evidence

Added `web/tests/local-origin.test.mjs`: real Next HTTP against actual promoted runtime, with opt-in `BRI_LOCAL_ORIGIN_SMOKE=1`, no credentials/cookies or provider/database writes. Before correction: canonical Session POST and DELETE403 instead of401 (two failing tests); unrelated-origin403 and existing package launcher configuration passed. After changing only runtime hostname: all four passed.

Focused command:

`BRI_LOCAL_ORIGIN_SMOKE=1 node --test web/tests/local-origin.test.mjs web/tests/auth-flow.test.mjs web/tests/session-diagnostics.test.mjs web/tests/workspace-registry.test.mjs web/tests/identity-layout.test.mjs web/tests/platform-account-route.test.mjs web/tests/account-page.test.mjs`

29passed, zero failures/skips. Default offline execution skips three live HTTP probes explicitly; the qualified run above enabled them. Previous negative GET/build checks did not cover canonical mutation origin on the actual promoted launch; do not reuse them as evidence of that boundary.

## Outstanding live acceptance

Owner must perform ordinary password/TOTP admission, reach Overview, switch Platform Administration, open My Account, return Overview, refresh, sign out, then successfully sign in again and repeat navigation/refresh. Correlate each actual Session outcome and protected route results using existing bounded diagnostics. No passwords, tokens, cookies, MFA codes or network exports requested. A single login is insufficient; report partial results separately and retain OPEN status if any stage fails.

Checkpoint C and hosted promotion of B remain on hold. No migration, credential recovery/bootstrap, role modification, customer operation or spending performed. Workspace implementation/security review not repeated.
