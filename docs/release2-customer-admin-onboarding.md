# Release 2 — customer administrator onboarding

**Platform administrator flow** (customer page → Administrators):
1. Enter first name, last name, email and account setup method (onboarding instructions by email, or temporary
   password) for two or more administrators. Rows can be added and removed.
2. Select **Review changes**, then **Confirm changes**. If the last authenticator verification is older than
   60 minutes, a code is asked for in place; the input is kept.
3. BRI resolves or creates each sign-in account and prepares it as a pending administrator. For the email method
   the onboarding instructions are sent immediately; a temporary password is shown once, with show and copy
   controls.

The administrator list shows each administrator's status:
* Account setup pending
* Awaiting confirmation
* Eligible
* Confirmation required again

and, while setup is pending, the onboarding email status: Not sent, Sending result unknown, Accepted by mail server
(with time; delivery is never claimed), Sending failed. The status changes to Awaiting confirmation once the
administrator has set a password.

Actions next to each administrator whose account setup is pending: **Send onboarding instructions** (or
**Resend onboarding instructions**) and **New temporary password** (manual fallback). Neither is available once
the account has set its own password; a password the administrator chose is never overwritten.

**Administrator flow** (Release 2 feedback order):
1. Open the single-use setup link from the "Activate your BRI account" email and choose **Continue** (or sign in
   with the temporary password).
2. Choose their own password at `/auth/account-setup`.
3. Set up the authenticator app.
4. Confirm their administrator access.

After that the platform administrator can activate the customer once two administrators are eligible.

## Onboarding communications (0012)

One action sends two branded BRI emails from `noreply@brstudios.nl` (reply-to `support@brstudios.nl`) through the
BRS mail server (STRATO, `smtp.strato.com:465`, TLS):
* **Welcome to BRI**: name, organisation, account email, BRI sign-in address, setup steps (password,
  authenticator, confirmation) and the support contact. No link that grants access, no password.
* **Activate your BRI account**: the personal setup link, its expiry and how to request a replacement. No password.

Flow:
1. The website server (Vercel) calls `POST /v1/platform/customers/{customer}/administrators/{principal}/onboarding`
   with the platform administrator's session. The API checks platform authority, a TOTP verification within
   60 minutes, a pending administrator of a not yet active customer, and an account that still has to set its own
   password (`bri.customer_admin_onboarding_target`). Nothing is generated when any check fails.
2. The API asks the provider's admin link generator for a recovery token (`POST /admin/generate_link`, nothing is
   sent by the provider), keeps only the hashed token, records `platform.client_admin.onboarding_issued` and
   returns the setup data to the website server only (edge token; `no-store`).
3. The website server sends Welcome, then Activate. The result is `submitted` only when the mail server accepted
   both; the second is not sent after a failure.
4. The website server reports the outcome (`.../onboarding/outcome`), recorded once per issued link as
   `platform.client_admin.onboarding_sent` (success or failure). The browser receives the outcome only.

Setup links: `https://bri.brstudios.nl/auth/account-setup?token_hash=…&type=recovery`.
* Single use: the provider consumes the token when the page verifies it. The page verifies it only after an
  explicit click, so mail scanners that open links do not use it. The token is removed from the address bar at once.
* Expiry: the provider's email link lifetime (Supabase Auth, "Email OTP expiration"), stated in the email from
  `BRI_SETUP_LINK_SECONDS` (both 86400 = 24 hours).
* Replacement: a new link replaces the outstanding one at the provider; the earlier link stops working.
* The audit stores no address, token, link or message content.

A link session is first-factor only (aal1). `POST /v1/account/initial-password` accepts it, and nothing else does,
only for an account with `app_metadata.bri_password_change_required` and no verified authenticator
(`SupabaseTokenVerifier.verify_account_setup`). Every other endpoint still requires TOTP at aal2.

## Platform audit history (0012)

Platform Administration → **Audit history** (`/platform-administration/audit`) replaces the audit section on the
customer page. Events: customer created, administrator prepared, setup link issued, onboarding instructions sent,
administrator confirmed, customer activated, suspensions, replacement prepared. Filters: customer, administrator
(after choosing a customer), event, outcome and a date range (Amsterdam time). Administrators are shown by name
and email; sign-ins, customer-internal activity and any credential, token or link are excluded.
`GET /v1/platform/audit` (`BRI_PLATFORM_AUDIT=qualified`) reads `bri.read_platform_audit`.

## Server

* `src/bri/api/customer_onboarding.py` handles provisioning in three steps:
  1. The database gate (`bri.authorise_customer_admin_provisioning`) checks platform authority, a TOTP
     verification no older than 60 minutes and that the customer is not yet active. It refuses accounts already
     bound to BRI, and a single administrator when the customer has none yet. Nothing is created before it passes.
  2. Provider admin API: `POST /admin/users` with `email_confirm` and `app_metadata.bri_password_change_required`.
     For the email method the generated password is never disclosed. Existing accounts are used unchanged.
  3. `bri.prepare_customer_admins` prepares the accounts in one transaction and records the audit events.
* Temporary passwords and setup links appear only in `no-store` API responses. They are never logged, audited or
  stored by BRI.
* `POST /v1/account/initial-password` is called by the account itself while the flag is set (see above). It sets
  the password and clears the flag in one provider call.

## Database

