# DEMO05 — Owner-only empty-volume ownership ceremony

**Prepared, not executed on Railway.** This is a one-shot initializer, not permission to
provision, spend, change service variables, or deploy. The consolidated operations
runbook owns the surrounding order and approvals. No permanent initializer service,
new database, n8n, root application, parser qualification, or A19.3 qualification is
introduced here.

## Approval and prerequisites

Owner must approve the exact workspace/project/environment, **existing intended
backend service ID**, new dedicated empty volume name and `/data` mount, spending,
retention/backup, single service/replica, downtime, and the temporary root deployment.
The initially empty service below becomes the ordinary backend; do not make a second
permanent initializer service. No application deployment or other writer may run
against this volume during this ceremony. A privileged concurrent actor is outside
this mechanism's trust boundary; stop if exclusive operator custody is uncertain.

Provider documentation checked December 2, 2026:

- Railway volumes: `https://docs.railway.com/volumes`
- Permissions/caveats: `https://docs.railway.com/volumes/reference`
- Provider variable names: `https://docs.railway.com/variables/reference`
- Exact CLI targeting: `https://docs.railway.com/cli/link`, `/cli/status`, `/cli/up`

Volumes are runtime mounts, not build/pre-deploy mounts. Railway documents root-owned
mounts and `RAILWAY_RUN_UID=0` as its nonroot-image workaround. **Do not leave that
workaround on the application.** Here root executes only `/init_volume.py` and exits.
The normal Dockerfile remains `USER 10001:10001`.

The runtime receives no database URL/password, provider API token, Supabase key,
application credential, originals, or secret references. Do not copy project/shared
secret variables onto the initially empty service. Disable service tracing for the
ceremony: injected OTEL headers are not permitted. No GitHub source/auto-deploy,
public domain, TCP proxy, healthcheck, pre-deploy command, cron, or restart loop.
The strict environment allowlist in the script admits only named nonsecret runtime
and provider variables. Unknown variables cause refusal; do not work around it by
silently broadening the allowlist. Resolve the name (not its value) in review first.
Host CLI login credentials stay with the Owner and never enter the deployment.

## Ordered dashboard / CLI sequence — Owner executes only after approval

1. In the approved Railway workspace/project/environment, create the **empty intended
   backend service**, with no source deployment and no credentials. Copy its actual
   service ID and project/environment IDs from the dashboard. Do not substitute
   display names for IDs. Create a **new dedicated volume** via the canvas volume
   action, attach it to that service, and set mount path `/data`. Record the exact
   provider volume name. Do not attach an old/restored/populated volume. Confirm
   single replica, no other volume consumers, and the approved capacity/cost.
2. In service settings choose Dockerfile builds, normal root build directory, no
   custom Dockerfile path, empty start/pre-deploy/healthcheck overrides, restart
   policy **Never**, no cron, no public/TCP exposure, tracing disabled. Do not use
   `railway run`: it is not the remote mounted volume. Do not use pre-deploy.
3. Review the two source files. Prepare a private local **minimal upload context**
   containing only the initializer and its Dockerfile (commands below). This is
   intentional: the repository `.dockerignore` is allowlisted and excludes this
   standalone script. Building the initializer directly from the repository root
   currently fails its COPY. Do not upload the ordinary repository as the init
   context or add secret-bearing build arguments. No `.env` files belong here.

   ```sh
   # Run in the reviewed repository; local preparation only.
   umask 077
   INIT_CONTEXT=$(mktemp -d "${TMPDIR:?}/demo05-owner-init.XXXXXXXX")
   mkdir -p "$INIT_CONTEXT/scripts/demo05"
   cp scripts/demo05/init_volume.py "$INIT_CONTEXT/scripts/demo05/init_volume.py"
   cp deploy/Dockerfile.volume-init "$INIT_CONTEXT/Dockerfile"
   ```

