# DEMO05 WP1 — bounded hosting operations

**Status: implemented locally; not deployed. Verified December 2, 2026.** This is a provider-operations companion, not the consolidated release runbook. No provider resource, subscription, deployment, domain, account credential, database or n8n service was created or changed. Parent owns commits/pushes. Runtime settings remain owned by the backend work package and `architecture/demo-03-hosting.md`.

## What the helper actually does

`python scripts/demo05/hosting.py {plan,apply,readback} --config PRIVATE_TARGET_JSON`

- `plan` is offline: prints pinned non-secret target metadata, variable **source names**, exact write argv and a SHA-256 approval identifier. It never resolves variable values, authenticates or runs a CLI.
- `apply --approve-target-cost SHA256_FROM_REVIEWED_PLAN` requires that exact configuration digest, `existing_dedicated=true`, `no_additional_spend=true`, a non-secret capacity-receipt reference and a future timezone-qualified expiry. These are **operator attestations**, not a live billing API check or cryptographic proof of Owner identity. Review actual capacity before asserting them. The digest covers target/variable-name/source-name bindings, **not secret values**; use the approved private input set in that same ceremony.
- Before any env write, checks provider-returned project/workspace/team/service/environment identity against the manifest. Railway additionally requires one accessible, non-deleted environment/service instance and the exact dedicated name `bri-demo05-api`. Vercel requires `bri-demo05-web`, exact team/project IDs and effective project Root Directory `web`. Any missing/unknown JSON shape fails closed; fixtures are not provider qualification.
- Reads configured variables, changes only unequal allowlisted keys, sends each value on stdin, immediately rereads that exact target and checks equality. Repeating an already-converged apply issues no env writes. All requested values must still match in the final snapshot. Neither helper invocation retries nor rolls back a failed/ambiguous write; some earlier keys may already have changed. After failure, inspect independently, then make a new explicit operator decision. Do not blindly rerun apply.
- Railway links only inside a new private scratch directory and writes with `--skip-deploys`. Vercel pins `VERCEL_ORG_ID`/`VERCEL_PROJECT_ID` in the child environment and uses **Preview + branch `demo/demo-03` only**. Ambient application/source variables and arbitrary CLI override variables are not inherited. No shell is used. CLI stdout/stderr are captured, never replayed; reports contain names and presence/equality booleans, not values or secret hashes.
- `readback` makes no remote writes; Railway does create a disposable **local** link to read the exact target. It requires the same private expected-value inputs and exits nonzero on any mismatch. Its `configuration_scope` is **provider variables, not running deployment**. It does not claim that a build, runtime, MFA, restricted database login or spend boundary has been qualified.
- There is no `create`, `deploy`, `delete`, `migrate`, `invite`, `appoint`, production or n8n action. Unknown fields/variables/providers and noncanonical Railway UUIDs are refused. Never repurpose the BRS parser service. Different preexisting dedicated names require a reviewed policy/test change, not automatic rename or fallback.

The Railway env/link/status syntax and raw project output are documented by Railway.[2][3][4]

Explicit `status --project ... --environment ...` and its identity fields were also checked against current official CLI source.[21][22]

Vercel env add accepts stdin and `--force`, and env run can read branch-specific Preview Config values without writing an env file.[12] All five allowlisted keys are explicitly `--type config`: mode, origins and public Supabase configuration are nonsecret. Secret values are withheld from local readback after saving, so Secret is incompatible with this helper's exact equality checks.[31][32] Unknown future keys (including secrets) fail closed; adding one requires separate reviewed classification and tests, not prefix inference or bypassing readback.

Vercel project identity is read with the CLI API GET endpoint; accountId/rootDirectory are part of its documented project response.[14][15]

## Real local authentication discovery

Only provider-specific locations and named provider environment variables were checked; no unrelated application credential store was searched, and no secret values were read/printed.

