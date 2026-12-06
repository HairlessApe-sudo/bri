# DEMO-07 Milestone 1 — initial bootstrap operations

Status: IMPLEMENTATION CANDIDATE. Neither installation nor bootstrap is authorized/executed live. Authentication-abuse enforcement is still blocked; the production gate remains OPEN. This is not completion of all DEMO-07 requirements.

Application: http://localhost:3103/login (loopback only). Branch demo/demo-03. Architecture: `docs/decisions/DEMO-07-01-identity-access.md`.

## Exact approval scope to request after review

Approve the new infrastructure trust root (actual project postgres administrative capability, NOT target-user authentication and NOT machine-attested organisation membership), the two-fragment development-only installation extension and one initial bootstrap for:

- Supabase project bwqdyibvuecgthtatrtv; organisation gcqyotxtrpfnghvsdagi; environment development.
- Auth UUID 0b7ebbdb-dadd-4ede-91df-4cc5243aac80; expected confirmed native email ray@blackravenstudios.nl.
- Package digest `3660b2219465175453375b2f1a283609392bf30fe85d879a220666a3653e4a7a`.
- Owner reader SQL SHA256 `9719e8be10cf3cffe87ce18f59185780e2f825ee3367ab1af02d63ebb5ce86bb`.
- Bootstrap SQL SHA256 `9da8f9e38f7af5ddc512b8a3de4a10013e9761788f73a896257f8cd4d315b550`.

No reset, MFA change, customer operation, knowledge grant, other migration, invitation, deployment, expenditure, production use or infrastructure recovery is included. No temporary executor, 15-minute window or target-session extraction is used.

## Agent execution after separate approval (not instructions to run now)

Reuse existing private project-pinned verify-full infrastructure and restricted migration connections; no credentials enter chat, browser, arguments, source or app runtime.

    cd /home/black/.local/share/bri-demo-01
    PYTHONPATH=.:src /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B scripts/demo07/bootstrap.py inspect

Read-only inspect must show no existing/partial installation. Confirm exact current package with `package` and verify reviewed source before installation.

    PYTHONPATH=.:src /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B scripts/demo07/bootstrap.py install --approve-install

This commits the inert Owner-only provider-reader fragment first, then the restricted migrator's installation/command/audit fragment in a separate transaction. No identity or platform role is assigned by install. Existing 33-row historical migration ledger is preserved; extension checksum and random installation UUID are recorded in its own authoritative state. Source is outside generic migration auto-discovery. A failed second stage leaves an inert private reader, not a half-appointed identity. STOP and reconcile; do not blindly rerun install or drop evidence.

Record the actual returned installation UUID (not a secret). Then:

    PYTHONPATH=.:src /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -B scripts/demo07/bootstrap.py execute --approve-bootstrap --installation <actual-installation-uuid> --user 0b7ebbdb-dadd-4ede-91df-4cc5243aac80 --email ray@blackravenstudios.nl

The command assigns once, commits the immutable receipt and consumption, verifies the exact committed target/grant, confirms bootstrap EXECUTE was revoked, revokes the exact reader delegation and verifies that retirement. An uncertain response is STOP; inspect state/audit without invoking bootstrap again. Successful bootstrap is not proof of real browser login.

## Owner's ordinary login

Only after confirmed bootstrap, open a fresh private browser at http://localhost:3103/login. Enter the existing email/password and normal TOTP. No Developer Tools, tokens, terminal ceremony, target consent hash or fresh temporary authority. Verify the supported platform workspace and absence of customer knowledge access. Password/MFA must not be changed for this exercise. No hosted account was modified during qualification.

## Verification limits and follow-through

Qualification uses a fresh socket-only disposable database, actual restricted migration/Owner/application roles, installed historical references, fixture-only provider auth.users and signed synthetic provider responses. It is not a real Supabase password login or a real browser journey. Separate focused review must clear changed privileged boundaries before requesting live approval. New native principal/link/platform grant, audit rollback, duplicate/concurrent denial, exact existing-identity reconciliation, disabled identity, missing MFA, session revocation and no implicit tenant access are covered by focused tests; final results are reported with the reviewed candidate.

Initial checks surfaced a fixture attempting to remove an immutable referenced identity (fixed by retaining its history until disposable teardown), and a duplicate receiving NoDataFound through consumed-row RLS (explicit fail-closed 42501 added). Role revocation correctly invalidates the session and returns 401, not a fabricated account-ineligibility 403; the test was corrected to assert that exact lifecycle behavior. Failed diagnostic runs are not all-green acceptance evidence.

Server-enforced progressive failed-login cooldowns/direct-provider protection are NOT implemented by the feedback changes. Required provider entitlement/configuration and anti-lockout policy decisions are in the ADR and existing production gate. This remains an explicit Milestone 1 gap, not a waiver. Milestones 2 and 3 remain pending successful live platform login and their own focused implementation; existing staged write APIs are not enabled.
