-- DEMO-14 A9 prerequisite: reset the password of the existing role bri_customer_admin_api (authorised 2026-12-14 16:23).
-- One transaction: verify state -> \password (typed twice, never echoed; psql sends only the SCRAM-SHA-256 verifier)
-- -> verify attributes and memberships unchanged -> COMMIT only on explicit confirmation. Nothing else is modified.
\set ON_ERROR_STOP on
\pset pager off
\pset footer off
BEGIN;
SET LOCAL password_encryption = 'scram-sha-256';
SET LOCAL statement_timeout = '15s';
SELECT current_database() = 'postgres' AND session_user = 'postgres' AS identity_ok,
       current_setting('password_encryption') = 'scram-sha-256' AS scram_ok,
       EXISTS (SELECT FROM pg_roles WHERE rolname = 'bri_customer_admin_api') AS role_exists \gset
\if :identity_ok
\else
  \echo 'STOP: not connected as postgres to database postgres'
  ROLLBACK;
  \quit
\endif
\if :role_exists
\else
  \echo 'STOP: role bri_customer_admin_api does not exist (it is never recreated here)'
  ROLLBACK;
  \quit
\endif
-- Fingerprint: every attribute except the password, plus every membership in either direction.
SELECT concat_ws('|', r.rolsuper, r.rolinherit, r.rolcreaterole, r.rolcreatedb, r.rolcanlogin, r.rolreplication,
         r.rolbypassrls, r.rolconnlimit, coalesce(r.rolvaliduntil::text, '-'), coalesce(array_to_string(r.rolconfig, ','), '-'),
         (SELECT coalesce(string_agg(concat_ws(':', m.roleid::regrole, m.member::regrole, m.grantor::regrole,
                  m.admin_option, m.inherit_option, m.set_option), ',' ORDER BY m.roleid, m.member), '-')
            FROM pg_auth_members m WHERE r.oid IN (m.roleid, m.member))) AS fp,
       (r.rolcanlogin AND NOT r.rolsuper AND NOT r.rolinherit AND NOT r.rolcreaterole AND NOT r.rolcreatedb
        AND NOT r.rolreplication AND NOT r.rolbypassrls) AS attributes_ok
  FROM pg_roles r WHERE r.rolname = 'bri_customer_admin_api' \gset before_
\echo 'before:' :'before_fp'
\if :before_attributes_ok
\else
  \echo 'STOP: unexpected role attributes; nothing changed'
  ROLLBACK;
  \quit
\endif
\echo ''
\echo 'Enter the NEW password twice (input is not shown). Use letters and digits only, 32+ characters.'
\password bri_customer_admin_api
SELECT concat_ws('|', r.rolsuper, r.rolinherit, r.rolcreaterole, r.rolcreatedb, r.rolcanlogin, r.rolreplication,
         r.rolbypassrls, r.rolconnlimit, coalesce(r.rolvaliduntil::text, '-'), coalesce(array_to_string(r.rolconfig, ','), '-'),
         (SELECT coalesce(string_agg(concat_ws(':', m.roleid::regrole, m.member::regrole, m.grantor::regrole,
                  m.admin_option, m.inherit_option, m.set_option), ',' ORDER BY m.roleid, m.member), '-')
            FROM pg_auth_members m WHERE r.oid IN (m.roleid, m.member))) = :'before_fp' AS unchanged
  FROM pg_roles r WHERE r.rolname = 'bri_customer_admin_api' \gset after_
\echo 'attributes and memberships unchanged:' :after_unchanged
\prompt 'Type COMMIT to keep the new password (anything else rolls back): ' answer
\echo ''
SELECT (:'answer' = 'COMMIT' AND :'after_unchanged' = 't') AS go \gset
\if :go
  COMMIT;
  \echo 'BRI_PASSWORD_RESET=COMMITTED'
\else
  ROLLBACK;
  \echo 'BRI_PASSWORD_RESET=ROLLED_BACK (password unchanged)'
\endif