| Check | Actual result |
|---|---|
| `vercel`, `railway`, `gh`, `vercel.cmd`, `railway.exe` in this process PATH | Not found |
| `~/.railway/config.json` | Absent |
| `~/.config/com.vercel.cli/auth.json`, `~/.local/share/com.vercel.cli/auth.json` | Absent |
| Windows user's `.railway/config.json` | Absent |
| Windows `AppData/Roaming/com.vercel.cli/auth.json`, `AppData/Local/com.vercel.cli/auth.json` | Absent |
| `RAILWAY_TOKEN`, `RAILWAY_API_TOKEN`, `VERCEL_TOKEN` | Unset |
| `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | Unset |
| Repository `.vercel/project.json`, `web/.vercel/project.json`, `.railway` | Absent |

This does not prove that no account or credential exists elsewhere. Runtime-image variable names are not account authorization. No authenticated provider identity, actual target ID, allowance, URL or deployment status is known here.

## Pinned user-scoped CLI bootstrap (Linux x86_64)

Official registry `latest` on December 2, 2026 resolved **Vercel 68.2.0** and **Railway 5.77.1**, not guessed versions.[23][24]

`scripts/demo05/hosting/toolchain-lock.json` pins the Vercel native package's SHA-512 SRI and the Railway release asset's SHA-256. The native Vercel binary is the official matching Linux x64 package; Railway's npm postinstall would fetch a binary, so this procedure deliberately avoids npm lifecycle scripts and downloads the checksum-pinned official release asset directly.[25][26]

The following bootstrap writes only a new private prefix under the current HOME. It is **not a global install**, never reads account credentials, and runs only `--version` with a clean environment and temporary HOME. It does not invoke login, whoami, env, deploy, subscriptions or a provider API. Run from the repository root with Python 3.12+ on Linux x86_64; it refuses an existing prefix rather than overwriting tools. No persistent PATH or shell profile change is made automatically.

```sh
export DEMO05_TOOLCHAIN_PREFIX="$HOME/.local/share/bri-demo05-toolchain-68.2.0-5.77.1"
python - <<'PY'
import base64, hashlib, io, json, os, pathlib, platform, subprocess, tarfile, urllib.request
def require(condition, message='unsupported platform or unsafe private prefix'):
    if not condition:
        raise SystemExit(message)
require((platform.system(), platform.machine()) == ('Linux', 'x86_64'))
lock = json.loads(pathlib.Path('scripts/demo05/hosting/toolchain-lock.json').read_text())
prefix = pathlib.Path(os.environ['DEMO05_TOOLCHAIN_PREFIX']).expanduser().absolute()
require(prefix.resolve() == prefix and prefix.is_relative_to(pathlib.Path.home().resolve()))
prefix.mkdir(parents=True, mode=0o700, exist_ok=False)
(prefix/'bin').mkdir(mode=0o700); (prefix/'version-home').mkdir(mode=0o700)
for item in lock['binaries']:
    require(item['name'] in {'vercel', 'railway'})
    raw = urllib.request.urlopen(item['url'], timeout=120).read()
    digest = hashlib.new(item['hash_algorithm'], raw).digest()
    actual = digest.hex() if item['digest_encoding'] == 'hex' else base64.b64encode(digest).decode()
    require(actual == item['digest'], 'artifact checksum mismatch')
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        member = archive.getmember(item['archive_member'])
        require(member.isfile(), 'expected one regular executable, not a link')
        target = prefix/'bin'/item['name']
        target.write_bytes(archive.extractfile(member).read()); target.chmod(0o700)
clean = {'HOME': str(prefix/'version-home'), 'PATH': '/usr/bin:/bin', 'CI': 'true',
         'VERCEL_TELEMETRY_DISABLED': '1', 'NO_UPDATE_NOTIFIER': '1', 'NO_COLOR': '1'}
for item in lock['binaries']:
    subprocess.run([str(prefix/'bin'/item['name']), '--version'], env=clean, check=True, timeout=30)
