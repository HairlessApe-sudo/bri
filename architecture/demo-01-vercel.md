# DEMO-01 — Vercel integration (documentation only)

Checked against official docs on 2026-12-01. Scope: approved base `79c9fa9` plus inherited AM8 UI; no deployment, push, auth/provisioning rewrite, new platform service, or database change. Existing ledger33 remains untouched.

## Frontend: exact existing-project settings

In Vercel Project Settings → Build and Deployment, use Root Directory `web`, framework **Next.js**, Install Command `npm ci`, Build Command `npm run build`, Output Directory **framework default** (leave override off; not `out`), and no custom Start Command. These map to the checked-in `web/package-lock.json` and `web/package.json`; Vercel supports selecting an application subdirectory.[1]

Configure the approved hosted-development target separately for each intended Vercel environment; do not silently give arbitrary previews production credentials:

```dotenv
BRI_UI_AUTH_MODE=supabase
BRI_API_ORIGIN=https://<approved-api-host>
NEXT_PUBLIC_SUPABASE_URL=https://<approved-project>.supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<publishable-key-only>
```

`BRI_API_ORIGIN` is server-only and must be an origin, without credentials, path, query or fragment. Do not set it to the frontend origin (proxy recursion), localhost, a WSL address, or a workstation tunnel. Hosted Vercel cannot reach the local FastAPI process. Leave `BRI_UI_DEV_IDENTITY` unset. Keep the existing browser → `/api/bri/...` → Next server proxy → API flow and bearer-token handling; no browser-selected target or identity.

Credential boundary: only the Supabase URL/publishable key are deliberately browser-visible. `DATABASE_URL`, privileged Supabase keys, migration credentials and API secrets do not belong in frontend/public variables. Backend-only settings are `BRI_ENVIRONMENT=hosted-development`, `BRI_AUTH_MODE=supabase`, `BRI_DEV_AUTH_ENABLED=false`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, and the separately approved least-privilege `DATABASE_URL`. Do not copy local dotenv files or migration credentials into Vercel. No credentials were collected here.

## Backend decision

**For the unchanged source, retain the frontend-only Vercel project and require an independently reachable, approved HTTPS API before an end-to-end hosted demo. No API host is provisioned or approved by this note.** A separate native FastAPI Vercel project is a candidate, not an already working configuration: its root must be repository root (to retain `requirements.txt`, `src/bri`, and runtime assets), not `api/` (currently documentation only). Native FastAPI accepts a custom module entrypoint through `tool.vercel.entrypoint`; existing app is `bri.api.main:app`, requiring `src` import-path/package preparation.[2]

**Same-project FastAPI is genuinely supported now:** Vercel Services (Beta, all plans) can build Next.js and FastAPI together. It requires project root `.`, a root services configuration, frontend service root `web`, backend service root `.`, `framework: fastapi`, explicit entrypoint/import setup, and a frontend binding `{ "type": "service", "service": "backend", "format": "url", "env": "BRI_API_ORIGIN" }`.[4][5][6] Route public traffic only to the frontend, not directly around the existing proxy. This is a future candidate, not an applied config: the generated URL is a runtime URL base, while today's proxy requires a fixed HTTPS origin with no path. Verify actual binding compatibility before approval; do not weaken that validation speculatively. Bindings do not replace application authentication and do not resolve during builds.[5]

Python **3.14 is currently supported** (3.12 is default); explicitly pin 3.14 for a future Python deployment. `psycopg[binary]==3.3.9` and all pinned dependencies still require a real Vercel Linux build/import smoke test; documentation support is not proof of wheel compatibility. Native Python Functions have a standard 500 MB uncompressed bundle limit.[3] They are request runtimes, not the existing long-running Uvicorn/`PORT` launcher. Do not claim local workers, local files, or a local database become hosted automatically. No custom certificates, CA infrastructure, or TLS bypass is needed or authorized.

## Concrete local checks (no deployment)

```sh
cd /home/black/.local/share/bri-demo-01/web
npm ci
npm test
npm run typecheck
npm run build
# Future API packaging check, in an isolated Python 3.14 environment:
cd /home/black/.local/share/bri-demo-01
python3.14 -m pip install --dry-run -r requirements.txt
PYTHONPATH=src python3.14 -c 'from bri.api.main import app; print(type(app).__name__)'
```

Commands are operator instructions, not claims of a hosted build. Hosted acceptance remains blocked on approved API hosting, dependency/import verification, environment-specific identity settings and reachable approved database networking. No DB migrations, deployment commands, or hosted mutations are part of this document.

## Sources

[1] https://vercel.com/docs/builds/configure-a-build
[2] https://vercel.com/docs/frameworks/backend/fastapi
[3] https://vercel.com/docs/functions/runtimes/python
[4] https://vercel.com/docs/services
[5] https://vercel.com/docs/services/bindings
[6] https://vercel.com/docs/services/config-reference
