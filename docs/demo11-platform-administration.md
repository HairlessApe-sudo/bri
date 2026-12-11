# DEMO-11 — Platform Administration completion

Branch `cloudy/demo10-customer-management` (on top of DEMO-10 `d8f4ebe`). Frontend, API and one
new read-only database extension (0009). Nothing is applied to the hosted database; every new
capability is behind its own gate.

## 1. New dependencies (separate from the prepared 0005–0008 installation)

| Item | What | Gate | Order |
|---|---|---|---|
| `db/iam_changes/0009_platform_customer_insight.sql` + `_readback.sql` | Three read-only `SECURITY DEFINER` functions and two `SELECT` policies for `bri_migrator` while the session user is `bri_customer_admin_api`. No table, column, constraint or existing-function change. | Owner approval to install | After 0005–0008 are installed (it reuses the 0005 caller model and the 0006 administrator policy table) |
| Railway `bri-app` | `BRI_PLATFORM_INSIGHT=qualified` | after 0009 is installed | with or after the 0005 directory flag |
| Vercel Production | `BRI_UI_PLATFORM_INSIGHT=qualified` | after the Railway flag | — |
| Binding qualification | `BRI_QUALIFY_AM7=1 PYTHONPATH=.:src:tests python -m tests.demo11_platform_insight_pg` | PostgreSQL 17 (Hermes) | separate run; does not change the 0005–0008 package or its result |

0009 does not invalidate or expand the 0005–0008 package: those files are untouched and their
harness still passes (60 checks). Customer onboarding does not depend on 0009.

## 2. What 0009 reads, and what it never reads

| Read | Returns | Never |
|---|---|---|
| Profile | organisation type (`tenants.sector`), creation date, number of administrator accounts prepared (from the audit trail) | names or emails of administrators |
| Structure | unit id, type, name, parent, created date from `bri.org_nodes` (units only; no people are modelled there) | people, documents, knowledge, roles, grants, relationships |
| Audit | event id, time, type, outcome, actor and subject principal ids for 7 lifecycle event types | sign-ins, credentials, tokens, MFA data, request payloads, lifecycle reasons, customer-internal events |

The caller rule is the 0005 rule: dedicated login, active platform administrator, live unrevoked
native session, no pending credential operation, known issuer. Platform authority still grants no
access to the customer’s workspace. Tenants without a platform administrator policy (outside
platform customer management) are not readable.

Qualified in isolation (PostgreSQL 16, 16 checks): readback, per-customer results,
cross-customer isolation, unmanaged tenants hidden, event whitelist and filter, keyset
pagination, page limits, denial for `bri_app`, customer administrators, unknown sessions,
foreign issuers, revoked sessions and suspended platform administrators, no direct table
access, no new visibility for `bri_app`.

## 3. Customer suspension and reactivation — proposed design (not implemented)

**Purpose.** Temporarily stop a customer’s use of BRI (for example contract ended, security
incident, customer request) without losing anything, and restore it later.

**State.** A new append-only `bri.client_suspension` history (tenant, suspended at/by, reason
code, lifted at/by). A customer is suspended while its latest entry is not lifted. The existing
central check `bri.client_is_operational(tenant)` returns false while suspended, so every
customer operation (knowledge, decision support, administration, ingestion) is refused by the
database itself, not just hidden in the interface.

**Immediate consequences.**
- All live sessions of the customer’s members are revoked in the same transaction (the existing
  session-revocation mechanism); platform administrator sessions are unaffected.
- Members who sign in see a neutral “this organisation’s access is suspended” page; no customer
  data is rendered.
- Scheduled work for the customer (ingestion runs) is skipped while suspended.

**Data.** Nothing is deleted or altered: knowledge, sources, structure, memberships, grants and
audit stay as they are. Permanent deletion is a separate, not-proposed operation.

**Reactivation.** Requires fresh platform TOTP and that the customer meets its administrator
minimum (continuity *normal*). If it does not, the platform first uses the existing recovery
operation; reactivation is then possible. Members sign in again; access is exactly what it was.

**Audit.** Two new event types, `platform.client.suspended` and `platform.client.reactivated`,
with actor, time and a reason *code* from a fixed list (no free text, so no sensitive content
enters the audit). They appear in the platform audit history (0009 whitelist extended).

**Administrator continuity.** Suspension does not change administrator eligibility; it only
blocks use. Suspension of the customer is never blocked by the administrator count (same
principle as administrator suspension).

**Protection against accidents.**
- Typed confirmation of the customer identifier, fresh TOTP (15 minutes), reason code.
- The confirmation shows the impact: number of active member sessions that will end.
- No bulk operation; one customer per action; nothing irreversible.
- Optional four-eyes (a second platform administrator approves) — see decisions.

**Decisions for the Owner before implementation.**
1. Reason codes (proposal: contract ended, payment, security incident, customer request, other).
2. Four-eyes for suspension: required, optional, or not now (there is currently one platform administrator).
3. Whether customer administrators are told in BRI (proposal: neutral suspended page, no reason shown).
4. Whether a suspended customer’s data has a retention limit (proposal: none in BRI; handled contractually).