PY
# Current shell only, after checksum/version success:
export PATH="$DEMO05_TOOLCHAIN_PREFIX/bin:$PATH"
railway --version
vercel --version
```

**Actual local qualification:** the pinned archives were downloaded and checksum-verified in private scratch; `railway --version` returned `railway 5.77.1` and `vercel --version` returned `68.2.0` / native CLI. `railway status`, `variable set`, `link`, and `vercel env add`, `env run`, `api` **help-only** commands all exited 0 with matching required flags. Binaries remain available at `$TMPDIR/demo05-vetted-toolchain/{railway,vercel}`; they were not put in the process/global PATH or logged in. Use the bootstrap above for a durable private prefix; scratch is automatically pruned. This is CLI availability/syntax qualification, not target/authentication qualification.

## Matching PostgreSQL 17 clients — existing durable tools first

PostgreSQL 17.12 is already durably installed and qualified. Use [the durable PG17 tools instructions](demo05-pg17-tools.md) first, including its explicit private `LD_LIBRARY_PATH`; no installation or rebuild is an operator prerequisite. That document records actual paths, authenticated package provenance and disposable recovery evidence. The source-build procedure below is retained only as an **OPTIONAL fallback/reproduction**, not the selected current toolchain.

### OPTIONAL fallback — private source build and historical availability

The host initially had no `psql`, `pg_dump`, `pg_restore`, `pg_config` or `/usr/lib/postgresql/17/bin` client executables. The highest available official PG17 source minor was **17.12**, whose source archive SHA-256 is pinned in the same lock.[27][30]

PostgreSQL's official source requirements include Flex/Bison/Perl, a compiler/make and OpenSSL for encrypted client connections. The official build instructions support client-only installation; this procedure builds/installs only libpq, psql and the pg_dump family into a private prefix, never initializes/starts a server or connects to a DB.[28][29]

On this Ubuntu 26.04 x86_64 host, GCC/make/Perl, runtime OpenSSL/zlib and `dpkg-deb` were present, but parser tools/development headers were missing. The lock includes the **exact tested** bison/flex/m4/libssl-dev/zlib1g-dev versions and SHA-256 values from the existing Ubuntu APT metadata. Official Ubuntu archive/security downloads returned 403; the checksum-identical public packages were successfully obtained from the kernel.org Ubuntu mirror. Packages are **extracted privately with `dpkg-deb --extract`, not installed**, and no package-maintainer scripts or APT account/repository changes run. These dependency pins are Ubuntu 26.04-specific, not instructions to install another distro's packages system-wide.

```sh
export DEMO05_PG17_PREFIX="$HOME/.local/share/bri-demo05-pg17-17.12"
export DEMO05_PG17_WORK="$HOME/.cache/bri-demo05-pg17-build-17.12"
python - <<'PY'
import hashlib, json, os, pathlib, platform, subprocess, tarfile, urllib.request
def require(condition, message='unsupported platform or unsafe private prefix'):
    if not condition:
        raise SystemExit(message)
require((platform.system(), platform.machine()) == ('Linux', 'x86_64'))
pin = json.loads(pathlib.Path('scripts/demo05/hosting/toolchain-lock.json').read_text())['postgresql']
root = pathlib.Path(os.environ['DEMO05_PG17_WORK']).expanduser().absolute()
prefix = pathlib.Path(os.environ['DEMO05_PG17_PREFIX']).expanduser().absolute()
for path in (root, prefix):
    require(path.resolve() == path and path.is_relative_to(pathlib.Path.home().resolve()))
    require(not path.exists(), 'use a new private directory; never overwrite existing clients')
root.mkdir(parents=True, mode=0o700); prefix.mkdir(parents=True, mode=0o700)
deps = root/'deps'; deps.mkdir(mode=0o700)
for item in pin['ubuntu_26_04_build_dependencies']:
    raw = urllib.request.urlopen(item['url'], timeout=90).read()
    require(hashlib.sha256(raw).hexdigest() == item['sha256'], 'dependency checksum mismatch')
    deb = root/(item['name']+'.deb'); deb.write_bytes(raw)
    subprocess.run(['dpkg-deb', '--extract', str(deb), str(deps)], check=True)
# Development linker names target the already-installed runtime libraries, privately only.
for name in ('libssl.so.3', 'libcrypto.so.3', 'libz.so.1'):
    installed = pathlib.Path('/usr/lib/x86_64-linux-gnu')/name
    require(installed.is_file(), 'required system runtime library missing')
    (deps/'usr/lib/x86_64-linux-gnu'/name).symlink_to(installed)
raw = urllib.request.urlopen(pin['url'], timeout=120).read()
require(hashlib.sha256(raw).hexdigest() == pin['sha256'], 'source checksum mismatch')
archive = root/'source.tar.bz2'; archive.write_bytes(raw)
with tarfile.open(archive) as source: source.extractall(root, filter='data')
source = root/('postgresql-'+pin['version'])
clean = {'HOME': str(root), 'PATH': str(deps/'usr/bin')+':/usr/bin:/bin', 'LANG': 'C.UTF-8',
         'TMPDIR': os.environ['TMPDIR'], 'BISON_PKGDATADIR': str(deps/'usr/share/bison'),
         'M4': str(deps/'usr/bin/m4'),
         'CPPFLAGS': '-I'+str(deps/'usr/include')+' -I'+str(deps/'usr/include/x86_64-linux-gnu'),
         'LDFLAGS': '-L'+str(deps/'usr/lib/x86_64-linux-gnu'),
         'OPENSSL_CFLAGS': '-I'+str(deps/'usr/include'), 'OPENSSL_LIBS': '-lssl -lcrypto'}