4. In the service dashboard Variables, add exactly these two manually supplied
   nonsecret variables, using the literal values read from the exact selected
   provider resources (not a self-referencing template):

   ```text
   RAILWAY_RUN_UID=0
   DEMO05_VOLUME_INIT_APPROVAL=<PROJECT_ID>/<ENVIRONMENT_ID>/<SERVICE_ID>/<VOLUME_NAME>:/data:EMPTY:10001:0700
   ```

   Do **not** manually set/override `RAILWAY_PROJECT_ID`, `RAILWAY_ENVIRONMENT_ID`, `RAILWAY_SERVICE_ID`,
   `RAILWAY_VOLUME_NAME`, or `RAILWAY_VOLUME_MOUNT_PATH`; they must be Railway's
   runtime-supplied values. The initializer compares them to the literal approval.
   This is manual Owner-bound configuration, not cryptographic Owner attestation.
   Record the explicit temporary-root approval before applying these changes.
5. From a privately authenticated Owner terminal, explicitly link the minimal
   context and inspect its identity. Substitute all placeholders with the approved
   exact IDs; no `--new`, `--yes`, unqualified `up`, or automatic project creation.
   If login/linking proposes creating a resource, cancel and reconcile.

   ```sh
   cd "$INIT_CONTEXT"
   railway link --project <PROJECT_ID> --environment <ENVIRONMENT_ID> --service <SERVICE_ID>
   railway status --json
   # Compare workspace, project, environment, service and attached volume with approval.
   railway up "$INIT_CONTEXT" --path-as-root --project <PROJECT_ID> --environment <ENVIRONMENT_ID> --service <SERVICE_ID>
   ```

   This deploy is the privileged, spending/platform-changing step; it is **not
   authorized by preparing this document**. The build uses the pinned Python base
   and copies only the standalone script. It has no application imports, database
   code, network operations, dependency installation, listener, or HTTP port. The
   local acceptance run additionally uses Docker `--network none --read-only`;
   that local network isolation does not establish a Railway egress firewall.
6. Inspect that exact deployment's private logs and terminal exit, not merely CLI
   build success or a provider deployment badge. Success is **exit 0 plus one exact
   canonical JSON receipt** printed only after on-disk readback and final mount
   identity verification. Compare project, environment, service, volume, mount, uid/gid 10001,
   mode `0700`, directories `["csv","xlsx"]`, version 1 and recorded root
   device/inode. Save this nonsecret receipt in the private operator record. There
   is no healthy HTTP service to wait for. Do not configure restarts to keep it up.
7. **Before any credentials or application deployment:** remove
   `RAILWAY_RUN_UID` and `DEMO05_VOLUME_INIT_APPROVAL` in the dashboard. Restore
   the reviewed ordinary repository source/build context and ordinary `Dockerfile`
   (`USER 10001:10001`), not `deploy/Dockerfile.volume-init`. Keep credentials absent,
   restart policy Never and healthcheck absent. Temporarily use the following
   one-shot start override with the ordinary image (change `/data` only if a new
   exact mount approval was obtained):

   ```sh
   python -I -B -c 'import os,sys,stat; from pathlib import Path; assert os.getuid()==os.geteuid()==10001; assert os.getgid()==10001; sys.path.insert(0,"/app/src"); from bri.hosted_ingestion.storage import PrivateVolume; v=PrivateVolume(Path("/data"),approved=True); assert all(os.stat(p).st_gid==10001 and stat.S_IMODE(os.stat(p).st_mode)==0o700 for p in (v.root,v.root/"csv",v.root/"xlsx")); print("DEMO05_VOLUME_NONROOT_READBACK uid=10001 gid=10001 root/csv/xlsx=0700")'
   ```

   Deploy that ordinary image to the **same exact service/volume**, using the
   explicit project/environment/service flags and the reviewed ordinary context.
   Require the exact readback marker and exit 0. If building that ordinary context
   fails an unrelated allowlist/COPY check, stop for the owning maintainer; do not
   alter the initializer or run the application as root to bypass it. This hosted
   ordinary-image check has **not** been run by the local initializer tests.
