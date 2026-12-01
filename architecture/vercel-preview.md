# Protected preview packaging (approval required)

## Exact choices

Run from the **repository root**, not `web/`. Root `vercel.json` uses current
Vercel `services`: Next.js (`web`) plus accepted FastAPI (`.`), Python 3.14,
`api/index.py`. Only the frontend has public ingress. No experimentalServices,
legacy `builds`, synthetic identities, migrations, or backend rewrite are enabled.
The adapter adds `src` to Python's import path and exports the **same app object**
as `src/bri/api/main.py`; it does not rewrite the application.

For an explicitly frontend-only preview, select `vercel.frontend-only.json` with
Vercel CLI `--local-config vercel.frontend-only.json` (or use that file as root
`vercel.json` in an approved deployment export). This does not ship a Python
service. UI/demo fixtures and their isolation are a separate frontend concern.

**Neither option has been deployed.** A deployment command is intentionally not
run: user approval, designated existing account/project, and verified Deployment
Protection are required first. Do not buy services, create accounts, push, or
apply migrations as part of this packaging change. Do not deploy the development
custom bridge or `web/local-workspace` as the Next.js service.

## Preview environment and connection gate

Configure only the approved **Preview** environment, never Production:

- `BRI_ENVIRONMENT=hosted-development`
- `BRI_DEV_AUTH_ENABLED=false`
- `BRI_AUTH_MODE=disabled` initially (default). Protected backend requests return
  503; `/live` reports process liveness, not database or hosted readiness.
- `BRI_AUTH_MODE=supabase` only after existing hosted-development identity and
  restricted database configuration are approved. Use approved `SUPABASE_URL`,
  publishable key, and non-owner `DATABASE_URL` through the provider's secret
  environment UI, not this file. No service-role/admin key belongs in browser
  configuration; do not copy any local `.env.local` into a deployment.
- Keep frontend auth/proxy environment aligned with the chosen approved lane.
  The backend adapter refuses development/production environments, synthetic
  mode, and any non-false development-auth switch before importing the app.

`BRI_VERCEL_BACKEND_URL` is an explicit **server-only generated binding** on the
frontend. It is intentionally **not** `BRI_API_ORIGIN`: there is no automatic
fallback from strict HTTPS validation to an undocumented internal URL scheme or
path. Official binding documentation promises an absolute deployment-aware URL
base, but does not guarantee its scheme/path satisfy this application's strict
HTTPS **origin-only** validator. Do not weaken that validator.

Before enabling real frontend-to-backend requests, approve an exact HTTPS
`BRI_API_ORIGIN` compatible with the existing proxy. If the generated binding
cannot satisfy it, retain fail-closed behavior and use an explicitly approved
HTTPS backend origin only after its routing/protection is qualified. The checked-in
backend has no public ingress, so inventing `https://<preview>/backend` will NOT
make it reachable. Public host/path routing is a separate approval/configuration
decision; a service rewrite's `destination.path` changes route lookup, not the
path seen by FastAPI. No public backend prefix or bypass token is added here.

Bindings grant reachability, **not application authorization**; they bypass the
public firewall/Deployment Protection pipeline. Keep existing token verification,
session and tenant authorization. Protect the preview frontend at Vercel before
sharing it. An authenticated hosted workspace is not qualified by these tests.

## Local verification

Existing isolated interpreter (no install or environment mutation required):

```sh
PY=/home/black/.hermes/cache/scratch/am15-venv/bin/python
"$PY" -m pip check
"$PY" -m pip install --dry-run --no-index -r requirements.txt
"$PY" -m unittest discover -s tests -p test_vercel_packaging.py -v
```

All nine pinned direct requirements and their current transitive dependencies
were already installed in that Python 3.14.9 venv. Import and in-process requests
passed. Real `uvicorn api.index:app --host 127.0.0.1` was exercised in a private
loopback-only network namespace: `/live` 200; protected organization structure
503 with auth disabled. No database/provider requests, secrets, or hosted calls.
This verifies import/runtime packaging locally, **not a Vercel build** or a fresh
remote dependency resolution. No Python wheel build is necessary for this src
adapter. The existing requirements do not lock transitive versions.

Both JSON files were checked against the current official schema with
`jsonschema.Draft202012Validator(schema).validate(config)` using an existing
system jsonschema. The upstream schema declares draft-04 while containing newer
numeric `exclusiveMinimum` keywords; ordinary `jsonschema.validate` rejects the
schema itself, not these configurations. Focused offline tests assert the exact
service roots, entrypoint, no public backend ingress, and fail-closed defaults.

## Sources and remaining gates

Official references checked 2026-12-01:

- https://vercel.com/docs/services — current Services supports Next.js + FastAPI
  in one project; `services` replaces earlier experimental configuration.
- https://vercel.com/docs/services/config-reference
- https://vercel.com/docs/services/bindings
- https://vercel.com/docs/services/routing
- https://openapi.vercel.sh/vercel.json
- https://github.com/vercel/examples/tree/main/services/nextjs-fastapi

Remaining: approval to deploy to the designated protected Preview; actual Vercel
build/limits verification; exact HTTPS backend-origin/binding compatibility;
existing hosted identity/database readiness; frontend acceptance. These files
add no workspace/identity method, AM15, held migration 0041/A19.3, grant, or data.