subprocess.run(['./configure', '--prefix='+str(prefix), '--with-ssl=openssl',
                '--without-icu', '--without-readline'], cwd=source, env=clean, check=True)
subprocess.run(['make', '-j2', '-C', 'src/backend', 'generated-headers'], cwd=source, env=clean, check=True)
for component in ('src/interfaces/libpq', 'src/bin/pg_dump', 'src/bin/psql'):
    subprocess.run(['make', '-j2', '-C', component], cwd=source, env=clean, check=True)
for component in ('src/interfaces/libpq', 'src/bin/pg_dump', 'src/bin/psql'):
    subprocess.run(['make', '-C', component, 'install'], cwd=source, env=clean, check=True)
for tool in pin['required_clients']:
    subprocess.run([str(prefix/'bin'/tool), '--version'], env=clean, check=True)
PY
# Availability only; no DB URL, connection or migration is used:
"$DEMO05_PG17_PREFIX/bin/psql" --version
"$DEMO05_PG17_PREFIX/bin/pg_dump" --version
"$DEMO05_PG17_PREFIX/bin/pg_restore" --version
```

**Actual result:** the same private source build/commands completed in scratch; all three clients returned `(PostgreSQL) 17.12`, with OpenSSL/zlib enabled. Existing live artifacts are `$TMPDIR/demo05-vetted-pg17/installed/bin/{psql,pg_dump,pg_restore}`. The scratch receipt contains dependency hashes and build logs. Initial build recovery required the alternate checksum-verified mirror and explicit private `M4`/`BISON_PKGDATADIR`; those corrections are included above. No `sudo`, global install, DB connection, SQL, restore, account creation or provider mutation occurred. Matching major-version availability is not database target/grants qualification; use the existing privileged ceremony's private service/passfile boundary if later authorized, never a secret DSN on the command line.

## Operator gates and authentication

1. Authenticate to the **existing** provider accounts; do not sign up, create/rotate tokens, buy a subscription, change account credentials, or install globally. The pinned user-scoped bootstrap below supplies vetted CLI binaries without account operations. Check their versions/help before use; version/help-only scratch qualification is not authenticated provider acceptance. A CLI/output mismatch is a stop, not permission to guess.
2. In each intended workspace/team dashboard, inspect current plan, billing cycle, remaining included/prepaid allowance, current/projected usage, other existing workloads, expiration, build/traffic exposure, and overage behavior. Record a dated non-secret receipt with a short validity window. **No additional spend** must be demonstrable; otherwise stop. Never alter shared/workspace limits without separate authorization.
3. Railway cost controls distinguish a soft notification from a compute hard limit that takes workloads offline. The current documented minimum compute hard limit is $10: a hard-limit control is **not** proof of zero new spend, and affects other workloads in the workspace.[10] Read-only usage evidence can be obtained with `railway usage --workspace "$WORKSPACE_ID" --json`; inspect billing/allowances privately too.[9] Vercel spend management does not stop existing Preview deployments serving and being billed when production is paused.[20] A balance, free-trial label or alert is insufficient by itself.
4. Identify an **existing dedicated** development API service and Preview project. If none exists, first confirm creation fits already available capacity; prefer dashboard creation of an **empty** Railway service under the exact existing project. Do not attach Git/image/template/database during creation: those may start work. CLI creation cannot encode this capacity proof. Record IDs after readback. Do not create any resource merely to complete this checklist.
5. Copy the example manifests to a **private location outside the repository**. Replace all placeholder IDs; preserve only the approved dedicated DEMO05 names/branch. Set capacity flags and timezone-aware short expiry only after approval. Config contains no secret values. Example manifests deliberately have false flags and expired approval, so they cannot apply.
6. Inject the **existing** approved values into the private `DEMO05_*` source environment using the normal secret manager/terminal secret prompt. Do not paste credentials into chat, shell argv/history, files in the repository or reports. Disable shell tracing. No new credentials are requested or generated.

Supported auth commands/mechanisms (operator-only, **not run here**):[1][11][19]

```sh
railway login                     # sign in to existing account
railway login --browserless       # alternative, not a second required login
railway whoami
vercel login                      # sign in to existing account
vercel whoami
# CI: inject an EXISTING RAILWAY_TOKEN (project/environment scope), or an
# EXISTING RAILWAY_API_TOKEN (account/workspace scope), in private process env.
# Vercel: EXISTING VERCEL_TOKEN in private process env, NEVER --token VALUE.
# Avoid exporting both Railway token types: select the intended auth scope.
```

A project token may not support every identity/link read the helper requires; if access is insufficient, stop and use an already-authorized account/workspace session or dashboard. Do not weaken the identity check or mint a broader token. Provider auth remains the provider's boundary, not the capacity attestation.

## Plan → explicit approval → apply → readback

```sh
# Safe offline command dry-runs; these are real, deliberately non-applicable templates.
python scripts/demo05/hosting.py plan --config scripts/demo05/hosting/railway.target.example.json
python scripts/demo05/hosting.py plan --config scripts/demo05/hosting/vercel.target.example.json
# Optional staged-hosted config remains disabled; no role/volume provisioning:
python scripts/demo05/hosting.py plan --config scripts/demo05/hosting/railway.hosted-staged.target.example.json

