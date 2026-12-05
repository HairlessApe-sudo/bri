# DEMO-06R recovery checkpoint — 2026-12-05

## Provenance

Workspace `/home/black/.local/share/bri-demo-01`, branch `demo/demo-03`, parent `9d11485580b7cbe17242557631306d7c98802457`. Original repository branch/worktree untouched. All 46 untracked archive file bytes exactly matched `/home/black/Documents/BRS-Recovery/DEMO-05-20261202-133833/untracked-files.tar.gz`; the three tracked-file diffs exactly matched its binary patch. No reset, stash, restoration or reimplementation.

The recovered SQL already contained the two candidate corrections made after the prior core HOLD. Those corrections were not newly authored in DEMO-06R. Original private XLSX guards/ACLs remain unchanged. Candidate tree `a96b6792300b24b617eb962e9991a090b1310ce3` was independently reviewed from a frozen export; both original findings closed with bounded PASS. Report: `/home/black/.hermes/evidence/BRI/DEMO-06R/review-hosted-corrections.md`. Independent run: 11 focused tests, zero skips, exit 0. No deployment approval.

## New verification

- Local Next login and preview: HTTP 200 on port 3103.
- FastAPI `/live` 200 and `/ready` 200 on loopback port 8000, auth disabled pending Owner ceremony.
- Node server-side fetch using the frontend's actual `BRI_API_ORIGIN`: `/ready` 200. This is connection/configuration evidence, not authenticated browser proxy verification.
- Project-pinned connection: verify-full TLS, `postgres` database, session/current user `bri_app`, no elevated role flags, no role memberships. No application content read.
- Restricted migrator read-only ledger: 33 entries, digest `4b97b7c46977cbf8e0d72ffbe77c5b7381a7dcda0675e35af965577866b82133`; temporary executor absent. Evidence `/home/black/.hermes/evidence/BRI/DEMO-06R/installed-ledger.json`.
- Focused hosted metadata/TCP suite: 11 passed, zero skips, exit 0 before review; reviewer separately repeated it on frozen source. These runs overlap and are not additive coverage.
- Integrated affected package run: 38 tests, 37 passed, one error caused by absent local `cryptography`, no skips. Hosted core/storage/worker/extension-generation checks passed. The error occurred in signed rollout binding after the disposable 47-row apply; it was not ignored.
- Installed missing test dependency into the existing project venv (`cryptography 51.0.1`, cffi 2.1.1, pycparser 3.12). Reran ONLY the failed `test_demo05_operations_extension_postgres` module: one passed, zero skips, exit 0. That run exercises actual isolated 45→46→47 transitions, preserved prior definitions/ACLs, prefix/checksum negatives, signed full-ledger binding, onboarding, audit rollback and retirement/replay. Do not describe the original integrated invocation as all-green.

Commands use `PYTHONPATH=.:src:tests`, existing project Python, and `BRI_TEST_PG_BIN=/home/black/.local/share/bri-tools/postgresql16/extracted/pgserver/pginstall/bin`. The old scratch PG16.2 cache had expired; recovered exact engine 16.2 binaries from PyPI `pgserver==0.1.4` cp312 Linux wheel without installing its Python module. Wheel SHA256 `1a5d07c61d51f2abfef4ef61e2ef5cd014b994f7e09de8d3c140d2cf370e84a8`. PG17 tools were reused, not reinstalled/requalified. Docker daemon queried successfully as current user, version 29.1.3; no Compose or operational database started.

## Coherent proposal alignment

Regenerated BOTH compatibility predecessor and explicit extension using unchanged reviewed `scripts/demo05/operations/hosted_compatibility.py`, binding the recovered/reviewed boundary SQL. Original 45 pins remain unchanged.

- `0049_0_hosted_ingestion_compatibility`: `0a2e0fa4da8c4634ba1321646fd46ec759a8d98ff3094f00ea8f475e37289b58`
- `0049_hosted_ingestion_boundary`: `1023329b62546a67269ea0de59cb99dd6798d7d6857e359c3230dd0d2c7a9a81`

The scoped reviewer assessed the boundary, not generated manifest alignment. Deterministic generation and actual isolated 47-row operational replay qualified the alignment separately. Existing reviewed operations/hosting evidence remains historical evidence and is not represented as a new complete suite run.

## Actual product limits

No real Supabase password/TOTP authentication or BRI platform authorization has been demonstrated. No hosted migrations, role provisioning, appointments, invitations, customer activation/grants, provider setting writes, deployment or seeding. Preview remains explicitly fictional. Isolated signed HTTP/database tests are not live user workflows. A15/A18 release boundaries, held publication, AM15/A19.3 suspension and Zilvermeer/n8n exclusions remain unchanged.

Integration handover: `docs/integrations/BRS-CONTROL-CENTRE.md`, with running OpenAPI snapshot. No M2M principal or new endpoint invented.