8. Re-read dashboard configuration: root UID override and init approval absent,
   ordinary Dockerfile/source selected, normal image user still 10001:10001. Only
   after successful nonroot readback and the consolidated runbook's separate
   authorization may Owner configure narrowly scoped application credentials,
   remove the temporary readback start override, restore the normal application
   start/healthcheck/restart configuration, and deploy the app. Never retry the
   root initializer once application writers/data/locks exist. Do not roll back
   to the root init image while secrets are configured.

## Filesystem contract and hard stops

Fresh input must be an actual Linux mount root at one absolute root-child path,
root:root owned, real directory, and **zero directory entries**. Even `lost+found`
is a refusal, not an invitation to delete it. The script opens with `O_NOFOLLOW`,
operates relative to directory file descriptors, checks Linux `mnt_id` against
`/proc/self/mountinfo`, and reopens the exact pathname to fence mount replacement.
It never traverses existing data or performs recursive chown/chmod/removal.

The fresh root is made root-private before a create-exclusive lock is installed.
Only `csv` and `xlsx` are created, with `10001:10001` and `0700`; root ownership
changes last. Root itself becomes `10001:10001`, `0700`. Persistent files are
`.demo05-init.lock` (empty) and `.demo05-init.receipt.json` (exact canonical receipt),
both root:root, `0600`, regular, single-link files. Receipt and directory writes
are fsynced. The initializer takes nonblocking exclusive `flock`; lock contention
is a refusal, not a retry loop. Ordinary storage uses its existing separate locks.

An exact completed **still-empty** readback is idempotent and performs no creation,
content write, chown, chmod or deletion (ordinary filesystem access-time updates may
occur). It requires the same approval, same root device/inode, exact four entries,
empty format directories, exact ownership/modes/types/link counts and exact receipt
bytes. It is not a general repair or replay command. Provider remounts may change
device identity; that causes refusal and manual reconciliation, not silent rebinding.

**Stop immediately** on missing/changed IDs, approval mismatch, nonroot execution,
unknown/credential environment variables, missing/nonmount/symlink mount, wrong
fresh owner, existing data/unknown entries, unsafe metadata, nested mounts,
symlinks/hardlinks, lock contention/replacement, identity changes, receipt mismatch,
any exception/nonzero exit, or ambiguous/missing receipt. Preserve evidence and
state; do not reapprove a different target to make it pass.

Any interrupted partial initialization is left in place and refused on restart.
There is no automatic deletion, resumption, rollback, recursive repair, or receipt
regeneration. Owner must reconcile the exact attempt against the exact volume,
confirm no data/writer exposure, and separately approve any manual repair or fresh
volume replacement. This document does not authorize either. A fully durable,
complete empty state after lost stdout may be confirmed by exact replay only while
all prerequisites remain true; do not infer success from a partial file listing.

## Local-only verification

Run in the reviewed repository. These commands do not call Railway:

```sh
# Minimal context bypasses the repository's unrelated Docker allowlist safely.
tar -c scripts/demo05/init_volume.py deploy/Dockerfile.volume-init |
  docker build --network=none -f deploy/Dockerfile.volume-init -t demo05-volume-init:local -
python tests/test_demo05_volume_init.py --docker
# Optional, when pytest is installed:
# python -m pytest tests/test_demo05_volume_init.py -q
```

The explicit Docker test uses only newly allocated private scratch bind fixtures,
root-owned setup, synthetic identities/sentinels, no network and read-only image
filesystems. It checks root creation, exact empty replay, nonroot/credential/mismatch
refusal, real flock contention, symlink/mode/receipt tampering, unknown entries,
partial state, injected write interruption, and real `PrivateVolume` opening as
10001:10001 in a separate container. Only its owned synthetic fixture is removed.
It does not establish hosted persistence, permission behavior, spend approval,
backup/restore, application deployment, or broad sandbox qualification.
