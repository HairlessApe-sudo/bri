# DEMO-14 A5 — Supabase provider objects in the customer administration ACL checks

## Finding (hosted, read-only diagnostic 2026-12-14, `handover/demo14/acl-diagnostic.out`)

Supabase PostgreSQL 17.11 has the `pg_stat_statements` extension installed in schema `extensions`.
The extension's own install script grants `SELECT` to `PUBLIC` on its two views,
`extensions.pg_stat_statements` and `extensions.pg_stat_statements_info`. `extensions` is usable only by the
platform roles (anon, authenticated, service_role, postgres). It is **not** usable by `PUBLIC`, by
`bri_customer_admin_api` or by `bri_app`.

The relation scans in the 0004/0006/0008 checks used `has_any_column_privilege` and `has_table_privilege`,
which ignore schema USAGE. So they counted the PUBLIC grant as a privilege of the restricted login, and the
0004 readback raised `Customer administration effective ACL verification failed`. The login cannot reach
those views (permission denied for schema `extensions`). Those two objects are the only ones flagged; the
login had no other relation or function exposure.

The qualified clusters had no provider extensions, so qualification could not see this.

## Correction

Every relation scan (0004 readback ×3 including MAINTAIN, 0006 install check, 0006 readback, 0008 readback)
tolerates a hit only if **all** of the following hold. The predicate is byte-identical in every file and in
`scripts/demo13/customer_admin_install.py` (`PROVIDER_PUBLIC_EXEMPTION`):

1. the relation is a member of an installed extension (provider-managed, `pg_depend` deptype `e`);
2. it is outside every BRI schema (`nspname !~ '^bri'`);
3. the login has no USAGE on its schema, so the privilege is unusable;
4. no table or column ACL entry names the login, so the privilege comes from PUBLIC only.

No schema is listed or excluded. Function scans already required schema USAGE and are unchanged.
Supabase PUBLIC grants and provider schemas are not modified.

Each of the following is still rejected (qualified):

- USAGE on the provider schema, granted to PUBLIC or to the login;
- a direct or column grant to the login;
- a non-extension relation granted to PUBLIC;
- an extension-member relation in a BRI schema;
- any BRI relation granted to PUBLIC or to the login.

## Qualification fidelity

`tests/demo09_customer_lifecycle_pg.py` `provider_objects()` builds the hosted objects in every replay. It
asserts that the original scan flags exactly the two hosted objects, so every lifecycle, 0009, AI-controls,
pool and IAM (PG17) run happens under hosted conditions. `a5_continuation()` replays A5 itself:

1. 0003 commits.
2. The original 0004 readback fails.
3. The installer continues from the "0003 committed" state: it verifies the reader against the accepted 0003,
   without re-running it, and then installs the corrected 0004, 0005–0008.

## Installer

- New plan `iam-0004 + core`. It is accepted only when the live 0003 reader is byte-identical to the accepted
  0003 (body sha256 `5a725cfc…07ae`, SECURITY DEFINER, owner postgres, exact EXECUTE grants).
- Read-only preflight forecasts, checked before any change:
  - no relation exposure for the login;
  - no function the login could execute once 0004 grants USAGE on `bri`;
  - the login has CONNECT.