# Later, ONLY with confirmed target + capacity + approved private values:
python scripts/demo05/hosting.py plan --config "$PRIVATE_RAILWAY_TARGET"
# Human reviews that plan/capacity receipt and explicitly supplies its non-secret hash.
python scripts/demo05/hosting.py apply --config "$PRIVATE_RAILWAY_TARGET" --approve-target-cost "$REVIEWED_RAILWAY_APPROVAL"
python scripts/demo05/hosting.py readback --config "$PRIVATE_RAILWAY_TARGET"

python scripts/demo05/hosting.py plan --config "$PRIVATE_VERCEL_TARGET"
python scripts/demo05/hosting.py apply --config "$PRIVATE_VERCEL_TARGET" --approve-target-cost "$REVIEWED_VERCEL_APPROVAL"
python scripts/demo05/hosting.py readback --config "$PRIVATE_VERCEL_TARGET"
```

Do **not** automatically pipe a generated digest into apply: that is not approval. Readback commands can capture secrets internally but print only comparisons. Do not run raw `railway variable list --json`, `vercel env pull` or an unfiltered env print into an agent transcript.

### Exact provider command contract

The helper executes these forms; ID/key/source placeholders below are non-secret. Railway link is in a new private scratch cwd, never the repository.[2][3][21]

```sh
railway status --project "$PROJECT_ID" --environment "$ENVIRONMENT_ID" --json
railway link --workspace "$WORKSPACE_ID" --project "$PROJECT_ID" --environment "$ENVIRONMENT_ID" --service "$SERVICE_ID" --json
# Captured internally, never replay raw values:
railway variable list --service "$SERVICE_ID" --environment "$ENVIRONMENT_ID" --json
# KEY's value arrives through a subprocess stdin pipe, NOT KEY=value or --variables:
railway variable set KEY --stdin --skip-deploys --service "$SERVICE_ID" --environment "$ENVIRONMENT_ID"

