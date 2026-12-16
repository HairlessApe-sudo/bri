# Release 3 — Customer workspace

## What changed
- The customer-facing workspace is **My Workspace** (was "Platform Workspace"). Platform administration is labelled **BRS Platform Administration**.
- Customer workspaces use the BRS dark identity (the approved sign-in palette, `#020618` canvas, blue `#51a2ff`/`#155dfc` accents). Platform administration keeps its approved light presentation. Onboarding screens are unchanged.
- The organisation's own name is the workspace heading, the sidebar identity and the breadcrumb. It is read by the API inside the organisation's guarded data context (`bri.tenants.display_name`, row-level isolation), returned only on `GET /v1/me/workspaces` for a customer context, and validated strictly by the website. No database change.
- Connection status replaces the technical text: green **Connected**, amber **Connecting** / **Temporarily unavailable** (rechecks automatically), red **Connection error** (non-transient failure, or three consecutive failures).
- Customer-facing text names no internal releases or release numbers.
- Development messages are gone ("Access denied for this development identity and scope", "Connected to API / FastAPI · PostgreSQL", "Authorization is enforced by FastAPI and PostgreSQL", "Identity provider Supabase Auth"). Request outcomes now read: no access / session ended / not available / temporarily unavailable.
- Module cards are permission-aware. A module's data is requested **only** when the account holds its read permission, so no denial is provoked to render a card. Opening a module page directly is still refused by the API (verified: 403, shown as "No access").

## Availability model
| Layer | Controlled by | Status |
|---|---|---|
| Released to customer workspaces | BRS (code release) | Implemented: unreleased modules are hidden entirely |
| Enabled for this customer | BRS platform | **Not present in the database.** No tenant entitlement record exists (only role permission ceilings in `bri.access.roles` and per-tenant `role_permissions`). The UI models the state (`not-enabled`) and treats every released module as enabled until a record exists. A platform-controlled capability table is a database change and needs separate authorisation (proposed with Release 4/5). It must never grant BRS any customer data access. |
| User permission | Customer administrators | Existing: `role_permissions` + `auth_role_assignments` (`organisation:read`, `knowledge:read`, …). Assigning them through the product is Release 5. |
| Knowledge access | Customer | Existing: scope-based grants per organisation node; checked on every read. |

States shown per module: Available · Ready to set up (released, empty, with next action) · Not assigned (no permission, plain explanation) · Not enabled (customer capability, future) · Temporarily unavailable.

## Module inventory
| Card / destination | Status | Notes |
|---|---|---|
| Overview `/workspace` | Existing, redesigned | Customer workspace overview |
| Organisation structure `/organization` | Existing read-only viewer; **not assigned** to customer administrators | New customers have only a root unit and administrators hold no `organisation:read`. Structure editor = Release 4; access assignment = Release 5 |
| Knowledge library `/knowledge` | Existing read/search viewer; **not assigned** | No knowledge exists for new customers. Library, ingestion, review = Releases 6–8; assignment = Release 5 |
| Contribute knowledge `/knowledge?view=submit` | Development-only (local governed workflows; disabled on hosted builds) | Card removed. Release 7 |
| Review evidence `/knowledge?view=reviews` | Development-only | Card removed. Release 8 |
| Decision support `/intelligence` | Not released; hosted AI answers are off; no AI expenditure authorised | Hidden from navigation and overview. Release 10 |
| Users `/users`, Administration `/administration` | Not in the customer navigation; Administration shows technical connectivity text | Release 5 (user and role management) replaces them |
| My account `/account` | Existing, wording cleaned | Shared with platform accounts |
| Process mining, software requests, strategic planning | Placeholders | Hidden |

**Organisation knowledge and AI (Owner's observation):** correct — there is no customer-usable configuration or interaction interface yet. Knowledge has read-only viewers that work only with assigned permissions and existing records; no customer can currently add or approve knowledge in production. AI has no released customer interface. Roadmap: structure (R4) → users and roles (R5) → library (R6) → ingestion (R7) → review and publication (R8) → access management (R9) → BRI AI (R10).

## Testing
- Web unit tests (incl. `tests/release3-customer-workspace.test.mjs`), type check, production build.
- API unit test: organisation name readback (valid, absent, invalid, failing query) and unchanged `/v1/me/workspace`.
- Browser end-to-end (`tests/demo15_onboarding_browser.py`, real Chrome, production build, real API and database): Release 2 B1–B5 plus R3-1..8 on desktop (1366×900) and mobile (390×844).
