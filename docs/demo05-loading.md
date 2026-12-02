# DEMO05 WP8 — approved deterministic loading

## Boundary

`scripts/demo05/load_demo.py` submits **only the unchanged fictional Noordlicht
16-pack**: 8 CSV and 8 XLSX files, in manifest order. The original manifest SHA256
is pinned in the helper; every original file length and SHA256 is checked before
network access. No new dataset, regenerated workbook or substitute catalogue.

This is loading readiness, **not hosted enablement or evidence of hosted loading**.
No hosted mutation was performed during implementation. The deployed assembly must
separately be qualified and authorized; its default-off switch stays off until its
own approval gates are satisfied. Ordinary release denial is not worked around.

The helper has no DB connection, worker credential, provider admin credential,
invitation, role/grant, catalogue-seed, processing, activation, decision or
publication operation. It does not create a native session: first sign in through
the accepted application and complete native TOTP AAL2 with the intended account.

## Trusted mapping and approval

An operator must privately prepare a JSON mapping file, owned by that operator,
mode `0600`, with **exactly** these fields:

- `project`: `bwqdyibvuecgthtatrtv` (the existing approved project).
- `environment`: `hosted-development`, the existing API's only accepted Supabase
  environment for this project. Verify that exact value in trusted deployment
  configuration; do not infer it from a URL or tenant label. Synthetic development
  and production are refused even with a newly calculated approval phrase.
- `tenant`: `tenant-synth-noordlicht` (the original fictional tenant).
- `origin`: the exact deployed application HTTPS origin, with no trailing slash,
  path, userinfo, query or fragment. Default HTTPS port only.
- `actor`: the canonical nonzero UUID of the authorized submitting user, not an
  embedded administrator or a user selected through an API authority header.
- `nodes`: an object mapping **every distinct `responsible_unit` in the original
  manifest** to the corresponding existing authorized application node ID.
- `classifications`: an object mapping **every distinct `classification_label`
  in the original manifest** to its existing authorized classification ID.

No example IDs or auto-generated mapping are supplied: obtain real IDs from the
accepted protected organization/catalogue reads under the intended user. Mapping
keys must match the manifest exactly. One may map multiple labels to an existing
classification only when that is the operator's intentional authorized mapping.

**Deployment trust limit:** existing accepted read contracts do not expose an
independently attestable application project/environment descriptor. The private
mapping is the operator's trusted pin of deployment origin/project/environment;
the helper does not invent a discovery endpoint or claim that `/ready` proves
these values. Before approving execution, compare those pins against the exact
qualified deployment configuration. If that association is not established, do
not approve or load. Provider project/actor, native tenant/workspace, node visibility
and per-format/per-node classification selection are checked against actual
authoritative responses. HTTPS identity and the operator deployment pin remain
necessary; this is not remote environment attestation.

## Commands

Run from the repository root, using the existing project interpreter:

```sh
PY=/mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python
export PYTHONPATH=src
mkdir -m 700 "$HOME/.bri-demo05"
# Place the approved mapping at $HOME/.bri-demo05/mapping.json, mode 0600.
"$PY" scripts/demo05/load_demo.py \
  --mapping "$HOME/.bri-demo05/mapping.json" --print-approval
```

This last command is offline and prints only a target/mapping-bound phrase:
`SUBMIT-NOORDLICHT-16:<sha256>`. Printing it **is not execution approval**. Inspect
the mapping, target, original pack, deployment qualification and authorized scope
before explicitly supplying that exact phrase to the execution command:

```sh
"$PY" scripts/demo05/load_demo.py \
  --mapping "$HOME/.bri-demo05/mapping.json" \
  --checkpoint "$HOME/.bri-demo05/checkpoint.json" \
  --approve 'SUBMIT-NOORDLICHT-16:<exact printed digest>'
```

The CLI accepts **no credential arguments**. It prompts using a masked terminal
prompt for the native user access token and project publishable key. Automation
may privately provide `BRI_DEMO05_ACCESS_TOKEN` and
`BRI_DEMO05_PUBLISHABLE_KEY` in its process environment; do not put their values in
commands, shell history, reports or logs. Never supply worker/service-role/admin
keys. `SSLKEYLOGFILE` is refused. No proxy environment or redirects are followed.
No bearer credential is written to checkpoint, standard output or diagnostics.
Upstream errors are suppressed by the CLI.

## Exact API sequence

1. Reuse `bri.api.authentication.SupabaseTokenVerifier`: the exact bearer is
   accepted at the approved provider's `/auth/v1/user` before verified claims,
   subject, session, authenticated role, issuer, expiry, AAL2 and verified TOTP
   factor are inspected. No unverified JWT identity shortcut.
2. Require `GET /v1/me/tenants` to return only the approved Noordlicht tenant and
   `GET /v1/me/workspace` to return ordinary customer context, never platform admin.
3. Check mapped nodes in `GET /v1/organizations/structure`. Check each selected
   classification against
   `GET /v1/knowledge-metadata/catalogue/selection/{csv_submit|xlsx_submit}/{node}`.
   These protected reads can truthfully deny; the helper does not widen permissions.
4. Validate each original template with the existing
   `bri.knowledge.metadata.parse_proposed_metadata`, replacing only the primary
   classification placeholder with its trusted mapped ID. Encode compact UTF-8
   JSON as canonical unpadded base64url, as accepted by `upload_metadata`.
