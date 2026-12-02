# Noordlicht customer accounts — Owner operator notes

## Read-only readiness (safe to run)

```sh
python -B scripts/demo04/customer_readiness.py --project bwqdyibvuecgthtatrtv --env-file /mnt/c/Users/black/Documents/BRS/BRI/.env.local
python -B -m unittest discover -s tests -p 'test_demo04_customer_readiness.py' -v
```

The completed preparation lookup exhausted page 1 (one user) and page 2 (empty). `blackravenstudios@outlook.com` and `ray.fluffy@outlook.com` were absent. Prepared `ray@blackravenstudios.nl`, UUID `0b7ebbdb-dadd-4ede-91df-4cc5243aac80`, was present and email-confirmed, and remains unchanged. **Omitted provider factor information is unknown, not zero or proof of absent MFA.** Roster facts do not establish native membership, MFA freshness or session readiness. The checkout has no root `.env.local`; use the explicit approved path. No second remote lookup was needed during invitation implementation.

## New initial-invitation path — review/integration gate

`GET /auth/invite` consumes only `#token_hash=…&type=invite` in the browser and clears the address with `history.replaceState` before showing password inputs. No proof is put in HTML, query strings, cookies or storage. Later same-document fragments retire the old flow and are cleared; open the original authorized link in a fresh tab rather than trying to revive a retired form.

One cookie-free same-origin `POST /auth/invite/complete` accepts exactly three unique string keys: `token_hash`, `password`, `password_confirmation`. The handler checks explicit approved `BRI_WEB_ORIGIN` against both `Origin` and the request origin, exact path/method, `BRI_UI_AUTH_MODE=supabase`, exact provider URL `https://bwqdyibvuecgthtatrtv.supabase.co`, and an existing `sb_publishable_…` public key. It rejects incoming cookies/bearers, extra/duplicate decoded keys, malformed/oversize input, bad proof syntax and invalid passwords **before constructing its provider client**. Body limit: 8192 UTF-8 bytes; password input bound: 1024 characters; no normalization/truncation. Existing AM13 minimum **24 characters**, confirmed twice, is retained. Ill-formed Unicode is rejected rather than silently altered. The preserved AM13 provisioning source was inspected for policy only and not modified or executed.

A fresh memory-only SDK client performs `verifyOtp({token_hash,type:'invite'})`, confirms the returned subject/email with `getUser` using that exact bearer, and uses that SAME session for `updateUser({password})`. Only the two exact customer emails are allowed; the prepared platform UUID/email cannot be changed here. A target readback and acknowledged `signOut({scope:'local'})` finish the ceremony. Redirects, refresh-token exchanges, other endpoints and bearer substitution are blocked. No SSR cookies, native sessions, grants, temporary sealed sessions or pending-auth subsystem are created. Local sign-out revokes this invitation refresh session; it does not purport to revoke already issued access JWTs. No invitation bearer is delivered to the browser.

**Before any mail: obtain focused security review and qualify the actual provider delivery/setup path.** The ordinary auth proxy now bypasses cookie refresh for the invitation prefix (including decoded aliases), while protected workspace refresh is preserved; focused tests verify both. Development URL logging suppresses invitation aliases. Setup defaults OFF in both GET and POST: only the exact server-owned `BRI_CUSTOMER_INVITE_SETUP=qualified` enables the form/handler. Never enable it merely because fixture tests pass. Production/Vercel configuration requires HTTPS; loopback HTTP is allowed only in non-Vercel development. The old PKCE recovery callback is not the invitation destination.

## Authorized Owner steps — future mutations, NOT executed

1. Obtain the necessary authenticated Management Owner authorization for the **exact two account invitations and template/configuration changes**. Native platform `appoint` authority is not a customer `onboard` permit. Re-run the exact-project read-only command before mutation. Stop and reconcile unexpected existing users; never overwrite credentials or blindly resend after an ambiguous response.
2. After review/proxy integration, approve the actual application origin. Configure server-only `BRI_WEB_ORIGIN` to that exact origin (no path/trailing slash/wildcard), with the existing Supabase mode/public URL/publishable key. Never use a secret/admin key in this route. The loopback Next fixture uses `http://localhost:3317`: Next canonicalized request URLs to localhost there, so `127.0.0.1` was deliberately rejected rather than weakening origin validation. Verify the real deployed request origin explicitly.
3. In the **existing** project `bwqdyibvuecgthtatrtv`, the authorized Owner confirms that Authentication URL Configuration **Site URL exactly equals the approved `BRI_WEB_ORIGIN`**, and approves the fixed `/auth/invite` destination/allowlist and email handling. Then, in the **Invite user** email template only, use this exact link (HTML escapes the ampersand):

   ```html
   <h2>Initial BRI customer account setup</h2>
   <p>For your authorized Noordlicht customer account only.</p>
   <p><a href="{{ .SiteURL }}/auth/invite#token_hash={{ .TokenHash }}&amp;type=invite">Confirm invitation and choose your initial password</a></p>
   ```

   Do not use `ConfirmationURL`, a PKCE recovery callback, a query-string proof, public signup, generated action-link output, or administrative `email_confirm=true`. Do not change recovery templates. Disable unapproved link tracking/rewriting; do not copy completed invitation links into chat/logs.
