# DEMO-02 — morning handover

Open http://127.0.0.1:3103/preview (local). Login: http://127.0.0.1:3103/login.
The ordinary Next.js development server is left running on loopback. The approved DEMO-01 forest/cream styling and navigation are preserved.

## Five-minute walkthrough

1. Dashboard: switch the organisation context; open a pending review or the overdue retention guidance. Counts are calculated from the fictional fixture, not live operations.
2. Organisation: collapse Information Management, search `digital`, select Digital Services and follow related knowledge. Read responsibilities, capabilities and the fictional lead.
3. Knowledge → Find knowledge: try `handover`, combine classification/status/unit filters, inspect the record's content, source, version and provenance. Selected metadata can be exported as a local CSV.
4. Knowledge → Submit knowledge: enter fictional metadata for a `.csv` or `.xlsx` reference; confirm the two-step form. In Reviews, select the new submission, try the contributor as reviewer (denied), then a different fictional reviewer with a rationale. Validation never publishes. Correction/classification proposals and withdrawal work locally. Use Status & governance → Reset fictional session changes to restore the baseline.
5. Intelligence: choose Decision Support, Software and Portfolio Assessment, or Strategic and Long-Term Planning. Select scope/context, ask a question and generate an illustrative deterministic report. Follow the citations back to exact preview records; download the evidence brief as text. No external model or paid service is used.
6. Administration: filter the fictional responsibility directory, inspect a lead, and browse the governance/permission/status sections. Account preferences are local UI examples, not provider settings.

## What works, and what does not

- **Working isolated preview:** all interactions above. Nine coherent fictional records across nine municipal units. Preview changes use this browser tab's sessionStorage; no Auth identity, BRI grant, API write, hosted seed, or protected data is involved. Dashboard/Intelligence use the original published scenario, not simulated review overrides.
- **Protected integration implemented:** existing organisation, knowledge/source readers and directory remain behind real authorization. Selected organisation nodes now use an independent exact-node request. Provenance is progressively disclosed. Account info selects only the verified caller's ID/email/confirmation. The missing `/v1/me/workspace` backend contract has been restored from the reviewed AM8 read-only implementation; platform status cannot confer tenant authority.
- **Not operationally enabled:** product-owner native platform appointment and signed-in BRI navigation. Existing password/TOTP/sign-out interfaces are preserved; this assignment did not grant authority, change credentials or accept provider-lifecycle risk. One exact separately approved initial platform appointment through the existing restricted routine remains the provisioning action, not an implicit role grant or new subsystem. The final live Owner ceremony is not cleared. Customer accounts/activation are unchanged.
- **Not connected to live backend in preview:** actual CSV/XLSX upload/processing, review mutations, catalogue mutation, publication/withdrawal, recovery or external AI. Their public interactions are explicitly fictional/local, not an assertion that processing occurred. Existing accepted parsers, protected APIs and immutable governance are preserved; held A19.3 and suspended AM15 are not imported.

## Verification

- Standard `npm run build` and `npm run typecheck` passed.
- Frontend: 249 passed, 1 pre-existing opt-in skip, no failures.
- Focused backend/API/identity/session/packaging: 50 passed. Additional signed restricted PostgreSQL fixtures for the extracted reader: 49 passed in an offline snapshot (overlaps the unit cases; do not sum these totals).
- Chromium walkthrough: 11 multi-step checks, desktop and 390px mobile, no uncaught errors, no preview protected-API requests or external requests. Citation follow-through, required-field validation, local submission/review/correction and actor separation exercised.
- Unsigned protected pages redirect; protected API returns 401. Built client assets were checked for exact privileged project credentials; none found. No key is placed in browser configuration except the publishable key.
- Evidence and nine screenshots: `/home/black/.hermes/evidence/BRI/DEMO-02/`. Representative files: `dashboard.png`, `knowledge-detail.png`, `knowledge-review.png`, `intelligence.png`, `mobile-knowledge.png`.

## Local restart

Do not start a duplicate while port 3103 is occupied. From WSL:

```sh
export PATH="$HOME/.hermes/tools/node-26.12.1-linux-x64/bin:$PATH"
cd /home/black/.local/share/bri-demo-01/web
npm run dev
```

The local ignored `.env.local` contains only public Supabase configuration plus the server-side API origin; no database URL or secret/admin key was copied. The current public preview requires no API connection. Protected backend networking is not enabled just by building. Local HTTP to exact loopback is supported only in local development; hosted/remote origins must remain HTTPS with certificate checks.

## Deployment decision and Git

Branch `demo/demo-02`; recoverable DEMO-01 checkpoint `33b4699e7b9e993bee6e8e0d166dcaf1d46cf591`. DEMO-02 receives a separate local checkpoint. Nothing pushed or deployed.

For the quickest hosted walkthrough, approve the fictional frontend-only protected Vercel preview using `vercel.frontend-only.json` and the existing GitHub repository. For backend integration, root `vercel.json` packages Next.js plus a private FastAPI service, reusing the accepted ASGI object; no workstation backend is assumed. The generated private service URL must be verified compatible with the strict HTTPS-origin proxy (or an explicitly approved reachable HTTPS API origin supplied). Do not weaken the validator. Actual Vercel build, protection configuration and service binding behavior remain unverified; no subscription or paid resource was created. See `architecture/vercel-preview.md` for exact settings.

Morning owner actions: review the local walkthrough; approve which candidate to push and whether to deploy the frontend-only protected preview. No login, new mailbox or extra human is required to review the preview. Native appointment and demonstration authentication approval remain separate before enabling actual data access. All commercial production gates, RLS/tenant isolation and the outstanding A19.2 finding remain in force.
