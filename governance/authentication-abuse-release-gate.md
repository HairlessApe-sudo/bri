# Production release gate: authentication abuse prevention

Status: **OPEN — blocks commercial/production release.** Recorded by explicit Product Owner requirement during DEMO-06R authentication diagnosis on 2026-12-05. This is separate from, and does not replace, A15/A18 or any existing release gate. No implementation, provider setting change, paid plan or migration is authorized by this document. Current private development authentication is not represented as hardened.

## Required policy, awaiting implementation approval

Cooldown begins after three consecutive failed password attempts. Proposed schedule supplied by the Owner:

| Consecutive failure | Cooldown after that failure |
| --- | --- |
| 1–2 | No progressive cooldown; ordinary source protections still apply |
| 3 | 30 seconds |
| 4 | 60 seconds |
| 5 | 5 minutes |
| 6 | 15 minutes |
| 7 and subsequent | 30 minutes |

Use a server-authoritative `retry_at`/`Retry-After`, not a browser timer as enforcement. State must be shared, atomic, durable across process restarts/replicas and bounded in retention/cardinality. Separate failed credential verification from a blocked request, provider/network failure, malformed request or native BRI authorization denial. A request rejected during cooldown must not increment the failure stage or keep extending the deadline. The failure causing cooldown is counted once; the next eligible genuine failed verification advances the next stage. Failure-window expiry/decay, reset definition, source budgets and whether valid proof can bypass account-level cooldown require explicit Owner decisions before implementation.

Full successful authentication must reset the applicable consecutive-failure counters; use current password plus mandatory verified TOTP as the full success boundary. Do not let an AAL1 attempt, provider token refresh, unrelated account success, client-reported success or native-session retry clear other-account/source-wide abuse counters. Define password-stage and MFA-stage reset events independently and prove them with actual provider observations.

## Enforcement boundary — direct provider access is in scope

Current browser calls the public Supabase password token endpoint directly. Public publishable configuration is not a secret. A React disabled button, cookie, localStorage counter, CORS rule, same-origin proxy or WAF in front of only the BRI domain cannot enforce this policy against direct `*.supabase.co` authentication requests. Do not claim completion from browser-only tests.

Candidate architecture to qualify separately:

1. Provider-native IP/source limits remain on the provider's direct public token and MFA endpoints.
2. Provider password-verification and MFA-verification attempt hooks are a possible authoritative account/factor enforcement point. Their documented password input contains `user_id` and `valid`; MFA adds `factor_id`. Do NOT assume the documented payload carries a trustworthy source IP, request id or device id. Check actual availability/schema and hook transactional/delivery semantics first.
3. BRI server/edge protection can add trusted source/account-source budgets and privacy-preserving feedback, but is defense-in-depth unless the direct provider path is also governed. Derive source only through an explicitly trusted proxy chain, not arbitrary client-forwarded headers.
4. Provider hook entitlements are a real decision gate: current official documentation lists password and MFA verification attempt hooks on Teams/Enterprise. This project's entitlement and enabled hooks were NOT verified. Do not purchase an upgrade or assert Free/Pro can run them. If existing authorized infrastructure cannot enforce direct-path controls, keep this production gate open and request a precise provider/identity architecture decision.
5. A Custom Access Token hook is not assumed to be a replacement: its execution point and refresh behavior do not establish failed-password/factor accounting. Do not invent a custom BRI credential store or shared unrestricted machine principal.

## Existing Supabase protections and limitations

Current official documentation (not the verified settings of this project) describes token-bucket/IP limits. Defaults include `/auth/v1/token` 150 requests per five minutes with a burst up to 30, and MFA challenge/verification 15 requests per minute with bursts up to 30. A burst of seven password attempts is therefore not evidence that Supabase has no limits. These are endpoint/source request limits, NOT the required three-consecutive-failure account policy. Password/refresh/other token grants can share an endpoint budget. Public settings readback does not expose the project's full rate-limit configuration; inspect it privately through Dashboard Rate Limits or supported read-only Management access before implementation.

429 and `over_request_rate_limit` must be handled distinctly from invalid credentials without exposing provider diagnostics. Current application error mapping does not supply a cooldown/countdown for 429; this gap was reproduced with synthetic installed-SDK transport, not real invalid passwords. Provider quota exhaustion must not become an infinite automated retry loop. MFA verification must have per-factor/account plus provider-source controls, challenge lifecycle limits and no enrollment/removal as a throttling workaround.

