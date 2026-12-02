# Protected product workflows — local verification

## Outcome and boundary

The protected knowledge page now consumes canonical URL views `submit`, `reviews` and `classification`, including reviewer `format` / exact `job` deep links. Back/forward uses real Next navigation rather than disconnected local tabs. Approved knowledge retains the existing legacy API and explicitly labelled display-only scope filtering.

Forms reuse the accepted classification metadata fields, validation, catalogue maintenance, initial-review component, `useAction`, `useAuthorizedRead`, visibility/bfcache controller, CSV detail view and XLSX worksheet view. An injected transport changes only `/api/bri-local/` to `/api/bri/`; it does not import fixture identities or mount native fixture factories.

**Hosted writes remain unavailable.** The accepted backend contract (`architecture/demo04-backend-contract.json`) says its native ingestion/review factories still require signed fixture transport and private socket-only DB assemblies. The trusted UI flag therefore cannot enable workflows in production, Vercel, or against a non-loopback backend. The private development gate requires all of:

- `NODE_ENV=development`
- no `VERCEL`
- `BRI_UI_AUTH_MODE=supabase`
- `BRI_UI_GOVERNED_WORKFLOWS=qualified`
- exact loopback HTTP `BRI_API_ORIGIN`

This gate is not proof of native API/database qualification. The existing native API independently enforces session/MFA, permissions, node scope and its own startup flags. No private factory was mounted or changed here. The ordinary hosted API's write denial remains unchanged. Publication/withdrawal and worker dispatch are not proxied.

## Functional flows

- Exact responsible-unit catalogue lookup before rendering submission metadata controls; CSV/XLSX file, title, description, primary/additional classification and descriptive dates.
- Confirmation freezes file, exact node, metadata and recovery key; explicit same-intent retry after an ambiguous acknowledgement. Original key can be re-entered after an intent is retired. No automatic replacement key after a failed attempt.
- Exact submission status reads using the accepted format-specific receipt decoder.
- CSV review queue by accepted status/pagination; XLSX queue using its own accepted cursor contract.
- Protected evidence/provenance and CSV history; classification-aware initial approval, correction-and-approval or rejection through the existing independent-review component. Completion performs a fresh read rather than treating an acknowledgement as current state.
- Classification catalogue and maintenance use the existing component with injected native transport.
- Rationale is visibly disabled because the accepted decision body does not persist it. The XLSX reader does not supply detailed history; that limitation is stated rather than synthesised.
- Existing organisation, user directory, grants and account-history contracts were preserved and their focused regression tests passed; no new user mutation or inferred role was introduced.

## New verification

Command from `web/`:

```text
node --test tests/governed-workflows.test.mjs tests/product-workflows.test.mjs tests/protected-knowledge-view.test.mjs tests/backend-proxy.test.mjs tests/metadata-bridge.test.mjs tests/local-metadata.test.mjs tests/user-directory.test.mjs tests/user-directory-proxy.test.mjs tests/user-grants-proxy.test.mjs tests/protected-knowledge.test.mjs tests/identity-layout.test.mjs tests/product-shell.test.mjs tests/demo-knowledge.test.mjs
```

Result: **123 passed, 0 failed, 0 skipped**. This is a focused selection, not full historical qualification.

`node node_modules/typescript/bin/tsc --noEmit --incremental false` and `git diff --check` both exited 0 after that run. No project `.next` build was run or overwritten.

Red/green observations included: missing catalogue proxy admission, missing review queue admission, canonical query aliases being incorrectly accepted, missing bounded body deadline, and a flag initially admitting unqualified hosted targets. Each was observed failing and then fixed. The deliberately stalled-body RED run timed out; its GREEN replacement rejects/cancels within the supplied test deadline.

## Actual browser journey — fixture only

`tests/demo04-product-browser-fixture.mjs` copied source and dependencies to private scratch, launched a disposable loopback Next dev server on an ephemeral port and an in-memory loopback API. Only the scratch provider seam was replaced with synthetic accounts; the real repository authentication/provider files were not modified. No hosted provider, hosted database or real data was used.

The actual browser and actual Next catch-all proxy exercised:

1. Exact unit selection and classification lookup, CSV file and metadata form, confirmation.
2. Synthetic lost acknowledgement after a fixture reservation; explicit retry retained the same displayed recovery key and returned a valid accepted receipt.
3. Fresh status read and real Next link to protected evidence/provenance/history and proposed metadata.
4. Submitter-account review denial, then a different synthetic reviewer account's successful approval; fresh detail showed Approved and the committed fixture history event, with decision controls removed.
5. Classification catalogue rendering, URL back to the completed review and forward to classification.
6. Publication probe returned 404 and unsupported scope query returned 400. Fixture readback showed no publication request reached the backend.
7. A denied protected read hid the metadata and prior title; no fictional fallback appeared.
8. Re-entering an original recovery key preserved that key in confirmation. No new upload was sent for this final control-only check.

Fixture readback after the upload/review journey reported two POST upload requests, one denied submitter decision, one reviewer decision and exactly two synthetic state writes (one reservation and one approval). This is not SQL idempotency, native reviewer independence or hosted-session evidence.

The fixture's canonical Next mutation origin is `localhost`; using `127.0.0.1` with this Next dev request-origin configuration correctly failed the existing exact-origin check. No origin guard was weakened.

XLSX upload/review **browser** journey and catalogue-maintenance **browser writes** were not executed. Their accepted client/decoder tests passed; hosted/native workflow qualification remains blocked. Switching windows/refreshing intentionally retires current child state; the UI warns to retain the key and permits explicit original-key recovery. No provider login or MFA ceremony was simulated as hosted evidence.

## Remaining integration decisions

See `docs/demo04-ui-contract-request.json`: approved hosted-native assembly; migration-prefix compatibility successor/Owner approval; persisted review rationale; detailed XLSX history. These are blockers, not claims of complete WP3/5/6/7/10 hosted acceptance. Account/auth changes belong to the parent lane.

## Edited paths in this lane

- `docs/demo04-ui-contract-request.json`
- `web/local-workspace/app/classification/fields.tsx`
- `web/local-workspace/app/classification/initial-review.tsx`
- `web/local-workspace/app/classification/page.tsx`
- `web/local-workspace/metadata-bridge.mjs`
- `web/src/app/(workspace)/knowledge/page.tsx`
- `web/src/app/api/bri/[...path]/route.ts`
- `web/src/components/knowledge-workspace.tsx`
- `web/src/components/product-workflows.tsx`
- `web/src/components/protected-knowledge-workspace.tsx`
- `web/src/lib/backend-proxy.mjs`
- `web/src/lib/governed-workflows.mjs`
- `web/src/lib/product-workflows.mjs`
- `web/tests/demo03-knowledge-browser-fixture.mjs`
- `web/tests/demo04-product-browser-fixture.mjs`
- `web/tests/demo04-product-verification.md`
- `web/tests/governed-workflows.test.mjs`
- `web/tests/product-workflows.test.mjs`
- `web/tests/protected-knowledge-view.test.mjs`

No intelligence/profile, dashboard, platform workspace, auth page/layout/provider source, deployment configuration or backend DB/API source was edited by this lane. No commit/push. Existing preview port 3103 was not touched.