# Child env explicitly pins VERCEL_ORG_ID + VERCEL_PROJECT_ID, private VERCEL_TOKEN if used.
vercel api "/v9/projects/$PROJECT_ID" -X GET --scope "$ORG_ID" --non-interactive
# Internal stdout capture; Python probe emits ONLY requested key/value pairs to parent memory.
vercel env run --environment preview --git-branch demo/demo-03 --scope "$ORG_ID" --non-interactive -- python -c 'ALLOWLISTED_INTERNAL_PROBE'
# Existing/equal entries skipped; unequal entries set from stdin, --type explicit:
vercel env add KEY --environment preview --git-branch demo/demo-03 --force --type config --scope "$ORG_ID" --non-interactive
# ALL five allowlisted Vercel keys use Config; no DATABASE_URL/backend secrets on Vercel.
```

Vercel supports no-link operation with both private process target IDs; the helper deliberately avoids `vercel link --yes` and its setup defaults. If an operator needs local linking independently: `vercel link --project "$PROJECT_ID" --scope "$ORG_ID"` selects an explicit existing target; inspect the result and never accept unintended creation.[11][16]

Creation syntax verified for reference **only**: `railway init --name NAME --workspace WORKSPACE_ID --json` creates a project; `railway add --service NAME` creates an empty service in the linked project; `vercel project create NAME --scope ORG_ID` creates a project. These are **not helper actions and not currently authorized executions**. Railway databases can deploy automatically on add; never use database/template creation for this task.[5][6][13]

## Environment contract

Manifests map each target key to a private `DEMO05_*` source variable. Values below describe the contract; they are not credentials to create. Sources are the existing approved Supabase project `bwqdyibvuecgthtatrtv`, backend work-package runtime contract and operator-confirmed provider origins.

| Target | Names | Purpose/source and constraints |
|---|---|---|
| Railway | `BRI_ENVIRONMENT` | Existing runtime contract: `hosted-development` only |
| Railway | `BRI_AUTH_MODE`, `BRI_DEV_AUTH_ENABLED` | Exact `supabase` (already-authorized native hosted login) or `disabled`; synthetic auth is always refused and dev auth remains exactly `false`; neither setting appoints/invites anyone |
| Railway | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | Existing project's exact API URL and existing `sb_publishable_*` or qualified legacy public anon JWT from private custody; never service-role/secret key |
| Railway | `DATABASE_URL` | Existing restricted `bri_app` credential, not owner/bootstrap/migrator; exact direct or approved Session Pooler binding below, only `sslmode=verify-full` |
| Railway | `PGSSLROOTCERT` | Existing packaged public trust-root path `/app/deploy/supabase-root-2021.crt`; no trust-store/credential change |
| Railway/platform | `PORT` | Provider-supplied; helper intentionally does not write it |
| Vercel private Preview | `BRI_UI_AUTH_MODE` | Existing frontend contract (normally `supabase`); not authentication qualification or appointment |
| Vercel private Preview | `BRI_API_ORIGIN`, `BRI_WEB_ORIGIN` | Exact operator-confirmed canonical HTTPS backend/frontend origins, no path/trailing slash/query/userinfo; backend is Railway, not n8n or another workload |
| Vercel build-time public | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Existing exact-project URL and public browser key, available before build; never backend/database credentials |
| Helper only | `DEMO05_*` source names | Kept in helper process; not copied as provider variable names or inherited wholesale by CLI |

All five DB URL slots have **key-specific role validators**. Direct URLs require `db.bwqdyibvuecgthtatrtv.supabase.co:5432` and the bare role below. The already-approved **Session Pooler** is exactly `aws-1-eu-west-1.pooler.supabase.com:5432`, with username `<role>.bwqdyibvuecgthtatrtv`. Both explicitly accepted URI schemes (`postgresql` and `postgres`) are preserved unchanged and require database `/postgres`, a nonempty existing private password and exactly one query entry `sslmode=verify-full`. Wrong regions, lookalikes, transaction port 6543, another project, admin/migrator/cross-role logins and TLS overrides are refused before CLI execution. No credential rotation or additional policy decision is needed for either accepted shape.

| Railway target key | Required database role |
|---|---|
| `DATABASE_URL` | `bri_app` |
| `BRI_DEMO05_CSV_DATABASE_URL` | `bri_csv_intake` |
| `BRI_DEMO05_XLSX_DATABASE_URL` | `bri_xlsx_submitter` |
| `BRI_DEMO05_CSV_WORKER_DATABASE_URL` | `bri_csv_worker` |
| `BRI_DEMO05_XLSX_WORKER_DATABASE_URL` | `bri_xlsx_worker` |

Public-key slots additionally support existing legacy anon JWTs: canonical unpadded three-segment base64url, exactly header `{"alg":"HS256","typ":"JWT"}`, 32-byte signature shape, `role=anon`, exact `ref=bwqdyibvuecgthtatrtv`, and `iss=supabase` if supplied. Duplicate JSON claims, service-role/secret keys, other algorithms/types and caller-selected embedded keys/header fields are refused. This is **structural public-role/project classification**, not signature verification, expiration checking or provider acceptance. The real provider/native runtime still performs acceptance checks. Neither key shape nor a URL proves actual database ACLs. Existing private custody and runtime checks remain mandatory; no credential is generated, rotated or queried here.

### Default-off hosted contract staging

The source of the new names/role meanings is `docs/demo05-hosted-contract.json` version 1 (candidate, **not hosted-qualified**, `default_enabled=false`), cross-checked against the runtime role bindings. `railway.hosted-staged.target.example.json` can stage the four additional existing restricted URLs and canonical `BRI_DEMO05_VOLUME_ROOT=/data/bri-demo05`. It does not create roles, mounts, volume subscriptions or workers.

For native login, use the following non-secret values and keep the three hosted enablement/approval flags **exactly false**:

```sh
export DEMO05_BRI_ENVIRONMENT=hosted-development
export DEMO05_BRI_AUTH_MODE=supabase
export DEMO05_BRI_DEV_AUTH_ENABLED=false
export DEMO05_PGSSLROOTCERT=/app/deploy/supabase-root-2021.crt
export DEMO05_BRI_DEMO05_HOSTED_INGESTION_ENABLED=false
export DEMO05_BRI_DEMO05_HOSTED_WORKER_ENABLED=false
export DEMO05_BRI_DEMO05_VOLUME_APPROVED=false
# Only for staged hosted config; this is a path, NOT mount/volume approval:
export DEMO05_BRI_DEMO05_VOLUME_ROOT=/data/bri-demo05
# Existing DB/public-key/origin inputs arrive through private manager/prompt, never argv.
```

These are non-secret mode/path values; secret URL/public-key inputs must still be injected privately. `BRI_AUTH_MODE=supabase` is now directly applicable after the existing target/capacity approval and runtime qualification; there is no new Owner risk-acceptance request. A config apply is not a first-login/appointment operation.

`BRI_DEMO05_HOSTED_INGESTION_ENABLED`, `BRI_DEMO05_HOSTED_WORKER_ENABLED` and `BRI_DEMO05_VOLUME_APPROVED` cannot be set true by this helper while the hosted contract remains a candidate. The existing target/cost approval does **not** substitute for hosted worker/storage/ACL qualification. Existing enabled flags block unrelated config writes unless explicitly being disabled; final readback must show every such flag absent/false, including unrequested flags, and detects concurrent enablement drift. `RAILWAY_VOLUME_MOUNT_PATH` and `PORT` remain provider-owned, never helper-written. Later mount qualification must independently prove that the configured root is a real private mount matching the provider path, one replica and the API/separate-worker isolation contract. This is a technical qualification dependency, not an invitation to accept unqualified risk.

No hosted database connection, migration, worker launch, mount operation or account operation occurs in this helper.

## Deployment and effective runtime readback — separate gate

Prefer the existing reviewed Git delivery path; do not trigger it until all capacity/target/source/archive gates are met. Railway `up` can sign in/create resources interactively when unlinked, so do not use bare `railway up`, `-y`, `--new` or `--name` as a shortcut. `--detach` queues work; it does not prove success.[7]

Only after a distinct release decision, a frozen clean approved SHA, verified source exclusions, qualified runtime settings and a renewed capacity check, the documented **fallback** CLI syntax is shown below.

Railway source deployment and deployment-list commands are documented separately.[7][8]

Vercel Preview deployment and inspect/wait syntax are likewise provider-documented.[17][18]

```sh
# From exact approved repository root; no implicit setup, no production flags.
CI=true railway up --project "$PROJECT_ID" --service "$SERVICE_ID" --environment "$ENVIRONMENT_ID" --detach
# Read-only status, within independently verified explicit project link:
railway deployment list --service "$SERVICE_ID" --environment "$ENVIRONMENT_ID" --limit 5 --json

