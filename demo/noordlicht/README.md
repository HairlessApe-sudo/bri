# Fictional Noordlicht knowledge pack (WP9)

**16 documents: 8 CSV + 8 XLSX. Entirely invented organisational knowledge; no real municipality, employer, resident, employee or case information.** Snapshot effective 2026-12-01; review 2027-03-31. These are candidate knowledge artifacts, not approved decisions, legal advice, procurement or permission to process personal data.

## Offline reproducibility and checks

From the repository root, using the existing Python environment:

```sh
python demo/noordlicht/generate_pack.py
PYTHONPATH=src python demo/noordlicht/validate_pack.py
PYTHONPATH=src python -m unittest discover -s tests -p test_demo04_document_pack.py -v
```

No dependency installation. openpyxl was unavailable in the execution environment; deterministic stdlib ZIP/OOXML uses one dense `Knowledge` worksheet, literal inline text, no formulas, macros or external relationships. Both formats use eight unique nonempty text headers, three or four substantive knowledge rows and files below 50 KB. XLSX header constraints additionally require complete row 1 and casefold/NFC uniqueness. The actual `extract_bounded_csv` and subprocess-isolated `extract_xlsx_strict` verify original bytes; metadata parsing checks shape only. `validation-report.json` records actual extracted hashes and physical lines / worksheet ranges. `manifest.json` identifies all originals with SHA256, metadata templates and order; it is not itself an ingestion document. Tests compare regenerated artifacts byte-for-byte, require exact count/format mix, resolve content references and fixture ownership, and reject a missing document.

## Content and order

| Order / content identifier | Knowledge |
| --- | --- |
| NL-01 | Organisation responsibilities and decision ownership |
| NL-02 | Fictional social support policy, human assessment, assisted access |
| NL-03 | Intake, triage, timestamp provenance and outage reconciliation |
| NL-04 | September 2026 aggregate baseline: 1200 requests, 960 timely, 180 duplicate entries |
| NL-05 | Historical decisions DEC-2026-04 and DEC-2026-07 |
| NL-06 | Lantern Case / Bridge Portal / Compass Reports landscape |
| NL-07 | Conditional INT-01 integration request and acceptance criteria |
| NL-08 | Privacy, exclusion and timestamp/replay risks |
| NL-09 | Strategic targets: 1080 timely, at most 60 duplicates per 1200 |
| NL-10 | Public services plan and 0.4 FTE quarterly process capacity |
| NL-11 | EUR 90000 envelope: 60000 build + 15000 testing + 15000 contingency |
| NL-12 | Information management plan, field mapping and synthetic rehearsals |
| NL-13 | Lessons: channel denominator bias, replay duplicates, false cash-saving claims |
| NL-14 | Knowledge governance, separation and release gates |
| NL-15 | Continuity and evidence-review checklist |
| NL-16 | Director / Information Manager decision-support questions and conditional recommendation |

Use the manifest order, with NL-01–06 first for context, NL-07–13 for options and dependencies, NL-14–16 for governance and synthesis. References are content labels, never fabricated database record IDs.

## Actual-workflow walkthrough: conditional, not executed here

