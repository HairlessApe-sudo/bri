# Stage B — BRS commercial authority and BRI integration: architecture (approved basis)

Prepared 2026-12-18. **Approved by the Owner on 2026-12-18 (10:19) as the development basis, with the decisions and adjustments in §0 and the later decisions in §0a.** That approval authorises architecture and development only. It does not authorise production database migrations, privileged credentials or production integration activation; those need the packages in §8.

The interface between BRS and BRI is defined in `docs/integration/bri-integration-contract-v1.md`; this document gives its context. Where the two differ in wire-level detail, the contract governs.

## 0. Owner decisions and required adjustments (2026-12-18 10:19)

**Decisions:**
1. The architecture is approved: reuse the existing BRS commercial model and integration infrastructure; no rebuild.
2. Ed25519 signed requests.
3. MFA is mandatory throughout the BRS Control Centre staff environment. Customer-facing portals keep their own authentication policies.
4. Noordlicht and Zilvermeer remain unlinked demonstration tenants.
5. Black Raven Studios is reconciled as an existing customer. Afterwards a new demonstration customer is created through BRS to verify the complete provisioning and onboarding journey.

**Adjustments, and how the design meets them:**

- **Complete customer activation through BRS.** The Owner never needs BRI Platform Administration for normal onboarding.
  - The integration offers:
    - initial administrator preparation;
    - invitation and confirmation status per prepared administrator;
    - the minimum eligible administrator check;
    - customer activation;
    - authorised recovery;
    - new sign-in details for a prepared administrator who has not finished setup.
  - Each uses the existing qualified BRI rules, so activation and eligibility are unchanged. Administrators confirm themselves in BRI when they finish setup; BRS reads the result.
  - BRS receives only what onboarding needs: the prepared administrators' names, email addresses and setup, confirmation and eligibility status. No other personal or operational data.
- **Organisation Setup Mode.**
  - The 90 days run from the creation of the BRI operational environment (`bri.tenants.created_at`). This is already how the database rule works.
  - Provisioning sets that moment; linking an existing tenant never changes `created_at`, so its period does not restart.
- **Credential handling.**
  - Temporary passwords, setup links, the provisioning key and signing keys are never written to BRS operation records, retry queues, reconciliation records, audit records or logs:
    - the BRS server passes a temporary password from BRI's response straight to the operator's browser, once;
    - operation records hold only the outcome;
    - setup links stay inside BRI, which sends the onboarding email itself, as today.
  - A lost response (*outcome unknown*) is reconciled by reading state. It is never retried in a way that creates a second password. If a password was lost, the operator issues new sign-in details: the existing secure recovery behaviour.
  - Tests scan the BRS operation tables and logs for these values.
- **Integration security, database enforcement that does not trust the caller.**
  - The BRI database verifies the Ed25519 signature itself, in SQL. Prototype checked against the RFC 8032 vectors and 600 reference-library cases (all valid accepted; tampered signatures, messages, keys and malleable signatures rejected); about 25 ms per request.
  - BRS public keys are registered in the BRI database only by the authorised commissioning step (INT-1). Each key has its allowed operations and a validity period.
  - Each integration operation in the database:
    1. verifies the signature against the registered key;
    2. parses the signed request it verified;
    3. checks the operation against the key's scope and the operator's signed permission and MFA freshness;
    4. records the nonce (replay refused) and checks the timestamp against the database clock;
    5. acts only on a tenant linked to that environment reference.
  - Identifiers sent outside the signature are ignored. A compromised `bri_integration_api` login therefore cannot act without a valid BRS signature.
  - The integration identity never receives the provisioning key or customer operational information. Onboarding and recovery run in the BRI API with the server-side provisioning key (PRV-1), after the database has authorised the signed request.
- **Rollback and commercial authority.**
  - After cutover BRS stays the only commercial authority. Disabling the integration does **not** make BRI's commercial controls writable again; linked customers stay read-only in BRI.
  - **Emergency fallback.** The BRI platform administrator, with an authenticator check and a recorded reason, can apply one *emergency revision* to a linked customer (suspend, reactivate or modules). It is marked `source: emergency` in the revision ledger.
  - BRS reads it on its next reconciliation and marks the environment *requires reconciliation*. BRS refuses further entitlement changes for that environment until an operator explicitly acknowledges the emergency revision, either adopting its state or re-applying the BRS state with a recorded reason.
  - Stale overwrites are impossible: BRI applies only a revision higher than its last applied revision.
  - **During outages** BRI keeps enforcing the last successfully applied state; nothing expires or reverts. BRS queues changes and shows them as *pending*.

