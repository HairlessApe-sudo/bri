# DEMO-06R exact-account TOTP recovery

2026-12-05. Project `bwqdyibvuecgthtatrtv`, existing account `ray@blackravenstudios.nl`, UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`.

## Authorization and actual state

The Owner identified an incorrect password-manager username as the original sign-in problem and reports password authentication now succeeds. The existing account has not been recreated.

Read-only preflight unexpectedly found an existing AAL2 session bound to the old factor, with password and TOTP events today. That evidence was reported before mutation. The Owner then explicitly reaffirmed: **replace the factor anyway; the existing authenticator is unavailable/untrusted**. This additional confirmation is the basis for removing a factor that the provider had recently accepted.

Only obsolete verified TOTP `270a83e9-2f67-4f42-af0b-8de70861dc26` was removed using the supported exact-user administrative factor endpoint. HTTP 200; independent factor inventory is empty and the exact UUID/email/confirmation timestamps are unchanged. No password/account/confirmation update was sent. No other enrolled factor existed. No seed, QR, bearer or code was displayed to the agent.

The existing provider session was downgraded from AAL2 to AAL1, not globally revoked. One refreshable session remained on immediate readback. **Global logout is pending completion of the private enrollment ceremony below.** Do not describe recovery, new MFA verification or all-session retirement as complete yet.

Evidence: `/home/black/.hermes/evidence/BRI/DEMO-06R/totp-recovery-preflight.json`, `totp-removal-receipt.json`; private durable attempt and removal receipt: `/home/black/.local/state/bri-demo06-totp-recovery/`. No automatic DELETE retry.

## Run the unchanged qualified private enrollment tool now

Use your own foreground, unrecorded Ubuntu/WSL terminal, with no shared screen, terminal logger, `tee`, agent execution or browser console. Do not paste passwords, codes, seeds or tokens into chat.

If needed, show **only the public publishable key** locally (not any privileged key):

    /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -IB -c "from dotenv import dotenv_values; print(dotenv_values('/home/black/.local/share/bri-demo-01/web/.env.local', interpolate=False)['NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY'])"

Then run:

    env -u SSLKEYLOGFILE -u LD_PRELOAD -u LD_AUDIT /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -IB /home/black/.hermes/evidence/BRI/DEV-02-AM13-prep/prepare.py --resume /home/black/.hermes/evidence/BRI/DEV-02-AM13.SFj6YY23/roster.json ray@blackravenstudios.nl

At the prompts:

1. Verify the exact project, email and UUID. Enter `PREPARE` at the masked confirmation prompt.
2. Supply only the pinned project's `sb_publishable_...` key, never `sb_secret_...`, a Management key or a service-role key.
3. Enter the **current permanent password** privately. `--resume` does not rotate it or try the obsolete password.
4. Add a new authenticator entry using the new secret shown only on the private terminal's temporary alternate screen. It is not the obsolete enrollment secret. The historical tool uses the AM13 label; label the account clearly in your authenticator so it is not confused with other accounts.
5. Enter the new authenticator's first code in its masked prompt. The tool challenges/verifies and checks the exact new factor through provider readback.
6. The tool then performs a distinct normal password sign-in. Wait for the next authenticator interval and supply a **fresh different code** when asked. It verifies a separate password-plus-TOTP AAL2 session.
7. On success it requests supported **global logout**, confirms denial of both tracked ceremony refresh tokens, and retains no session. This also handles the earlier browser session; independent own-user session/refresh counts can then verify the final result.

No enrollment secret/token file is produced. The temporary seed screen is cleared. Do not take a screenshot, save a terminal transcript, export a HAR or send the populated terminal to the agent. Python cannot guarantee wiping in-memory secret strings; terminal privacy remains an operator prerequisite.

**On any STOP/interruption, do not automatically rerun enrollment.** A new factor or verification may already have committed. Keep the authenticator entry you just created. Report only the safe final status/stage; the agent must first inspect exact factor and session state. The tool attempts local cleanup for sessions it bound; that is not proof every pre-existing session was globally retired after a failure.

## Verification boundaries

New-factor enrollment, fresh AAL2 and global logout are **not yet demonstrated** in this recovery. The unchanged helper was previously qualified; its current hash and exact roster were checked before the administrative removal. Its CLI help was exercised without credentials. Two focused existing verifier tests passed: AAL2 plus TOTP-method requirement and current verified-factor requirement. No broad historical suite or new MFA implementation/review was introduced.

After the operator's completion, independently verify: exactly one new verified TOTP, old ID absent, unchanged account/confirmation, no temporary executor authority, no BRI appointment, and final provider session/refresh counts. Do not retrieve factor secrets or tokens. The safe terminal output must separately establish the distinct-session AAL2 proof and global logout/refresh-denial result; factor inventory alone does not establish a successful code challenge.

After confirmed completion, use `http://127.0.0.1:3103/login` with the current password and the newly enrolled authenticator. Provider password/MFA success remains separate from BRI native platform authorization. A native denial is still expected until a separately authorized appointment is completed. This recovery request authorizes no appointment.

## Protected access and session limits

Normal BRI backend MFA checks remain unchanged: current provider acceptance, current verified TOTP, AAL2 and TOTP assurance evidence, then native identity/session/authorization. During the no-factor interval these checks fail closed; this account also has zero native identity links/appointments. Enrollment/authentication pages are not protected product access. No synthetic bypass or browser fallback was enabled.

Existing access JWTs can outlive provider session downgrade/logout until expiry under the accepted development limitation. Do not claim instant cryptographic invalidation of every issued token. The live current-factor/native checks remain required and no production security gate is waived.

## Governance custody investigation

The appointment executor remains NOLOGIN, without BRI schema USAGE, `am7_execute` EXECUTE or active sessions; no permit/consumption/native link exists. Its launcher is still SUSPENDED.

Independent read-only connection as the **actual restricted `bri_migrator` login** confirmed its exact restricted flags/connection limit and only the permitted provider membership edge. It already has lock EXECUTE, fence UPDATE, prefix EXECUTE, permit INSERT/DELETE and command grant-option authority; existing forced-RLS policies cover its fence/permit custody. No privileges were added and the governance lock was not invoked. Evidence: `/home/black/.hermes/evidence/BRI/DEMO-06R/governance-custodian-readonly.json`.

The defect remains operational routing: existing Owner packet SQL assumes privileges the real `postgres` observer lacks. A reviewed split-custody packet must preserve human Owner consent, use actual restricted object-owner custody for fence/permit/grants, retain the dedicated executor, and separately reconcile/retire. Neither `SET ROLE`, a broad grant nor bypassing the real fence is acceptable. See `docs/demo06-governance-lock.md`. No implementation or execution of that correction is authorized by this recovery request.

## Supported reference implementation

Administrative factor list/delete contract: installed Supabase auth-js `GoTrueAdminApi._listFactors/_deleteFactor`, and the existing BRI provider-MFA wire contract. The native application's MFA-admin transport remains disabled; it was not enabled to perform this infrastructure-Owner recovery. Administrative removal used the already qualified fixed-host server-only AM13 transport, not browser admin credentials. Current upstream `adminUserDeleteFactor` records removal and downgrades sessions; it is not equivalent to global logout.

Public sources: https://supabase.com/docs/guides/auth/auth-mfa and https://github.com/supabase/auth/blob/master/internal/api/admin.go . No provider setting, migration, invitation, activation, knowledge grant, seed or deployment was changed.