# Root Directory must already read back as web; exact branch/SHA verified before upload.
vercel deploy . --project "$VERCEL_PROJECT_ID" --scope "$VERCEL_ORG_ID" --environment preview --non-interactive
vercel inspect "$ACTUAL_DEPLOYMENT_URL" --scope "$VERCEL_ORG_ID" --wait --timeout 5m
```

Do not replay raw build logs into reports: inspect privately for secrets. Do not retry failed deploy writes automatically. Poll/read status separately. `railway deploy` is the template lane, not the source upload command.[1][7]

Record independently after deployment (none are claimed now):

- Railway: exact workspace/project/environment/service; actual deployment ID/source SHA/branch; effective Dockerfile/builder, image CMD/no override, no predeploy, one replica, restart policy, no sleep and `/ready` health gate per backend contract. Inspect service settings and **deployment's effective settings**, not just a local descriptor. Existing config-as-code lifecycle caveats remain in `architecture/demo-03-hosting.md`.
- Vercel: team/project, root `web`, framework, exact Preview environment/branch/SHA/deployment ID, existing available Deployment Protection, actual HTTPS URL and Ready status; confirm public variables existed at build time. An env comparison is not protection verification.
- Confirm real `/live` and `/ready` responses using the backend's accepted readiness semantics; a protected route must not be made public to make readiness green. Test native MFA/auth only under its separate approved identity gates. No appointments, invitations, migrations, seeds or credential changes.
- Capture redacted IDs, timestamps, booleans and status only. Keep actual secret contents/private billing evidence outside source control. No URL is invented here.

## Focused local verification

`python -m unittest discover -s tests -p test_demo05_hosting.py -v`

The corrected focused helper suite returned **32 passed, 0 failures/errors, 0 skipped** against a frozen export of the held hosting tree with only the three owned corrections and the current `docs/demo05-hosted-contract.json` included as test context. Before the runtime correction, the Secret-withholding fixture produced **30 passed, 2 failures, 0 errors/skips** (32 tests); the native-mode probe persisted exactly one Secret write then refused exact readback without retry or rollback. The original 31-test suite with the corrected fixture similarly produced 30 passes and one failure. These are simulated provider-contract results, not authenticated provider acceptance. Native Railway, staged-hosted Railway and Vercel example `plan` commands are offline dry-runs, not apply approvals; all example capacity attestations deliberately remain false/expired.

The suite executes the real helper as a subprocess against fictional CLI executables, persists fictional provider state and exercises stdin writes/readback, idempotent repeats, redaction, exact identity denial, capacity/approval gating, native-versus-synthetic auth, exact direct/Session Pooler role bindings, public anon JWT structure, candidate flags/volume paths, origin validation and ambiguous successful-write/readback failure. It also checks the candidate hosted-contract name allowlist and rejects unrequested hosted enablement before writes and final-readback drift after writes. The Vercel fixture executes the actual Python env probe with pinned target env and verifies local application/source variables cannot spoof readback. No broad historical suite, authenticated hosting API call, provider mutation, deployment, account/credential change or hosted DB test was run. The separate pinned CLI version/help and PG17 local build/version checks above really ran; they are not provider qualification.

Official documentation/source pages below were retrieved from their live official HTTP endpoints on December 2, 2026. Parent official-document retrieval used the `hermes_tools.web_search` fallback, not `web.run`. The independent hosting reviewer separately used `web.run` for the official Vercel Config/Secret contract.[31][32] The original implementation subagent used successful official HTTP registry/release/source retrieval and actual pinned CLI help/version checks; these do not establish live provider authentication or acceptance. The bounded correction used the review's supplied contract and offline fixtures only, with no network/provider calls.

## Sources

[1] https://docs.railway.com/guides/cli
[2] https://docs.railway.com/cli/variable
[3] https://docs.railway.com/cli/link
[4] https://docs.railway.com/cli/status
[5] https://docs.railway.com/cli/add
[6] https://docs.railway.com/cli/init
[7] https://docs.railway.com/cli/up
[8] https://docs.railway.com/cli/deployment
[9] https://docs.railway.com/cli/usage
[10] https://docs.railway.com/reference/usage-limits
[11] https://vercel.com/docs/cli/global-options
[12] https://vercel.com/docs/cli/env
[13] https://vercel.com/docs/cli/project
[14] https://vercel.com/docs/cli/api
[15] https://vercel.com/docs/rest-api/reference/endpoints/projects/find-a-project-by-id-or-name
[16] https://vercel.com/docs/cli/link
[17] https://vercel.com/docs/cli/deploy
[18] https://vercel.com/docs/cli/inspect
[19] https://vercel.com/docs/cli/login
[20] https://vercel.com/docs/spend-management
[21] https://raw.githubusercontent.com/railwayapp/cli/master/src/commands/status.rs
[22] https://raw.githubusercontent.com/railwayapp/cli/master/src/gql/queries/strings/Project.graphql
[23] https://registry.npmjs.org/vercel/latest
[24] https://registry.npmjs.org/@railway%2fcli/latest
[25] https://registry.npmjs.org/@vercel%2fvc-native-linux-x64/68.2.0
[26] https://api.github.com/repos/railwayapp/cli/releases/tags/v5.77.1
[27] https://ftp.postgresql.org/pub/source/v17.12/postgresql-17.12.tar.bz2.sha256
[28] https://www.postgresql.org/docs/17/install-make.html
[29] https://www.postgresql.org/docs/17/install-requirements.html
[30] https://ftp.postgresql.org/pub/source
[31] https://vercel.com/changelog/environment-variables-now-use-config-and-secret-types
[32] https://github.com/vercel/vercel-plugin/blob/main/commands/env.md
