# Release 2 — customer administrator onboarding

**Platform administrator flow** (customer page → Administrators):
1. Enter first name, last name, email and account setup method (email invitation or temporary password) for two
   or more administrators. Rows can be added and removed.
2. Select **Review changes**, then **Confirm changes**. If the last authenticator verification is older than
   60 minutes, a code is asked for in place; the input is kept.
3. BRI resolves or creates each sign-in account and prepares it as a pending administrator. A temporary password
   is shown once, with show and copy controls.

The administrator list shows each administrator's status:
* Invitation sent
* Password change required
* Awaiting confirmation
* Eligible
* Confirmation required again

From the list, the platform administrator can resend an invitation or issue a new temporary password. Both
actions are only available while the account has not set its own password.

**Administrator flow:**
1. Open the invitation, or sign in with the temporary password.
2. Set up the authenticator app.
3. Choose their own password at `/auth/account-setup`.
4. Confirm their administrator access.

After that the platform administrator can activate the customer once two administrators are eligible.

## Server

* `src/bri/api/customer_onboarding.py` handles provisioning in three steps:
  1. The database gate (`bri.authorise_customer_admin_provisioning`) checks platform authority, a TOTP
     verification no older than 60 minutes and that the customer is not yet active. It refuses accounts already
     bound to BRI, and a single administrator when the customer has none yet. Nothing is created before it passes.
  2. Provider admin API calls: `POST /admin/users` (temporary password, `email_confirm`) or `POST /invite`. Both
     set `app_metadata.bri_password_change_required=true`. Existing accounts are used unchanged.
  3. `bri.prepare_customer_admins` prepares the accounts in one transaction and records the audit events.
* Temporary passwords appear only in the `no-store` API response. They are never logged, audited or stored by
  BRI.
* `POST /v1/account/initial-password` is called by the account itself, at aal2 and only while the flag is set. It
  sets the password and clears the flag in one provider call.

## Database: `db/iam_changes/0011`, digest `178d12e3…71a`

* `0011_customer_account_reader.sql` is installed by the infrastructure owner (`postgres`). It provides read-only
  account facts by mailbox or id. `auth.users` stays unreadable to every BRI role.
* `0011_customer_admin_onboarding.sql`, as `bri_migrator`:
  * `bri.customer_lifecycle_actor` accepts TOTP up to 60 minutes old (previously 15). This applies to create,
    activate, platform suspension, recovery and preparation.
  * Customer administrators' own operations and self-confirmation keep 15 minutes.
  * New functions: the provisioning gate, N-account preparation, the account for resend/reissue, and the
    administrator list.
  * Self-confirmation is refused while a BRI temporary password is unchanged.
* The governance floor is unchanged: a minimum of two eligible accounts. More are allowed.

## Runtime configuration

| Where | Setting | Value |
|---|---|---|
| Railway | `BRI_CUSTOMER_ONBOARDING` | `qualified` |
| Railway | `BRI_SUPABASE_ADMIN_KEY` | sealed; value is the Supabase secret key named `bri_admin_provisioning` (Supabase key names allow only lowercase letters, digits and underscores), owner-set under PRV-1 |
| Railway | `BRI_WEB_ORIGIN` | `https://bri.brstudios.nl` |
| Railway | `BRI_ADMIN_INVITATIONS` | `qualified`, only once e-mail delivery is configured |
| Vercel | `BRI_UI_CUSTOMER_ONBOARDING` | `qualified` |
| Vercel | `BRI_UI_ADMIN_INVITATIONS` | `qualified`, only once e-mail delivery is configured |
| Supabase Auth | custom SMTP | required: the built-in service only sends to the project team |
| Supabase Auth | redirect URL allow-list | `https://bri.brstudios.nl/auth/account-setup` |

## Qualification

`tests/demo14_customer_workflow_pg.py` (binding section D) checks R2-1 to R2-6:
* the 60-minute window;
* refusals before any account is created;
* four administrators prepared in one request (two temporary passwords, one invitation, one existing account);
* status list, resend and reissue;
* confirmation refused until the temporary password is replaced;
* activation;
* the customer administrator signing in.