## 0a. Later Owner decisions (2026-12-18)

- **13:09, division of work.**
  - Cody implements the BRS Control Centre side of Stage B in the brs-control-centre repository.
  - Claude implements the BRI side: DB-7, suspension and reactivation, the integration API, integration identity and signature verification, entitlement synchronisation, provisioning, onboarding, activation and recovery, BRI testing and qualification preparation.
  - Neither duplicates the other's work. Interface changes go only through the versioned contract.
- **13:15, contract security clarifications (contract 1.1.0):**
  1. Commercial mutations need MFA within 60 minutes; reads may use the staff session window.
  2. Temporary passwords are never stored in idempotency records; only a redacted response is stored, from the outset.
  3. Queued operations and retries cannot bypass permission revocation or MFA freshness. Expired authorisation stops the operation until an operator confirms it again with fresh MFA.
- **13:27:** contract 1.1.1 accepted as the implementation basis. Production authorisation requirements are unchanged.

## 1. Summary

- **BRS has most of the model already.** The Control Centre has, from BRS-10, the commercial model this workflow needs:
  - customers (`organisations`, permanent uuid);
  - products and product instances;
  - subscriptions (`client_products`);
  - one environment per customer and product (`product_environments`, reference `BRS-ENV-nnnnn`, `external_id` = BRI tenant id, provisioning and service status);
  - revisioned entitlements with sync status;
  - an idempotent operations log with retry and reconciliation states;
  - credentials;
  - signed events;
  - a typed client for contract v1 (`/integration/v1`).
- **BRI never implemented its side.**
- **Approach.** BRI implements contract v1 with:
  - signed, operator-attributed requests;
  - explicit suspension and reactivation;
  - onboarding, activation and recovery operations;
  - a generic product-action extension (Organisation Setup Mode).
  - BRS extends its BRS-10 tables and adds staff MFA and the operator screens.
  - No new service, no duplicated customer record, and nothing copied between the two databases.
- **The pattern is generic.** A future product implements the same contract and declares its capabilities and product actions.

## 2. What exists today (inspected: BRS `15b00e3`, BRI `3a58bcd`)

| Area | BRS Control Centre | BRI |
|---|---|---|
| Commercial customer | `organisations`, contacts, `customer_onboarding`, agreements | `bri.tenants` (operational only) |
| Product and modules | `projects`, `product_entitlement_definitions`, `client_products` | `bri.customer_modules`, set by the BRI platform administrator |
| Environment link | `product_environments` | none |
| Operations | `integration_operations`, `integration_events` | Platform functions with a human platform administrator and a 60-minute authenticator check |
| Lifecycle | `service_status` (recorded, not delivered) | Activation; **no suspension** (added in DB-7) |
| Authentication | Supabase (BRS), staff sections, **no MFA** | Supabase (BRI), authenticator required, sessions checked per request |
| Integration | Health-only profile; contract v1 client and synthetic tests | `/live`, `/ready` only |

## 3. Ownership and identifiers

- **BRS owns:** commercial customer, catalogue, subscriptions, module entitlements, commercial lifecycle (product-specific suspension and reactivation), onboarding initiation and support.
- **BRI owns:** the operational tenant and its contents, and enforcement.
- **Identifiers** (permanent):
  - BRS customer: `organisations.id`;
  - BRS environment reference: `BRS-ENV-nnnnn` (the idempotency anchor);
  - BRI tenant id: generated by BRI.
  - BRI keeps one immutable link per tenant.
- **Entitlement.**
  - BRS is authoritative (`environment_entitlements`, revisioned).
  - BRI keeps its last applied revision as the operational state, which feeds `customer_modules`, and enforces it.
  - BRI refuses older revisions.

## 4. Integration interface (BRI)

See the contract for endpoints, schemas, signing, errors and idempotency.

- **Router.** A separate `/integration/v1`. It refuses user tokens and development identities.
- **Identity.**
  - One per BRI instance: the BRS commercial control plane.
  - In BRI's audit, a dedicated service principal without any sign-in identity acts for it, attributed to the signed operator.
  - Its authority over a customer comes only from that customer's BRS link.
- **Database login.** `bri_integration_api`: EXECUTE on the integration functions only, no table grants, no inheritance.
- **Same rules.** The integration versions of the qualified BRI functions differ from the originals only in how the actor is established. A readback checks this.