1. **Preflight gate:** identify an already authorised disposable local assembly. Read `web/local-workspace/README.md` and `scripts/a19_2-demo.md`. The common Administration form is implemented in the **separate local fixture workspace**, not ordinary hosted deployment: `http://127.0.0.2:3013/knowledge/administration`, with `BRI_LOCAL_METADATA_ENABLED=1` and both staged intake apps assembled with `enable_knowledge_administration=True`. Starting the Next workspace alone does not create its backend, database, identities or worker. No harness, hosted seed, account grant or DB write was run for this pack. If that assembly is unavailable, stop with offline parser results; do not pretend ingestion happened.
2. **Identity and catalogue gate:** operator verifies signed submitter session, exact scoped permissions and tenant mapping independently. `tenant-synth-noordlicht` and the six responsible `org-noordlicht-*` nodes are real **baseline fixture identifiers**, not assertions about hosted/native identities. Ownership is a content field, not a permission grant. NL-01 uses root; policy, policy-team, information, public and public-team appear elsewhere. All require explicit authorised mappings. The baseline `user-noordlicht-proposer` / `user-noordlicht-reviewer` are distinct fixture accounts limited to policy-team; the workspace reader is also limited to policy-team knowledge. They do not cover the whole pack. Do not silently move ownership or assume root inheritance; stop on missing exact scope rather than granting access.
3. **Metadata gate:** copy title, description, effective/review/expiry dates from `proposed_metadata_template`. `primary_classification_id: operator-mapping-required` is deliberately a syntactically valid **placeholder**, not an accepted catalogue entry. Every `classification_label` must be mapped by an authorised operator to the enabled catalogue for the actual format, operation and exact node. No catalogue values are asserted as live. The responsible unit is selected as exact upload context, not appended to the closed metadata JSON contract. Dates and classifications embedded in source rows do not automatically become governed metadata.
4. **Submit:** use the common classified CSV/XLSX upload form, one original at a time in manifest order. Record exact returned job reference, original hash, responsible-node mapping and metadata selection in a separate operator log. A `ready` receipt only means staging; it is not parsed, validated, approved or published. If acknowledgement is missing, use exact-job status lookup and the native idempotency contract, not a blind resubmit. This pack intentionally provides no write automation.
5. **Process and review:** trusted operator dispatches the existing format worker outside the browser. Confirm terminal completed status, compare original/extracted hashes and location to the offline report, then use `/review` for CSV or `/xlsx/review` for XLSX as a **different authorised reviewer**. Check entire evidence and metadata, not just titles. NL-11 budget, NL-04 denominator, NL-08 open controls and every cross-reference must agree. On failed processing there is no extraction approval; on conflict or uncertain decision refresh the exact target before a new explicit decision. Self-review is not an acceptable account-separation check.
6. **Separate publication and access gate:** reviewer approval records validation only. An independently authorised operator must use an existing approved publication mechanism and separately verify record and source-version access. These local screens do not publish or grant access. Do not claim a publication path has been exercised here. Read back the exact version and source as the intended reader; separately test unauthorised scope/tenant and revoked-version denial without disclosing content. No account is granted access by this document. Keep status as **validated / publication and reader access unverified** until these checks actually pass.
7. **Evidence-first synthesis:** after all required records are independently readable, ask the two NL-16 questions below using only available authorised evidence. Missing/inaccessible documents must be reported, not filled in. An AI answer cannot approve expenditure, data processing, publication or access.

## Decision-support prompts and expected evidence

- **Department director:** “Should we authorise conditional INT-01 at EUR 90000, continue manual entry, or pursue EUR 240000 replacement? Explain budget, 0.4 FTE capacity, prior decisions and launch blockers.” Cite NL-04/05/08/09/10/11/13/16. Expected conclusion: a gated pilot, not unconditional launch; replacement is EUR 150000 above envelope, and privacy/accessibility/replay/continuity evidence can still block it. Staff capacity is not cash savings.
- **Municipal Information Manager:** “Which interfaces, ownership and data-quality controls must be ready to cut duplicate entry from 180 to at most 60 without losing original receipt times or assisted channels?” Cite NL-01/02/03/06/07/08/12/15. Preserve human entitlement decisions; idempotent replay, field minimisation, original timestamps, controlled reconciliation and exact owner sign-off are dependencies.

At the 2027-03-31 review use comparable cohorts: 720 digital + 300 phone + 180 desk = 1200; 960/1200 = 80%, target 1080/1200 = 90%, gap 120 contacts. These are invented aggregate scenario values, not achieved pilot outcomes.

## Preview versus implementation

`/preview/*` is isolated browser-only fiction with no authenticated account, API upload or database writes. Existing preview examples and short IDs are not these pack files, organisational IDs, publication evidence or worker receipts. The local staged workflow above exercises implemented native parser/intake/review contracts only when separately assembled and authorised; the ordinary protected/hosted app must not be described as having that staged write workflow. This delivery proves offline parser compatibility and reproducibility, **not** hosted ingestion, account readiness, publication, permission coverage, retrieval completeness or a live Decision Support answer.
