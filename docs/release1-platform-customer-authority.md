# Release 1 — platform authority without customer membership (db/iam_changes/0010)

**Defect (14 Dec 2026).** `bri.create_platform_customer` (0006) gave the creating platform administrator a
`platform_superadmin` membership and a `platform-customer-administration` role assignment in the new customer.
1. The 0008 binding triggers ended all the administrator's sessions.
2. The AM7 platform workspace reader refuses any platform administrator who holds a tenant membership, so every
   later sign-in got 403. App mitigation 80ccec7 confirms that shape through the 0005 directory function instead.

**Correction.**
* Creation keeps the tenant, root, two-administrator policy, the lifecycle marker (the unassigned
  `platform-customer-administration` role definition with `platform:client_admin:manage`) and the creation
  audit. It writes no membership or role assignment. Its insert policies for those are dropped.
* `bri.customer_platform_authority(t, actor)` is the single platform authority check. It requires:
  * an active platform grant and an active principal;
  * the lifecycle marker;
  * exactly one root.

  AM7 customers (Noordlicht, Zilvermeer) are not covered, as before.
* Preparation (0004) and activation (0006) use that check; suspension and recovery (0008) already did.
* The baseline activation guard also accepts that path, inside the dedicated login only. The eligible-minimum
  check is unchanged.
* Existing automatic creator assignments and memberships are deleted. The 0008 triggers record
  `auth.access.changed` and the session revocations; earlier audit events are kept.
* No customer knowledge, document, AI or customer-level permission is touched.

**Sessions.** Unchanged for real access changes (revocation, suspension, credential change). Creation no
longer changes the administrator's bindings, so it no longer ends the session. The API reports
`reauthentication_required` from the live session state, and the web shows a sign-in prompt only if it is true.

**Inline step-up.** Customer administration submits ask for an authenticator code in place when the session's
newest TOTP event is older than 14 minutes, then continue with the same input. A 403 is retried once after a
fresh code.

**Qualification.** `tests/demo14_customer_workflow_pg.py` (binding section D) replays the production state,
installs 0010 and runs the end-to-end workflow through the real API and database:
* sign-in;
* create;
* continued workspace access;
* directory;
* open the customer;
* sign-out and sign-in;
* isolation;
* preparation, confirmation and activation;
* platform suspension and recovery.