## 5. Customer suspension and reactivation (enforced in BRI)

- **Trigger.** An explicit, confirmed operator action with a reason, delivered as an entitlement revision. Never automatic.
- **BRI state.** `bri.customer_service_state` and its history, plus the platform audit.
- **Enforcement in the database:**
  - the API role never sees a suspended customer's memberships, so no session or request reaches it;
  - every tenant-isolated table and the customer-administration actors refuse it;
  - the website shows a plain suspension notice at sign-in.
- **Sessions.** A person belongs to one customer organisation in BRI, so suspension signs out all of that customer's people. Platform administrators hold no customer membership and are unaffected.
- **Preserved:** all data, structure, users, roles, knowledge, audit and entitlements.
- **Reactivation** restores access under the current configuration, with a new sign-in.
- **Interim, before the integration:** Suspend and Reactivate in BRI Platform Administration (authenticator plus reason). After cutover this becomes the emergency fallback only (§0). Implemented and tested as B-1 (`0014`, R5-1, R5-2, R5-B1).

## 6. BRS Control Centre (Cody)

- **Staff MFA** across the whole staff environment: enrolment, aal2 sessions, recovery codes. Customer portals unchanged.
- **Customer page "Products" section:**
  - assign product, which creates the subscription and environment and queues provisioning;
  - module selection (reusing the accepted BRI layout and wording);
  - provisioning and synchronisation status (*pending*, *synced*, *failed*, *requires reconciliation*, *requires operator confirmation*), with Retry and Reconcile;
  - Suspend and Reactivate;
  - the Setup Mode panel (the accepted BRI panel, moved);
  - onboarding: prepare administrators, invitation and confirmation status, new sign-in details, activation, recovery.
- **Customer list:** a per-product lifecycle column.
- **Worker:** queued operations, retries with backoff; *outcome unknown* is reconciled, never blindly retried; expired operator authorisation needs re-confirmation (contract §4.1).
- **The BRI instance** moves from health-only to contract `1` once BRI declares the capabilities.

## 7. Migration and cutover

1. BRI package DB-7 (one focused package, qualified on PG17 with the historical checks plus R5 checks):
   - service state and enforcement;
   - link table;
   - revision ledger (with `source`);
   - nonce and idempotency ledgers;
   - registered keys;
   - SQL signature verification;
   - integration functions;
   - `bri_integration_api` grants.
2. BRS migration #23: MFA, operator attribution, new operation types, signed-key credential kind, *requires reconciliation* and *requires operator confirmation*.
3. Interim: suspension in BRI Platform Administration.
4. **Reconciliation.**
   - Black Raven Studios is linked as an existing customer. Revision 1 from BRS carries today's modules (knowledge, ai), so users see no change.
   - Noordlicht and Zilvermeer stay unlinked.
   - Then a new demonstration customer is created through BRS end to end.
5. **Cutover.**
   - Linked customers become read-only in BRI Platform Administration, apart from the emergency revision.
   - The BRI pages are removed only after the Owner accepts the BRS replacement in production.

## 8. Authorisations needed later

| Ref | What |
|---|---|
| DB-7 | Install the BRI package after binding PG17 qualification (includes the restricted login `bri_integration_api`) |
| INT-1 | Integration key pair: the private key in BRS Vercel (Sensitive, set by the Owner); the public key registered in BRI |
| PRV-4 | Use of the provisioning key for onboarding, sign-in details and recovery initiated from BRS |
| BRS-M23 | Apply BRS migration #23 to the BRS hosted database |
| MFA-1 | Enable staff MFA in the BRS Supabase project; the Owner accounts enrol |
| RT-5 | Switch on the integration and the read-only BRI pages after verification |

## 9. Delivery plan

1. **B-1 (BRI):** suspension in BRI Platform Administration; R5 database and browser checks. **Done** on `cloudy/release4` (`97c1cfc`), not published.
2. **B-2 (BRI):** DB-7 part 2 and `/integration/v1` with signing, nonce, operator attribution, idempotency, entitlements, provisioning, onboarding, activation, recovery, Setup Mode; denial tests.
3. **B-3 (BRS, Cody):** MFA, migration #23, Products section, lifecycle column, worker operations; end-to-end tests against a local BRI and the contract test vectors.
4. **B-4:** hosted commissioning, Black Raven Studios reconciliation, new demonstration customer, cutover, Owner acceptance.

Each phase is published when tested.
