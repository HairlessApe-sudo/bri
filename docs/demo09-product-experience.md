# BRI Product Experience and Functional Enablement — delivery

Branch `cloudy/bri-product-site` (local only, not pushed). Base: `8cc822d` (the accepted hosted revision).

| Revision | Content | Kind |
|---|---|---|
| `a85d88a` | Workspace moved from `/` to `/workspace`; `/login` returns an already-admitted session to the workspace | Functional (routing) |
| `4f1f6a1` | Black Raven Studios visual identity, BRI logo, support link in app and auth screens | Visual |
| `e8d9c89` | Public homepage at `/`, Request a Demo, footer | Website + form |
| `162cf74` | Fixes from the independent review (below) | Functional + form hardening |
| this commit | This report | Docs |

Independent review (separate agent, no access to the drafting): no security defects. Fixed: authorization-denied redirects pointed at the new homepage, the demo-form rate-limit key trusted spoofable headers, and the Turnstile hostname check could be skipped without `BRI_WEB_ORIGIN`.

Tests: web 380 passed / 0 failed (was 366), typecheck clean, production build succeeds. No backend, database or Python change in these commits (Python suite unchanged from 1,061 / known CLI test).

## 1. Session correlation (Owner's hosted acceptance, 08:22–08:48 UTC)

Railway edge, `bri-app` at `a08b38d`:

| Endpoint | Result | Response time |
|---|---|---|
| `POST /v1/auth/session` | 201 | 1,118 ms |
| `GET /v1/me/workspaces` | 200 (polled every 60 s) | 711–1,262 ms, median ≈ 870 ms |
| `GET /ready` | 200 | ≈ 210 ms median |

No 5xx or edge-gate 404 during the session. Most of the latency is a new database connection per request; the qualified connection pool (`BRI_DB_POOL=qualified`, approval Q4) is the measured remedy and is still disabled.

## 2. BRS corporate identity

Source: `brs-control-centre` design system (`src/app/globals.css`, `docs/brand/black-raven-brand-reference.md`, BRS-14).
- Tokens: canvas `#020618`, surface `#0f172b`, raised `#1d293d`, slate lines, blue-600 actions (`#155dfc`, hover `#1447e6`), blue-400 links on dark (`#51a2ff`), system font stack at 400/500/600, radii 8/12/16 px, panel shadow. Contrast as documented by BRS: white on blue-600 5.26:1, blue-400 on canvas 7.65:1, hint on canvas 6.49:1.
- Assets reused unchanged: `bri-logo-768.png` (original BRI artwork), `raven-mark-96/192.png`, BRS favicon set. The BRI logo appears only with BRI; the company lockup (raven + BLACK RAVEN STUDIOS) only in the footer, following the BRS rule.
- Legacy forest/mint greens are gone from all stylesheets (test-enforced). Green remains only for success/positive states; amber and red for warnings and errors.
- Workspace architecture, navigation and page structure are unchanged; sign-in and MFA use the dark BRS surface.

## 3. Homepage and routing

- `/` is a static public page: no session, tenant, customer or API data is read (test-enforced).
- Content reuses the honest BRS website BRI copy (“available for demonstrations… not yet generally available”, “starting with municipalities… not specific to municipalities”) and the BRI 1.0 principle that the final decision stays with the authorised person. The BRI 1.0 AI-recommendation, Privacy Shield and confidence-score claims were not reused: they do not describe the current deterministic product.
- Capabilities are labelled **Available for demonstration** (Knowledge Intelligence, Decision Support, organisational structure, governance) or **Planned** (AI-assisted analysis, source-system connectors, self-service onboarding). No testimonials, certifications, guarantees or prices.
- `/login` and all MFA/callback routes are unchanged. After MFA the destination is `/workspace`. A visitor with a verified aal2+TOTP session who opens Sign in goes straight to `/workspace`; any `?reason=` disables that, so no loop. Unauthenticated `/workspace` → `/login` (verified on the local build).
- Bookmarks to `/` now open the homepage, whose Sign in returns signed-in users to the workspace without re-authenticating.

## 4. Support link

Destination confirmed from the BRS website code (`src/lib/site-navigation.ts`, portal switch `?portal=clients`): **https://blackravenstudios.nl/login?portal=clients**. One constant (`web/src/lib/site.mjs`), used on the homepage header and footer, the workspace top bar and every auth screen. It opens in a new tab with `rel="noopener noreferrer"` and `referrerpolicy="no-referrer"`; no BRI token, session or user data is passed. The password-recovery notice now points to the same support.

## 5. Request a Demo