5. Upload original bytes, **not multipart**, to
   `POST /v1/knowledge-metadata/{csv|xlsx}/uploads` with exactly the native
   `Authorization`, `Content-Type`, `X-Node-ID`, `Idempotency-Key` and
   `X-BRI-Metadata` application headers (normal HTTP framing is client-generated).
   CSV uses `text/csv`; XLSX uses its official spreadsheet media type.
   No tenant, role or principal override header.
6. Require HTTP 202 and the exact native `{id,state}` receipt with a nonzero
   canonical UUID and valid format-specific native state. Extra/private fields
   or malformed receipts are ambiguous. Read back that exact ID through
   `GET /v1/sources/csv/{id}` or `GET /v1/intake/xlsx/{id}` before marking confirmed.
   Reusing a job UUID for a different original document is refused.

These metadata-bearing routes are the accepted staged contracts, not an assertion
that the new hosted assembly already mounts them. At this WP8 handoff the sibling
`docs/demo05-hosted-contract.json` candidate advertises only the unclassified
native upload/status routes. **Do not fall back to those routes and silently drop
metadata.** The parent must reconcile the hosted metadata/catalogue/review and
ordinary identity/organization read surface before an approved real load. Missing
routes cause a truthful refusal; WP8 does not change or enable that backend.

`confirmed` counts verified submission receipts/readbacks, **not** parsing,
proposal readiness, approval, publication or durable record accessibility. A native
`failed` processing state is preserved truthfully rather than converted to success
of processing. No worker is dispatched. Native action-time authorization remains
in force for every request; preflight does not create authority.

## Checkpoint, rerun and ambiguity

Use an existing operator-owned `0700` directory without symlinks. Checkpoint and
lock files must be owner-only regular files, never symlinks or hardlinks. The
checkpoint is atomically replaced, fsynced, mode `0600`, with a nonblocking
exclusive process lock. It records manifest/file hashes, original sizes, exact
origin/project/environment/tenant/actor, full mapped metadata, exact encoded
header, per-document operation keys, status and known native receipts. No tokens.

Operation keys are deterministic nonzero UUIDv5 values bound to the entire
original execution context and document ID. A fresh checkpoint for the same
unchanged context derives the **same keys**, not a second set of operations.
Server idempotency retention still governs replay; keep the checkpoint and never
use a new actor, origin alias or mapping as a recovery workaround.

- A complete rerun revalidates identity/authority and performs exact status GETs;
  it issues **zero additional uploads**.
- Original bytes, manifest, mapping, actor, scope, origin or environment changes
  invalidate an existing checkpoint, even if a different approval is supplied.
  Edited/replacement keys and duplicate native IDs are refused.
- Before each POST, the checkpoint is durably marked `ambiguous`. Network failure,
  4xx/5xx, an invalid receipt or process interruption does not prove rollback.
- Preserve the original checkpoint. After investigation, rerun the same approved
  command with **`--reconcile`** to explicitly permit recovery. If a valid server
  ID was already recorded, recovery uses its exact status GET only; otherwise it
  replays the **same key, bytes, node and metadata**. A denial/conflict/unavailable
  replay never automatically creates a replacement key. Unresolved ambiguity
  remains a stop, including ambiguous native reservation/readiness failures.

## Two-account review handoff

The submission result includes programmatically counted totals and all exact
native/metadata reviewer detail paths. It executes **no review**. A second account
can use the same mapping and checkpoint with its own native AAL2 credential:

```sh
"$PY" scripts/demo05/load_demo.py \
  --mapping "$HOME/.bri-demo05/mapping.json" \
  --checkpoint "$HOME/.bri-demo05/checkpoint.json" --review-queue
```

This mode is GET-only. The provider-verified reviewer UUID must differ from the
checkpoint submitter; self-review is refused before review selection reads. The
reviewer's authoritative tenant/customer context and exact `csv_review` or
`xlsx_review` catalogue selection are checked. The queue is a handoff, not proof
that proposals already exist or are pending: wait for separately authorized native
processing to reach `proposed`, inspect each original/native proposal and metadata,
and use the accepted review UI/workflow. Native proposal detail IDs retain their
`csv:<uuid>` or `xlsx:<uuid>` prefix; metadata detail IDs are unprefixed UUIDs.
Native review still enforces the two-account rule. Approval does not publish,
activate anything or grant source/version reads.

## Local qualification (not hosted evidence)

```sh
PYTHONPATH=src /mnt/c/Users/black/Documents/BRS/BRI/.venv/bin/python \
  -m unittest discover -s tests -p 'test_demo05_loader*.py' -v
```

The tests run a real loopback HTTP listener with an **isolated synthetic contract
adapter**, plus the accepted provider verifier with an explicitly injected
synthetic `/user` transport. They exercise 16 original HTTP uploads and exact
headers/bodies, readback, zero-upload rerun, partial/ambiguous success, same-key
recovery, known-ID GET-only recovery, fresh-checkpoint deterministic replay,
altered-file/scope/actor/environment rejection, native denial, malformed/duplicate
receipts, checkpoint privacy/locking and distinct-account reviewer handoff.
The adapter is not the deployed backend, real Supabase authentication, a database
pipeline rehearsal, or hosted enablement evidence. Its injected provider transport
is accepted **only** with the explicitly isolated `http://127.0.0.1:<port>` path;
there is no CLI switch that enables it. Ordinary CLI execution requires the actual
HTTPS deployed origin and actual provider transport. No hosted seed was run.
