# DEMO-06R authentication blocker — 2026-12-05

## Current decision

Update after Owner log inspection: the Owner confirmed HTTP 400 `invalid_credentials` on the correct project and explicitly authorized an exact-account password reset preserving the UUID, confirmation and verified TOTP. The reviewed private command and reconciliation requirements are now in `docs/demo06-password-reset.md`; the bounded review passed for frozen tree `1688e376e854e601dc076fe41e7246bcc002e98c`. No live reset has yet been performed. The earlier investigation below is preserved as the evidence chronology.

Appointment execution is suspended. **The exact cause of the reported password rejection is not yet established.** No new real password/TOTP attempts, reset, account recreation, factor removal, recovery email or provider-setting change were performed during this investigation. The full success definition remains unmet.

## Temporary authority safely retired

The operator launcher `/home/black/.local/state/bri-demo04/run-appointment-demo06r.sh` now exits immediately with SUSPENDED, before any prompt or SQL. No ceremony process or request-packet directory existed. Owner readback found zero permits, zero consumed appointment requests and zero platform administrators. The executor had LOGIN, connection limit 1 and `rolvaliduntil=NULL`: there was no independent role expiry. The at-most-120-second lifetime belongs to generated appointment requests; no such window had started.

The first attempted retirement transaction invoked the runbook governance lock and failed with SQLSTATE 42501 before changes. Inspection established that `postgres` has schema USAGE but lacks EXECUTE on `bri.lock_user_provisioning_governance()`. No permissions were widened to bypass this. Because no request/permit or grants existed, the unused temporary login was separately retired using the supported `ALTER ROLE ... NOLOGIN` operation, not appointment/table manipulation.

A separate connection confirmed NOLOGIN, no BRI schema USAGE, no `am7_execute` EXECUTE, zero active executor sessions and still-zero permit/consumption/platform counts. Extra private Owner/executor password-file copies were removed; configured services now refer to absent passfiles. The native account/password/TOTP were untouched. Evidence: `/home/black/.hermes/evidence/BRI/DEMO-06R/auth-blocker-retirement.json`.

**Additional appointment blocker:** before future rearming, resolve the supported runbook's Owner governance-lock execution prerequisite under separately reviewed/authorized least-privilege scope. A restored password alone does not close that blocker. No automatic replay, rearming, alternate lock or direct-table workaround.

## Frontend/provider evidence

- Exact frontend origin is `https://bwqdyibvuecgthtatrtv.supabase.co`; `BRI_UI_AUTH_MODE=supabase`; backend origin is loopback port 8000.
- The frontend public key matches the established project public key and is not the admin secret. Public `GET /auth/v1/settings` with that exact key returned 200; email authentication is enabled.
- The actual running login HTML and 17 JavaScript assets were fetched without submitting a form. The auth bundle contains the exact expected origin, expected public key and `signInWithPassword` implementation; no other literal Supabase project appeared in that auth bundle. This rules out a stale/wrong bundle served now, not a separately cached historical browser asset or extension/autofill behavior.
- FastAPI `/live` and `/ready` remain 200. BRI native session admission occurs only after successful provider password/MFA, so an unappointed BRI identity cannot itself cause Supabase's password grant to reject.

Evidence: `auth-blocker-readonly.json` and `auth-bundle-check.json` under `/home/black/.hermes/evidence/BRI/DEMO-06R/`.

## Exact account through supported read-only Auth admin API

`GET /auth/v1/admin/users/0b7ebbdb-dadd-4ede-91df-4cc5243aac80` returned 200 on the exact project, matched `ray@blackravenstudios.nl`, and showed:

- Email/confirmed timestamps: `2026-12-01T09:06:50.0727Z`.
- Email identity provider; non-anonymous account; `banned_until=null`.
- One TOTP factor with verified status; no factor was changed.
- `last_sign_in_at=2026-12-01T09:10:47.927175Z`.
- `updated_at=2026-12-01T09:11:38.977466Z`; no recovery sent timestamp.

Historical AM14 operator evidence explicitly confirms permanent-password establishment, rejection of the old temporary password, fresh permanent-password/TOTP AAL2 proof and logout. That is historical acceptance, not proof today's entered credential matches. A database password hash was not fetched or compared. Current admin lookup cannot tell whether a privately entered password was correct.

A narrow read-only `auth.audit_log_entries` action aggregation for this exact user/email returned no matching entries. It does NOT prove absence of failed attempts: provider Auth request/error logs are a separate observation surface. Seven actual historical `/token` responses and their error codes were not available to the agent; Dashboard Auth logs were not accessed through a new Management credential.

The settings endpoint also reports `disable_signup=false` and `mailer_autoconfirm=false`. The BRI UI offers no public signup, but that is not proof provider signup is disabled. This is a separate production configuration review item; no setting was changed.

## Login request/error inspection and bounded probes

Source `web/src/components/auth-forms.tsx:49–59` invokes installed Supabase SDK `signInWithPassword` with email trimmed and password unchanged. No custom password hash, transformation, FastAPI password check or MFA verification occurs before that provider call. The browser only disables the submit button while an attempt is in flight; on failure it re-enables it. There is no three-failure app counter/cooldown.

Installed-SDK synthetic transport probe passed for provider 400 `invalid_credentials`, 429 `over_request_rate_limit`, and 400 `email_not_confirmed`. All requests targeted exactly `/auth/v1/token?grant_type=password` on the intended project, preserved password bytes, trimmed only the email and made one SDK request per simulated submission. The Node process ran with network permissions denied; no real password request occurred. Probe: `/home/black/.hermes/evidence/BRI/DEMO-06R/auth-request-probe.mjs`.