Reused from the BRS website enquiry pipeline: honeypot field, 2.5 s minimum fill time, header-safe mailbox validation, nodemailer 10.6.1 with TLS ≥ 1.2. Unlike BRS, nothing is stored: the email is the only copy.
- Fields: full name, organisation, job title, business email, optional phone, areas of interest, additional information, privacy acknowledgement (links to the BRS privacy statement, which covers enquiries).
- Server side: validation with CR/LF and control characters rejected, interest whitelist, per-instance rate limit (3 per 10 min per hashed address from Vercel's own client-address header), Turnstile verified server-side (success, hostname from `BRI_WEB_ORIGIN`, which is mandatory, and action `demo_request`). No account needed, no marketing subscription.
- Mail: to `BRI_DEMO_REQUEST_RECIPIENT` (default `info@brstudios.nl`), subject `New BRI Demo Request — <Organisation>`, reply-to the requester, UTC timestamp, origin line.
- Success is shown only after the mail server accepted the message. Delivery is off unless `BRI_DEMO_REQUEST_DELIVERY=enabled` and every setting is present; until then the form says online requests are not enabled and gives `info@brstudios.nl`.
- Tested with synthetic submissions and a controlled transport (no network): valid delivery, configurable recipient, header injection, missing fields, honeypot, fast fill, flood, failed Turnstile, mail failure, config errors. **No email was sent.**

Configuration to enable it (Owner, Vercel Production, names only; `BRI_WEB_ORIGIN` is already set): `BRI_DEMO_REQUEST_DELIVERY=enabled`, `BRI_SMTP_HOST`, `BRI_SMTP_PORT`, optional `BRI_SMTP_SECURE`, `BRI_SMTP_USER`, `BRI_SMTP_PASSWORD` (sensitive), `BRI_DEMO_REQUEST_FROM`, `BRI_TURNSTILE_SECRET_KEY` (sensitive; the same Turnstile widget as the login, whose hostname list already includes `bri.brstudios.nl`). The existing BRS mailbox can be reused, so no new email service is needed.

## 6. Git integration (Workstream C)

- `main` = `79c9fa9`. It is an ancestor of every Cloudy revision: **main has no commits that the release line lacks**, so integration is a fast-forward with no conflicts and nothing to lose.
- `8cc822d` is 73 commits ahead of main; the product-site tip is 78 ahead.
- Hermes refs available here: all are contained in the release line except `71501ec` (demo09-customers), whose patch is already present via `4606b9e` (`git cherry` shows it as equivalent). No Hermes work is lost.
- Proposal, in two steps:
  1. **M1** — fast-forward `main` to `8cc822d0a0cc3d942ebf1d0bbc11b839f46ae047`. Vercel auto-deploys this to Production; it is the same revision already running in Production, so behaviour does not change. Railway stays pinned at `a08b38d` (the difference is web-only).
  2. **M2** — after the Owner accepts a Preview of the product-site tip (revision in the chat message), fast-forward `main` to it. The resulting Production deployment carries the homepage, branding and form.
- Preview note: the Vercel variables are Production-only, so that Preview shows the homepage and branding but its sign-in reports “not enabled”. Sign-in and workspace acceptance happen after M2 on `bri.brstudios.nl`.

## 7. CAPTCHA and hosted security

- The Turnstile site key was set before the Production build, so the deployed login includes the widget. It uses `appearance: interaction-only`, so it is normally invisible; whether Supabase enforces it (H1 CAPTCHA toggle) is the remaining acceptance step. Test: in a private window, sign in normally (must succeed). Then in the browser console, remove the widget before submitting; sign-in must be refused with a CAPTCHA error.
- The homepage and form add no authentication path. The form is a server action that reads no cookies, calls no BRI API or database, and runs behind the existing Vercel wall.
- Transition (separate approval, not done): Vercel Authentication is set to protect all deployments, so the custom domain is protected too. The eventual public setup is “Standard Protection”: the domain becomes public (homepage, form, BRI login with MFA) while Previews stay protected. Removing the wall changes nothing in BRI authentication.
- Flag: the GitHub repository `HairlessApe-sudo/bri` is **public**. It contains no secrets, but it does contain the full source and the hosting runbook. Making it private is the Owner's decision; Vercel and Railway deployments keep working.

## 8. Functional enablement (Workstream B)

The first gate is still the binding PG17 qualification on the Owner's machine; no run has been reported yet. New bundle: `cloudy-bri-product.bundle` (contains `main..cloudy/bri-product-site`). Revision and SHA-256 are in the chat message. In WSL:

```bash
REPO=/mnt/c/Users/black/Documents/BRS/BRI
BUNDLE=/mnt/c/Users/black/Downloads/cloudy-bri-product.bundle
EXPECTED=<revision from the chat message>
sha256sum "$BUNDLE"   # compare with the chat message
cd "$REPO"
git bundle verify "$BUNDLE"
git fetch "$BUNDLE" "refs/heads/cloudy/bri-product-site:refs/remotes/cloudy/bri-product-site"
test "$(git rev-parse refs/remotes/cloudy/bri-product-site)" = "$EXPECTED" && echo "revision OK"
WT="$HOME/.local/share/bri-demo08/demo09-cloudy-product"
git worktree add --detach "$WT" "$EXPECTED"
cd "$WT" && git status --short    # must print nothing
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
PYTHON=.venv/bin/python scripts/demo09/owner_qualification.sh \
  "$HOME/.local/state/bri-demo09-recovery-20261210T111618Z"
```

Expected final lines: `qualified revision: <that revision>` and `DEMO-09 binding qualification PASSED`. Since `4487e42` the only server-side change is the credential-free connection diagnostics (`a08b38d`); SQL, IAM and migrations are unchanged, so the result qualifies the release line.

After a PASS, the live steps follow in this order, each with its own approval and readback: A (restricted IAM login) → B (accepted IAM manifest `b7dd8389…`) → B2 (0005–0008 with the gate patch) → Q3 (runtime enablement) → Q4 (connection pool) → onboarding of BRS and Noordlicht with an explicit roster, roles and knowledge access → K1/K2 (Noordlicht knowledge rollout and classification mapping) → Decision Support demonstration (deterministic evidence briefs, not presented as AI).
