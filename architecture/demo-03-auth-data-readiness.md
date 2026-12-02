# DEMO-03 restricted database and authentication readiness

Scope: branch `demo/demo-03`, backend baseline `baafe38fdf4949065ef8f5eee02f808329f4ce92`. No UI/auth-flow/app code changed by this workstream. No hosted writes, migrations, grants, permit issuance, appointments, credential changes, native-session creation, provider login, owner connection or lifecycle waiver occurred.

## Actual designated database read-only result

`/mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B scripts/demo03_readonly_readiness.py --project bwqdyibvuecgthtatrtv --sql-reference /home/black/.local/share/bri-dev-02-am8/db/identity_changes`

Completed exit **0** against project `bwqdyibvuecgthtatrtv`, PostgreSQL **17.11**. Existing root `.env.local` was loaded only in process. Connections used the existing `bri_app` and `bri_migrator` credentials, exact host/project pinning, `verify-full` with `/mnt/c/Users/black/Downloads/prod-ca-2021.crt`, no TLS key logging and read-only transactions. No owner credential was used.

- Actual application role/session user: `bri_app`; no elevated role flags, inherited role memberships or bypass-RLS authority.
- Unbound identity/principal/platform-membership/tenant-membership/session queries returned zero. These are **RLS-filtered observations, not proof of global absence**.
- The installed fixed status reader returned **zero rows** for an unbound synthetic identity/session. Direct reads of `client_activation`, `governance_eligible` and `am7_permit` were denied. App has the bounded status-reader privilege and lacks `am7_execute` privilege.
- Restricted migrator read verified **33 ledger checksums**: 29 match this DEMO checkout, and 0044–0047 match the explicitly named AM8 supplemental SQL reference. No missing or mismatched checksums. Supplemental SQL was not imported into product or applied.
- Catalog lists **58 tables**, including ledger; every nonledger table has RLS and FORCE RLS.
- Global absence of native links, grants and sessions was **not refreshed**. AM10's preserved owner snapshot is historical evidence only. A restricted unbound read must never be reported as a current global-empty finding. No need was established to repeat native Auth admin account checks; existing prepared state was preserved.

Machine-readable result: `/home/black/.hermes/evidence/BRI/DEMO-03-auth-data/restricted-readiness.json`. Offline diagnostic guard tests: **6 passed**, exit 0 (`PYTHONPATH=.:src:tests /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B -m unittest -v test_demo03_readonly_readiness`); wrong project, owner role, lookalike pooler, TLS disable and URL options are rejected before any connection. The explicit connection configuration is checked for verify-full and default read-only. Run this assertion-based diagnostic with ordinary Python, never `python -O`.

## Exact remaining authentication/provisioning action — not authorized or executed

The smallest existing platform appointment is one operation `appoint` through **0044** `bri.am7_execute(request uuid, submitted jsonb)` using the restricted **`bri_am7_platform_executor`**, not `bri_app` or owner impersonation. Payload has exactly `operation` and `platform`; the latter is verified native issuer/user/session/password/TOTP/expiry/token-digest proof, not browser claims or manually invented timestamps. Designated native Auth UUID retained from DEMO-02: `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`; this is not a Supabase Management Owner identity.

Prerequisites remain separate: exact project/ledger custody, qualified real Management Owner namespace and fresh action-bound Owner approval, current verified native password+TOTP/session continuity, explicit user execution authorization, and one exact short-lived scoped permit. Existing AM8 `am8_appointment.py` and `am7_bootstrap.py` are **offline fixture-only**, not a qualified live ceremony. Do not copy fixture commands as live recipes or build a permanent appointment subsystem to bypass this gap. User authorization is still required; routine availability is not authorization.

The appointment creates only a native platform principal/link and active platform grant. It does **not** activate Noordlicht, appoint customer administrators, or grant customer memberships. After a separately approved execution: verify correlated immutable receipt/audit and exact authoritative state, retire executor/permit authority, then verify ordinary native session and workspace admission. Customer access additionally needs the separately approved existing onboarding operation and its two distinct eligible customer accounts; platform appointment alone is insufficient. No lifecycle controls are waived.

## Private signed full-path fixture

Frozen snapshot: `/home/black/.hermes/cache/scratch/demo03-auth-frozen-d0bizpwq`. Exact current DEMO `src` and tests were copied; previously preserved AM8 SQL/test helpers remain **scratch-only**. Final comparison found no Python source delta between frozen `src` and current DEMO source. Evidence includes a full SHA-256 manifest and the exact additional test file.

Command, from the frozen snapshot:

```sh
unshare -Un --map-current-user env -i HOME=/home/black PATH=/usr/bin:/bin TMPDIR=/home/black/.hermes/cache/scratch PYTHONPATH=.:src:tests BRI_TEST_PG_BIN=/home/black/.hermes/cache/scratch/bri16.2.DGQrGAFq/pgserver/pginstall/bin /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B -m unittest -v test_demo03_signed_path.SignedNativePath.test_signed_native_session_customer_request_and_wrong_tenant_denial test_am7_workspace_postgres
```

**4 passed, 0 failed, 0 skipped**, exit 0. External networking unavailable; PostgreSQL **16.2**, private Unix sockets. Added diagnostic test executes the actual verifier using signed fixture tokens and in-process provider signature validation, then real HTTP `POST /v1/auth/session` **201**, confirms native session persisted, and ordinary `GET /v1/me/workspace` **200** customer admission. The same verified identity reads only its tenant through the protected database boundary; a direct wrong-tenant protected transaction raises `ProtectedAccessDenied`. Existing three tests additionally cover platform/customer admission, native-session inactivity, fixed status aggregate, direct relation denial, wrong issuer/actor, suspended grant and quorum changes. Wrong-tenant assertion is at the protected DB boundary, not a purported tenant-selecting HTTP endpoint.

This proves fixture integration, **not held/live identity qualification, deployed provider continuity, real login, browser access, or appointment approval**. Initial diagnostic assumptions were corrected without changing app behavior: session creation is 201 (not 200), and guessed tenant-prefixed routes do not exist; node reads also require a distinct organization permission not implied by the bootstrap admin fixture. The final test uses the actual accepted workspace route plus the independent guarded tenant boundary.

Evidence directory: `/home/black/.hermes/evidence/BRI/DEMO-03-auth-data/`. Parent owns staging/commit and all UI/browser/deployment verification.