* `0011`, digest `178d12e3…71a`:
  * `0011_customer_account_reader.sql` is installed by the infrastructure owner (`postgres`). It provides
    read-only account facts by mailbox or id. `auth.users` stays unreadable to every BRI role.
  * `0011_customer_admin_onboarding.sql`, as `bri_migrator`: 60-minute platform lifecycle freshness (customer
    administrators keep 15), N-account preparation, administrator list, confirmation refused while a temporary
    password is unchanged.
* `0012_customer_admin_communications.sql`, digest `9c753a04…7bea`, as `bri_migrator`: the two audit events and
  their row policies (insert only through the functions; `bri_app` refused), the onboarding target gate, the
  communication record (outcome once per link, same actor, within 15 minutes), the communication status reader and
  the platform audit reader. Readback `0012_customer_admin_communications_readback.sql`.
* The governance floor is unchanged: a minimum of two eligible accounts. More are allowed.

## Runtime configuration

| Where | Setting | Value |
|---|---|---|
| Railway | `BRI_CUSTOMER_ONBOARDING` | `qualified` |
| Railway | `BRI_SUPABASE_ADMIN_KEY` | sealed; value is the Supabase secret key named `bri_admin_provisioning` (Supabase key names allow only lowercase letters, digits and underscores), owner-set under PRV-1 |
| Railway | `BRI_WEB_ORIGIN` | `https://bri.brstudios.nl` |
| Railway | `BRI_ADMIN_INVITATIONS` | `qualified` once 0012 is installed and the mail settings below are in place |
| Railway | `BRI_SETUP_LINK_SECONDS` | `86400`, equal to the Supabase email link lifetime |
| Railway | `BRI_PLATFORM_AUDIT` | `qualified` once 0012 is installed |
| Vercel | `BRI_UI_CUSTOMER_ONBOARDING` | `qualified` |
| Vercel | `BRI_UI_ADMIN_INVITATIONS` | `qualified` together with `BRI_ADMIN_INVITATIONS` |
| Vercel | `BRI_UI_PLATFORM_AUDIT` | `qualified` together with `BRI_PLATFORM_AUDIT` |
| Vercel | `BRI_SMTP_HOST`, `BRI_SMTP_PORT`, `BRI_SMTP_USER` | `smtp.strato.com`, `465`, `noreply@brstudios.nl` |
| Vercel | `BRI_SMTP_PASSWORD` | the STRATO mailbox password, type **Sensitive**, owner-set |
| Vercel | `BRI_MAIL_FROM`, `BRI_SUPPORT_EMAIL` | `BRI <noreply@brstudios.nl>`, `support@brstudios.nl` |
| Supabase Auth | Email OTP expiration | 86400 seconds |
| Supabase Auth | custom SMTP | the same STRATO mailbox, for Supabase's own emails (password reset) |
| DNS (STRATO) | SPF and DKIM | standard STRATO SPF and DKIM signing for brstudios.nl (DMARC is `p=reject`) |

## Qualification

`tests/demo14_customer_workflow_pg.py` (binding section D) checks R2-1 to R2-9:
* R2-1 to R2-6: the 60-minute window; refusals before any account is created; four administrators prepared in one
  request (two temporary passwords, one email onboarding, one existing account); status list and reissue;
  confirmation refused until the temporary password is replaced; activation; the customer administrator signing in.
* R2-7: onboarding links issued only for accounts still in setup, refused (without a provider call) at 61 minutes;
  outcome once per link; resend replaces the link; status none/issued/submitted/failed; no address, token or link
  in the audit.
* R2-8: the setup-link session (aal1) sets the password first, then authenticator and confirmation; aal1 refused
  everywhere else; no onboarding after setup.
* R2-9: platform audit history across managed customers with every filter, paging, invalid filters refused,
  customer administrators refused, AM7 and sign-in events excluded.

## Production finding of 16 December 2026 and browser qualification

**Finding.** Both Black Raven Studios administrators saw "BRI access is not available" after their authenticator
was set up. Production logs: `POST /v1/account/initial-password` 204, then `POST /v1/auth/session` 403
`account-ineligible`, and no confirmation request. Cause: hosted Supabase ends every session of an account whose
password is changed through the admin API (`PUT /admin/users/{id}`, the call BRI uses to set the administrator's
own password). The administrator was signed out right after saving the password and signed in again; that sign-in
cleared the browser marker that leads to confirmation, so after authenticator setup the website tried to open a
full BRI session, which a pending administrator correctly does not get. The database, the confirmation function
and activation were not involved (confirmation does not depend on activation).

**Correction (website only; no database change).**
* After saving the password, the setup page signs the administrator in again with it (or, where the provider
  requires a bot check, sends them to sign in once with a notice), then continues with the authenticator.
* A fully verified account (password + TOTP) whose BRI session is refused as `account-ineligible` or
  `no-tenant-access` goes to the onboarding page instead of an error: confirm, or see its status.
* After confirmation, or when a confirmed administrator signs in before activation, the onboarding page shows
  "awaiting activation". After activation the same sign-in opens the customer workspace.

**Browser qualification** `tests/demo15_onboarding_browser.py`: Chrome (Playwright) through the production website
build, the real API (real `SupabaseTokenVerifier`, over TLS) and the real database with the installed packages; only
Supabase Auth is stood in, including its session ending on an admin password change. Checks: setup link path,
single use, temporary password path (with the bot-check fallback), status before activation, resuming after closing
the browser before confirmation (the production situation), activation, customer administrators entering their
workspace. Run: `BRI_AM7_REFERENCE_DIR=... PYTHONPATH=.:src:tests python -m tests.demo15_onboarding_browser`.