## Deliberate lockout and enumeration protection

Unconditional account-wide lockout after three unauthenticated failures lets an attacker deny service to a known administrator from other sources. This conflicts with a literal hard-lock interpretation of the schedule. **Decision required:** recommend applying the full schedule to account/source abuse scopes, with bounded account-wide risk controls and a legitimate current-password plus existing-TOTP recovery/step-up path. Do not silently substitute this recommendation for the Owner's policy. If the Owner requires all sources and even correct credentials to be blocked globally, explicitly assess/approve that residual lockout risk before release.

Do not permanently disable an account, revoke legitimate active sessions or remove MFA merely because unauthenticated attempts failed. Supabase hook rejection has logout-related behavior/options: qualify `should_logout_user=false` (real boolean) and existing-session continuity explicitly, never copy an example as proof that no logout occurs. Use bounded alerts/risk escalation and source/challenge controls; do not email-bomb the account.

Use generic public errors and comparable response/status/timing/countdown envelopes for unknown emails, wrong passwords, banned/unconfirmed identities and invalid codes. Any source/identifier countdown exposed before authentication must not disclose whether the account exists. Privately distinguish reasons for authorized diagnosis. Normalize email identifiers only under the provider's established semantics; never trim/normalize/change passwords. Use keyed pseudonymous identifiers for counters and audit correlation, not plaintext email as an unauthenticated public lookup.

## Accessible client feedback

Return a bounded server-derived retry deadline with appropriate cache prevention and Retry-After semantics. Display a readable countdown and explanatory text; support keyboard navigation and a restrained live-region announcement rather than announcing every second. Preserve focus and entered email, do not persist passwords/codes. Browser refresh, another tab/device or modified JavaScript must not reset enforcement. Re-enable submission based on authoritative state; handle clock skew, offline/reconnect and changed server deadlines. Do not automatically replay credentials when the timer expires.

## Audit/privacy requirements

Record bounded events for failed-verification threshold, throttle decision, cooldown expiry/reset, successful full authentication, factor throttling, provider-limit/dependency failure and privileged counter correction. Use server event/correlation id, stage, policy version, scope pseudonym, bounded reason and server timestamps. Never log passwords, TOTP/seed, access/refresh tokens, cookies, Authorization/apikey values, full Auth request/response bodies, sensitive URLs or raw browser traces. Restrict access/retention to identifier/IP-derived data and define privacy-approved retention. Avoid per-request unbounded logging or costs during attack; integrity/delivery failures need an explicit fail-mode decision and monitoring.

## Acceptance/release evidence

Before closing this gate:

- Approve policy, reset/decay semantics, anti-lockout exception, source trust, provider entitlement, storage and dependency fail modes.
- Qualify each schedule boundary and expiry on server time, race/concurrency, duplicate delivery, restart and multi-replica operation with synthetic fixtures.
- Demonstrate a browser-session change cannot reset counters; test the actual direct provider password and MFA paths, not only a local proxy.
- Test rotating sources, shared NAT, unknown accounts, Unicode/email normalization, source spoofing, factor switching and deliberately targeted lockout.
- Demonstrate correct full authentication resets only applicable counters, preserves mandatory MFA/native authorization and does not extend the BRI original session deadline.
- Test stale/expired challenges, resend/recovery abuse, valid users during attack, dependency outages, lost acknowledgements and bounded audit volume.
- Verify generic public feedback, anti-enumeration response equivalence, accessible countdown and absence of credential logs through all deployed layers.
- Obtain bounded independent security review and deployed-target verification. Owner closes the production gate explicitly; passing isolated tests or enabling default provider limits is insufficient.

## Official sources consulted on 2026-12-05

- https://supabase.com/docs/guides/auth/rate-limits
- https://supabase.com/docs/guides/auth/debugging/error-codes
- https://supabase.com/docs/guides/auth/auth-hooks
- https://supabase.com/docs/guides/auth/auth-hooks/password-verification-hook
- https://supabase.com/docs/guides/auth/auth-hooks/mfa-verification-hook

Source retrieval used official-domain search results. No project configuration was changed or full current project-limit inventory claimed.