The initial throwaway mock omitted the response API-version header, so SDK code parsing yielded undefined and an assertion failed. Inspection of installed SDK `src/lib/fetch.ts:100–112` explained the fixture mismatch. Adding the documented-version header to the synthetic response made the diagnostic valid; no application code was changed. Do not treat that initial fixture failure as the user's cause.

Existing `web/tests/auth-flow.test.mjs`: 10 passed, zero skips. This checks error mapping and session/MFA routing, not real provider credential correctness.

Established feedback behavior in `web/src/lib/auth-flow.mjs:31–37`:

| Actual provider outcome | Current browser message |
| --- | --- |
| 400 `invalid_credentials` | Email or password could not be verified. |
| 429 `over_request_rate_limit` | BRI could not verify your sign-in. Sign in again to continue. |
| 400 `email_not_confirmed` | Same generic sign-in-not-verified message |
| Retryable network/provider 5xx | BRI could not verify your sign-in right now. Try again later. |

Thus **429 has no specific cooldown/countdown feedback**, and a generic message can hide rate limiting. This is established as a UI/abuse-prevention gap, not established as the cause of these seven historical failures. No runtime hardening was implemented.

## Required missing observation / shortest safe action

Do not make another attempt merely for diagnosis. Inspect the already-existing failed browser request or historical Supabase Dashboard Authentication logs for the reported time. Return only HTTP status, safe provider `code`/`error_code`, exact on-screen message and approximate time. Never send payloads, headers, tokens, cookies, a HAR or populated Developer Tools screenshots. The agent's clarification request for this information timed out without an answer.

- `400 invalid_credentials`: confirms provider credential/grant rejection, not an MFA/native appointment rejection. Privately verify the intended account and **permanent**, not old temporary or database, password-manager entry; check keyboard layout/autofill without disclosing or resubmitting credentials. Read-only evidence cannot distinguish a mismatched typed/stored password from other provider credential-policy rejection. If the correct permanent credential is unavailable, obtain explicit identity-specific Owner approval for recovery; do not infer reset necessity from seven attempts alone.
- `429 over_request_rate_limit`: wait for the real provider retry deadline and stop attempts. This is not a reason to reset a password. Inspect actual configured limits privately; published defaults are not this project's observed settings.
- Key/config/CAPTCHA/hook/provider/network error: use that exact safe code and timestamp to fix only its proven prerequisite; do not rotate credentials to test a hypothesis.
- Successful `/token` followed by MFA or `/api/bri/v1/auth/session` denial: password was accepted; investigate the later boundary instead. The last-sign-in observation presently shows no new successful password login.

## Recovery preparation — conditional, not approved/executed

A password reset is not yet shown necessary. Existing BRI `/auth/recover` and `/auth/update-password` pages intentionally render RecoveryUnavailablePage; the recovery-binding helper is in-process qualification only. Do not direct the Owner through that UI as if live recovery works, expose a disabled control, or loosen its gates to solve this incident.

If a reset becomes necessary, ask for **separate explicit Owner authorization** to reset only the existing exact Auth UUID while preserving its verified TOTP and all native authorization boundaries. Reconfirm current private mailbox availability; historical administrative email confirmation was not mailbox ownership evidence.

Supported options for that later authorization:

1. Provider recovery email only if mailbox access, sender eligibility/limits, exact redirect allowlist/template and a supported private callback/update path are verified. No email has been sent. Normal BRI recovery UI is not that path.
2. If mailbox recovery is unavailable, narrowly scoped supported Auth administrative `updateUserById` / exact-user admin PUT in an operator-controlled unrecorded local TTY, using the existing server-only administrative key. The Owner enters and confirms a strong replacement password in masked prompts and stores it in their own manager. Only `password` may be sent; no account recreation, email/confirmation/factor changes or direct Auth-table writes. An exact identity read and explicit reset consent must precede the single mutation. Qualify this private operator wrapper before live use; do not copy the existing AM13 initial-preparation script because it can change/enroll factors and intentionally refuses already-prepared accounts.

After an approved reset, separately read back the unchanged UUID/email/verified factor, handle provider sessions through supported methods under the accepted development lifecycle limitation, and demonstrate fresh normal password/TOTP authentication. A provider update acknowledgement is not proof a new login works. No password, code, seed or token enters chat/agent logs/arguments/evidence. Any ambiguous write stops for reconciliation, not automatic retry.

## Resume conditions

Obtain the missing safe failure evidence; resolve its proven cause; verify one ordinary fresh password/TOTP AAL2 session privately. Resolve the real runbook Owner-lock prerequisite without broad privilege substitution. Only then deliberately rearm a newly scoped temporary executor and generate a **new** short-lived request/consent bound to the exact fresh native session. No old request/hash/token is reused. Complete supported permit/execution, independent committed readback and authority retirement before claiming platform authorization. No migrations, customer operations, knowledge grants, seeding or deployment.

## Production requirement recorded

New OPEN release gate: `governance/authentication-abuse-release-gate.md`, indexed in `governance/ownership-and-dependencies.md`. It preserves the Owner's proposed 30s/60s/5m/15m/30m schedule after failures 3/4/5/6/7+, and covers direct-provider/cross-session enforcement, source/account/MFA controls, anti-lockout decisions, generic errors, accessible countdown, private audit and appropriate success resets. It also identifies provider-hook entitlement and direct-endpoint bypass limitations. No broader hardening implementation or provider configuration change occurred.

Official references consulted: Supabase `auth-admin-getuserbyid`, `auth/rate-limits`, `auth/debugging/error-codes`, `auth/passwords`, and `auth/auth-hooks` plus password/MFA verification hook docs. See the production gate for full reference locations. Current deployed limits/hooks remain unverified.
