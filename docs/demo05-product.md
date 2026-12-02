# DEMO05 product integration — bounded web lane

## Outcome

Three demonstrated functional bugs are corrected without changing the visual shell, preview, authentication, invitation protocol, proxy allowlist or workflow enablement:

1. **Legacy search failure disabled its own retry.** The previous `selected` value depended on the failed search response, and both the form handler and submit button required `selected`. Search admission now depends on current authorized structure/list reads and a valid exact scope, independently of the previous search result. Results still disappear on failure; loading still prevents duplicate submission. A base-read denial still disables search.
2. **Intelligence errors removed the correction form.** A composition/detail failure was passed to the scope form's `StateMessage`, removing the question and exact-scope controls. That wrapper now reports scope-read failure only; the separate result error remains visible. Editing/retrying uses the existing cancellation and fresh protected reads.
3. **Governed CSV later-row evidence failed against a first-row preview.** `csv_intake.py:a13_list_response` deliberately supplies preview content and can cap the list. `loadBrief` now resolves at most five search candidates through exact protected record detail **before** `createBrief`. List presence is not required for evidence eligibility. If a listed record changes scope/approval during follow-through, composition fails; a list preview is never treated as full content. Exact record identity, approval, scope, citation provenance and `record.content.includes(citation.excerpt)` validation remain enforced. The already-existing second exact-record read and final scope check remain; JSON and Markdown export continue through `revalidateBrief`.

### Updated `loadBrief` read sequence

```text
GET /organizations/structure             exact selected scope must exist
GET /knowledge                           capped preview; not an inventory proof
GET /knowledge/search?q=<encoded question> existing authorized search, q only
GET /knowledge/<encoded candidate ID>     <=5 candidates, deduplicated IDs
createBrief(full details at selected scope, original citations)
GET /knowledge/<encoded captured ID>      fresh equality check, <=5 captures
GET /organizations/structure             exact selected scope still exists
```

The returned brief schema is unchanged. No new endpoint, source type, model call, inferred parent/child authorization or completeness claim is introduced.

## Screen / native contract boundary

| Product screen | Existing read/action | Boundary retained |
| --- | --- | --- |
| Organisation | structure and exact node detail | Node visibility does not grant submission, review or evidence access. |
| Submission | exact operation/node classification lookup; classified CSV/XLSX upload; exact format status | Original bytes and immutable recovery key; no inferred success after ambiguous acknowledgement. |
| Review | format-specific queue/detail and initial metadata decision | Independent reviewer authorization remains native; CSV/XLSX semantics stay separate. Approval is not publication or access. |
| Classification | existing native catalogue reader/maintenance | No synthetic classification entries in ordinary runtime. |
| Knowledge/search/source | existing legacy list/search, exact record and source reads | Scope filter is display-only, list may be capped/previewed; exact read must authorize independently. |
| Intelligence | legacy reads above and fresh record/scope checks | Three deterministic profiles, not AI; only verified excerpts and unchanged provenance reach exports. |

**Hosted writes remain OFF.** The DEMO04 contract describes private/socket-only fixture assemblies, not hosted qualification. No flag, passing fixture or proposed sibling assembly enables the existing web write gate in this lane. Parent must separately review `docs/demo05-hosted-contract.json` and integrate any approved hosted contract. Native Supabase/TOTP/session checks and Owner release decisions remain mandatory. No change to held 0041/A19.3.

## RED / GREEN evidence

From `web/`:

```sh
node --test tests/demo05-product-recovery.test.mjs
```

Observed RED: two assertions failed: search button was disabled after failed search; question textarea was absent after brief failure. After the corresponding fixes, both pass. Added a positive security regression confirming base authorization denial still gates both forms.

```sh
node --test tests/demo05-intelligence-detail.test.mjs
```

Observed RED: later-row CSV composition threw `Search citation changed or does not match its approved record.` After fetching full exact details before composition, all three profiles compose the later-row fixture. Additional checks cover omitted list entries, the five-candidate bound, detail denial, substituted identity/provenance/approval/content, and stale export versions.

The browser-driver validation tests first failed because the driver module did not yet exist. A subsequent validation assertion exposed a missing `format` in the negative test setup; that test setup was corrected rather than weakening the production validator.

