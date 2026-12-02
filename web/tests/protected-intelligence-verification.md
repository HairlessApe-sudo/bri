# Protected Intelligence WP8 verification

## Usefulness increment (profiles 1.1.0 / brief schema 1.1)

- RED: new `protected-intelligence-format.test.mjs` failed because `formatBriefMarkdown` did not exist. GREEN: deterministic numbered observations, configured whole-token literal dimensions, captured-excerpt-only gaps, context and human checklists now compose into populated sections.
- Both JSON and Markdown export buttons use the same existing `revalidateBrief` path before Blob creation. No retrieval endpoints, authorization or storage changed.
- Actual fresh disposable browser fixture: composed `retention` for `fixture-team`; observed E1 with the exact returned retention excerpt, four explicit dimension gaps and human checklist. Captured both real export Blobs: Markdown contained readable sections, quoted excerpt, record/source links and captured provenance; JSON contained the same E1 observation and five populated sections.
- Enabled backend denial and retried Markdown export: zero Blobs, Access denied visible, prior evidence and scope options hidden.
- Final focused command: `node --test tests/protected-intelligence*.test.mjs tests/protected-knowledge-view.test.mjs` — 12 passed, 0 failed, 0 skipped. TypeScript `--noEmit --incremental false` passed.
- Dimensions are case-insensitive whole ASCII-word literal matching over the captured approved excerpt only, not semantic analysis. A literal hit does not establish a fact; no hit does not establish absence in knowledge. No costs, options, scores or recommendations are inferred.

Scope: deterministic evidence briefs only. No provider, database, migration, hosted identity, A15 report service or unified knowledge qualification.

## Automated

From `web`:

```
node --test tests/protected-intelligence*.test.mjs tests/protected-knowledge-view.test.mjs
node node_modules/typescript/bin/tsc --noEmit --incremental false
```

Observed: 8 passed, 0 failed, 0 skipped; TypeScript exited 0.
New module and component tests were first run missing the implementation and failed, then passed after implementation.

## Actual synthetic browser

Used the existing `tests/demo03-knowledge-browser-fixture.mjs`, which copies source to disposable scratch, runs a private Next webpack dev server on loopback 3117 and a synthetic backend. It does not modify the working `.next`.

Observed in a real browser at `/intelligence`:

- Three analytical profile choices; server-returned exact-team and empty-scope options.
- Selected `fixture-team`, entered `retention`, composed Decision Support brief.
- Rendered the actual synthetic search excerpt `Fixture employee files are retained for seven years.`, source version, record/source links and explicit limitations.
- Clicked revalidate/export; captured the actual Blob JSON and parsed it. It contained the selected question/scope, profile identity/version/configuration, exact record/source/extraction/version IDs, content digest/content/excerpt, limitations and human-assessment sections.
- Enabled the fixture's backend denial control, clicked revalidate/export again: displayed Access denied, previous evidence title/excerpt disappeared, and no export Blob was produced.

The final small UI change additionally hides the scope form on workflow error; this change was typechecked and unit-tested, not rerun in that frozen browser fixture.

## Limitations

No hosted authenticated lifecycle/browser verification. Existing native authorization runs on each protected read. Search remains q-only over the server-authorized set, with exact-scope selection in the client. Reads are separate, not an atomic snapshot. Human interpretation, option assessment, portfolio scoring and strategy recommendations are deliberately not generated. Search coverage is not completeness. Configurations are public versioned code, not stored editable tenant profiles.