4. Only after these gates, Owner opens Authentication → Users → **Invite user**, once for `blackravenstudios@outlook.com`, then once for `ray.fluffy@outlook.com`. No Add-user/password-setting shortcut. Keep each response/subject binding private; independently read back each intended account with the read-only command. Invitation acknowledgement is not proof of delivery or completed setup. Never touch `ray@blackravenstudios.nl`.
5. The account holder opens each mailbox's invitation in a private, unrecorded browser; chooses and confirms their own unique password of at least 24 characters; explicitly submits once. The browser sends no email/type/return URL or ordinary session. No password, proof, URL or code belongs in shell arguments, chat, logs, screenshots or shared evidence. A failed/rejected/unreadable response is **unconfirmed**: the proof may be consumed and the password may already have changed. The UI offers no automatic retry/resend. Owner reconciles privately before choosing any separately authorized recovery action; never weaken governed recovery to repair an ambiguous setup.
6. On provider acknowledgement, follow **ordinary sign in** and enter the email/password afresh; enroll and verify TOTP or perform the ordinary challenge. Initial setup did **not** enroll MFA, prove fresh password+TOTP login, activate a tenant or grant native access. Omitted roster factors remain unknown; roster confirmation is not a substitute for provider-verified authentication evidence.
7. Collect **two distinct** verified native customer subjects, neither the platform subject; the same human may control both. Current 0044 proof keys are exactly `issuer,user,session,password,totp,expires,token_sha256`; issuer is `https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1`. Obtain proofs through the qualified verifier, never from browser claims/metadata or manufactured timestamps. Fresh password and TOTP must satisfy its 15-minute window/expiry. Unexpected existing native links require reconciliation, not replacement.
8. **Separate native onboarding authorization:** qualified Owner obtains one exact short-lived `onboard` permit for `tenant-synth-noordlicht`, live platform proof and the two customer proofs. The existing ceremony invokes `bri.am7_execute(request_uuid, submitted_jsonb)` via restricted `bri_am7_noordlicht_executor`; envelope keys are exactly `operation` (`onboard`), `platform`, `tenant`, `customers` (two). This is separate from platform `appoint`, not A11 ordinary-user invitation. Do not copy fixture commands as live recipes or put proofs/credentials in command arguments. Read back the correlated immutable receipt/audit, activation and both eligible memberships; retire one-use authority; verify ordinary native admission. Explicit organization/knowledge grants remain separate. Verify no retained platform customer membership and Zilvermeer unchanged.

## Focused offline checks

```sh
cd web
node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test tests/customer-invite*.test.mjs
node node_modules/typescript/bin/tsc --noEmit --incremental false
cd ..
unshare --map-current-user --keep-caps -npf --kill-child sh -ec 'ip link set lo up; exec setpriv --bounding-set=-all --inh-caps=-all --ambient-caps=-all -- node web/tests/customer-invite-browser.mjs'
```

The browser harness copies source to private scratch without dotenv, uses the cached matching Linux SWC and Chromium, and permits loopback networking only. It exercises the actual Next route and real installed Supabase SDK with **synthetic provider responses**, not hosted authentication. It verifies fragment clearing, explicit password submission, duplicate-submit fencing, cookie/storage absence, acknowledged local sign-out, consumed-proof ambiguity and no automatic retry; later fragment navigation retires the flow. Screenshots contain only empty-input/acknowledged synthetic views. This is DOM activation, not pointer or hosted delivery verification. Parent rerun after default-OFF, origin and proxy integration passed with the real Next route/installed SDK: two explicit fixture POSTs, one password write, zero cookies on setup, zero proof leaks in HTTP URLs and zero browser exceptions. Twenty-one focused invitation tests passed. Actual provider/mailbox qualification and Owner enablement remain release gates.

No actual mail, provider verification, real credential changes, MFA enrollment, tenant activation, memberships, permits, hosted writes, extra project/database or n8n occurred. Existing dev-only auth-latency acceptance is unchanged; no AM15/A19.3 qualification is claimed. No Git commit/push.

Primary references: Supabase `https://supabase.com/docs/reference/javascript/auth-verifyotp`, `https://supabase.com/docs/reference/javascript/auth-updateuser`, `https://supabase.com/docs/reference/javascript/auth-signout`, `https://supabase.com/docs/guides/auth/auth-email-templates`. Installed official `@supabase/auth-js` 2.119.0 `src/lib/types.ts` explicitly supports `VerifyTokenHashParams` with `EmailOtpType='invite'`; `GoTrueClient.ts` confirms verification saves the session used by `updateUser` and local sign-out removes local state before network revocation. Native authority contract remains preserved AM8 `0044_account_bootstrap.sql`, unchanged.
