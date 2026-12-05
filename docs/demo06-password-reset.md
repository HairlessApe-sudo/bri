# DEMO-06R authorized exact-account password reset

Scope: Owner-authorized password-only reset of the existing Supabase account. Not an appointment, MFA reset, migration, invitation or deployment.

Project `bwqdyibvuecgthtatrtv`; email `ray@blackravenstudios.nl`; Auth UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`.

The Owner inspected the actual Auth logs and confirmed HTTP 400 `invalid_credentials`. This establishes provider credential rejection for that request, rather than a rate-limit response. It does not disclose why the privately supplied credential differed. The Owner separately authorized this reset. Existing email confirmation and verified TOTP must remain unchanged.

## Private terminal command

Run only after the bounded review of this operator wrapper passes, in your own foreground, unrecorded Ubuntu/WSL terminal (not Hermes, chat, shared session, terminal logger, `tee` or CI):

    cd /home/black/.local/share/bri-demo-01
    env -u SSLKEYLOGFILE -u LD_PRELOAD -u LD_AUDIT /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -IB scripts/demo06/password_reset.py reset

The wrapper requires a real terminal and disables core dumps. It reuses the established frozen AM13 administrative provider transport and masked terminal UI, verifies their checksums, and reads the pre-existing privileged key only inside the operator process. Do not copy the key into commands or the browser. No password/session credential is saved or printed.

1. Review the exact project, email and UUID shown.
2. Generate/store a new unique permanent password in your own password manager: 24–64 printable ASCII characters. Type/paste it twice into masked prompts; spaces are preserved, not trimmed. No credential value goes into chat.
3. Type the exact nonsecret confirmation:

       RESET PASSWORD 0b7ebbdb-dadd-4ede-91df-4cc5243aac80

4. The wrapper repeats exact account/factor and retired-executor checks, writes a private nonsecret attempt marker, and sends **one** supported exact-user administrative PUT containing only `password`.
5. It checks the acknowledgement AND a separate Auth readback against the original UUID/email/confirmation/exact verified factor. It reads only counts of this user's provider sessions/unrevoked refresh tokens. Zero counts are required for success; no direct SQL revocation is performed.
6. A PASS is password-update acknowledgement and account/session reconciliation, **not** a successful password/TOTP or BRI platform login.

Do not run the reset twice. If interrupted, timed out or refused after the attempt marker, keep the chosen new password and journal. The write may have committed; no automatic retry or journal deletion is supported. A successful receipt also blocks another reset. The stdout/stderr are designed to contain only fixed safe status information; nevertheless, do not record the credential ceremony.

Read-only reconciliation command (does not try a password or refresh a session):

    /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python -IB /home/black/.local/share/bri-demo-01/scripts/demo06/password_reset.py status

A status read cannot prove that a password whose update acknowledgement was lost is the stored password. Reconcile the original operation and one explicitly guided normal login; never clear a pending marker to repeat a mutation.

Private nonsecret journal/receipt: `/home/black/.local/state/bri-demo06-password-reset/`. No password hash, password, TOTP secret/code, bearer or refresh token is stored. The journal includes exact original identity/factor identifiers solely for continuity, and is mode 0600 below a mode-0700 directory.

## Session semantics

The supported administrative password update delegates to Supabase's password-update implementation, which invalidates refreshable sessions. Current upstream `adminUserUpdate` calls `UpdatePassword(tx,nil)`, which calls provider logout for all sessions. The deployed result is checked independently by own-user session and unrevoked-refresh counts. If they are nonzero, stop rather than issue SQL deletes or claim complete revocation. Already-issued JWTs can remain usable until expiry under the previously accepted development lifecycle limitation; no new immediate-invalidation guarantee is claimed.

Before preparation, the actual account readback was unchanged since December 1, one verified TOTP remained, and the own-user session/unrevoked-refresh counts were both zero. No real reset has yet been performed by the agent. Provider-controlled password-change notification may occur if configured; the wrapper does not request mail, recovery links or invitations.

## Verify through the actual application

After the terminal reports PASS, use `http://127.0.0.1:3103/login` with the new permanent password and the existing authenticator. Make one ordinary interactive attempt, not a series of guesses. Do not run initial account preparation again: that path can enroll factors and is not this reset.

Success boundaries are distinct:

- Provider password accepted → existing MFA challenge becomes available.
- Existing TOTP verified → provider AAL2 established.
- Native BRI session/platform workspace admitted → requires the still-pending supervised appointment.

A native access denial after successful password/TOTP does not mean the password reset failed. Do not send tokens, codes, cookies or full Developer Tools output. Report only the final safe terminal status and whether password and existing TOTP were accepted. Auth lookup and native readback can then independently reconcile the state.

The appointment launcher remains SUSPENDED, executor NOLOGIN/no rights/no sessions, no permit. Do not reuse the previous launcher or rearm it after resetting a password. The independent governance-lock custody defect must also be resolved through the supported, reviewed operational authority path. Only then generate fresh native proof and new short-lived request-bound consent.

## Qualification

**Bounded independent review: PASS.** Reviewed frozen tree `1688e376e854e601dc076fe41e7246bcc002e98c`; scoped wrapper/test blobs and all three helper pins independently verified. Reviewer ran all 13 offline tests successfully and found no material blocker. Report: `/home/black/.hermes/evidence/BRI/DEMO-06R/review-password-reset.md`. The reviewed wrapper is ready for the explicitly authorized private operator reset; this is not evidence that the reset/login has occurred.

The focused offline module `tests/test_demo06_password_reset.py` currently passes 13 tests, zero skips. Tests cover exact password-only request, wrong identity/confirmation/factor/ban, password mismatch and validation, exact consent, no password normalization, independent readback, session/authority prerequisites, ambiguous-write journal/no retry, non-replay after success and non-TTY refusal. No real password/login attempts are part of the tests. A CLI exit-handling defect was caught and fixed by a failing focused test before any live reset.

Actual read-only `status` returned the exact account/verified factor, retired executor, zero permits/appointments/native links, zero sessions and zero unrevoked refresh tokens. Bounded independent review is a separate release check; its result is retained at `/home/black/.hermes/evidence/BRI/DEMO-06R/review-password-reset.md` when available. Do not infer a review result merely from this path.

## Supported references

- https://supabase.com/docs/reference/javascript/auth-admin-updateuserbyid
- https://supabase.com/docs/reference/javascript/auth-admin-signout
- https://github.com/supabase/auth/blob/master/internal/api/admin.go
- https://github.com/supabase/auth/blob/master/internal/models/user.go

Reused established local helpers are checksum-bound in the wrapper; no production browser/admin API credential or new identity service was introduced.