Focused regression result: **34 passed, 0 failed, 0 skipped**. TypeScript (`--noEmit --incremental false`) and `git diff --check` both exited 0. No build was run by this lane; the parent owns final build/freeze. Command:

```sh
node --test tests/demo05-*.test.mjs tests/protected-knowledge-view.test.mjs tests/protected-intelligence-view.test.mjs tests/protected-intelligence.test.mjs tests/protected-intelligence-format.test.mjs tests/product-workflows.test.mjs tests/governed-workflows.test.mjs
node node_modules/typescript/bin/tsc --noEmit --incremental false
git diff --check
```

These are component rendering, client contract and driver-configuration tests. They do **not** establish authenticated browser, SQL, deployed provider, TOTP or hosted write acceptance. The rendering tests substitute only test hooks/read states; no test seam enters ordinary runtime. Parent owns optimized build/freeze/review and actual SQL journey qualification.

## Prepared isolated Chromium driver — not yet browser-qualified

`web/tests/demo05-product-browser.mjs` accepts a non-secret JSON options file and an already-running Chromium loopback CDP port:

```sh
node web/tests/demo05-product-browser.mjs /absolute/private/scratch/journey-options.json
```

It attaches only to a tab on the configured loopback product origin. **Sign in through the normal isolated fixture account UI before each account-specific step.** It does not install cookies/tokens, replace a provider, inject app credentials, stub HTTP, start an app, run fixture administration, or touch a hosted service. Never provide real account credentials to this file. A login redirect fails the step instead of being called acceptance. The fixture environment must already expose the real accepted SQL-backed endpoints through its approved test assembly; this driver does not authorize or enable that wiring.

Common options:

```json
{
  "baseUrl": "http://localhost:3199",
  "cdpPort": 9222,
  "step": "organization",
  "node": "exact-fixture-unit",
  "nodeLabel": "Exact fixture unit"
}
```

Run steps independently to permit real native worker/admin handoffs and a different normally authenticated reviewer:

1. `organization`: click returned `nodeLabel` (defaults to exact `node` text) and inspect exact node detail.
2. `classification`: read catalogue. Supply `classificationLabel` naming an expected visible fixture classification. No catalogue writes occur.
3. `submission`: supply `allowMutation: true`, `format: "csv"` (or actual supported `xlsx`), an absolute synthetic `file`, `title` and exact `classification` ID. The real form confirms one upload and reads its current status; output includes the server-issued job ID. No automatic retry of an ambiguous receipt.
4. **Separate fixture-admin/operator action:** accepted one-shot native worker/processing command. This is not a product button and not a driver action. Parent must read back actual SQL/quarantine results and prove no publication/access was inferred.
5. `status`: supply the exact `format` and `job` returned above. Read the actual native status.
6. Authenticate normally as the separate authorized fixture reviewer. `review`: supply `allowMutation: true`, `format` and `job`. Inspect proposed classification, explicitly confirm approval, and wait for fresh approved state. An unsupported format/API limitation fails; no alternate body or bypass is attempted.
7. **Separate fixture-admin/operator action:** accepted publication and exact record/version grants, with native SQL readback. Approval is not sufficient. No A19.3/held0041 write or new publication route is used or claimed.
8. Authenticate normally as the authorized fixture reader. `knowledge`: supply exact accepted `record`, `question` that actually matches its evidence and `expectedTitle`. Exercise legacy search citation, exact record and source provenance.
9. `intelligence`: supply the same exact `record`, `node`, matching `question` and a **fresh private absolute `outputDir` outside Git**. Compose each of the three profiles and revalidate/download JSON and Markdown. Each JSON must contain the expected accepted record; each Markdown must contain captured provenance. Existing output files are rejected rather than mistaken for fresh exports.

A successful step reports observed protected response paths/statuses and browser assertions, not full E2E or hosted acceptance. Screenshot/pointer coverage, real-provider login, MFA, native authorization/independence and SQL state changes require separate evidence. DOM activation is used for controls; this is not coordinate hit-testing. No SQL-backed signed browser environment was handed to this lane, so **the driver has not been run against the complete journey**. Parent's separate SQL test and any actual-browser handoff must be reported independently; browser stubs cannot fill either gap.
