-- Readback after 0008 and after EVERY later migration (supersedes the 0006 readback).
-- 1. Dedicated login: exact function allowlist, no table rights, no memberships.
-- 2. No count-based loss guard trigger remains.
-- 3. No ordinary operation is gated on the eligible-administrator count
--    (only activation and raising the minimum may be). If this fails after a
--    later migration, re-run 0008 (idempotent) and this readback.
-- DEMO-14 A5: a PUBLIC-only grant on a provider extension relation in a schema the login cannot use is not a BRI
-- privilege (docs/demo14-provider-public-objects.md). Every other relation privilege still fails verification.
DO $$
DECLARE admin_role name := 'bri_customer_admin_api'; allowed oid[] := ARRAY[
 'bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)'::regprocedure,
 'bri.read_platform_customers(uuid,uuid,text,text)'::regprocedure,
 'bri.create_platform_customer(text,text,text,text,uuid,uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.activate_platform_customer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.suspend_customer_administrator(text,uuid,uuid,uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.prepare_recovery_customer_administrator(text,uuid,uuid,text,timestamptz,uuid,text,uuid)'::regprocedure]::oid[];
 private oid[] := ARRAY[
 'bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)'::regprocedure,
 'bri.customer_platform_authority(text,uuid)'::regprocedure,
 'bri.customer_admin_actor(text,uuid,uuid,text,timestamptz)'::regprocedure]::oid[];
 gate constant text := '\(\s*SELECT\s+count\(\*\)\s+FROM\s+bri\.governance_eligible(\s+\w+)?\s+WHERE\s+(\w+\.)?tenant_id\s*=\s*(\$1|t|\w+\.tenant_id)\s*\)\s*>=\s*\w+\.min_emergency_admins';
BEGIN
 IF pg_has_role('bri_app',admin_role,'MEMBER')
 OR EXISTS (SELECT FROM unnest(allowed) f WHERE has_function_privilege('bri_app',f,'EXECUTE') OR NOT has_function_privilege(admin_role,f,'EXECUTE'))
 OR EXISTS (SELECT FROM unnest(private) f WHERE has_function_privilege('bri_app',f,'EXECUTE') OR has_function_privilege(admin_role,f,'EXECUTE'))
 OR EXISTS (SELECT FROM pg_auth_members m WHERE (m.member=admin_role::regrole OR m.roleid=admin_role::regrole)
   -- Only the provider-managed creator edge is allowed (see docs/demo14-provider-role-edge.md).
   AND NOT coalesce(m.roleid=admin_role::regrole AND m.member=(SELECT oid FROM pg_roles WHERE rolname='postgres') AND m.grantor=(SELECT oid FROM pg_roles WHERE rolname='supabase_admin') AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option,false))
 OR EXISTS (SELECT FROM pg_roles WHERE rolname=admin_role AND
    (NOT rolcanlogin OR rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
 OR EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','f')
      AND (has_any_column_privilege(admin_role,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')
           OR has_table_privilege(admin_role,c.oid,'DELETE,TRUNCATE,TRIGGER'))
      AND NOT (n.nspname !~ '^bri' AND NOT has_schema_privilege(admin_role,n.oid,'USAGE')
             AND EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_class'::regclass AND d.objid=c.oid
                         AND d.refclassid='pg_extension'::regclass AND d.deptype='e')
             AND NOT EXISTS (SELECT FROM aclexplode(c.relacl) x WHERE x.grantee=admin_role::regrole::oid)
             AND NOT EXISTS (SELECT FROM pg_attribute a, aclexplode(a.attacl) x
                             WHERE a.attrelid=c.oid AND x.grantee=admin_role::regrole::oid)))
 OR EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND p.oid<>ALL(allowed)
      AND has_schema_privilege(admin_role,n.oid,'USAGE') AND has_function_privilege(admin_role,p.oid,'EXECUTE'))
 OR EXISTS (SELECT FROM pg_proc WHERE oid=ANY(allowed||private) AND (NOT prosecdef OR pg_get_userbyid(proowner)<>'bri_migrator'))
 THEN RAISE EXCEPTION 'Customer administration effective ACL verification failed'; END IF;
 IF EXISTS (SELECT FROM pg_trigger WHERE NOT tgisinternal AND tgfoid='bri.guard_client_admin_loss()'::regprocedure) THEN
   RAISE EXCEPTION 'Count-based administrator loss guard still installed';
 END IF;
 IF EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='bri' AND p.proname NOT IN ('guard_client_activation','guard_client_minimum_change',
        'guard_client_admin_loss','read_platform_customers','suspend_customer_administrator','prepare_recovery_customer_administrator')
      AND (p.prosrc ~ gate OR (p.prosrc ~* 'governance_eligible' AND p.prosrc ~* 'min_emergency_admins'
           AND NOT ((p.oid, encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')) IN (
                -- DEMO-14: the original AM7 Noordlicht functions (0044/0045/0047), recognised only by exact
                -- signature and body hash: exact-two activation/withdrawal tooling and a read-only status.
                -- They never gate suspension, revocation or ordinary operations; any change re-arms the scan.
                (to_regprocedure('bri.am7_noordlicht(jsonb,timestamptz)'),'d6e7e1bc7047183d2fab525fd63ee5f7c7296d3e6ebe1ca0d85316cf059d9667'),
                (to_regprocedure('bri.am7_admin_execute(uuid,jsonb)'),'4b32e68791523fa4b88c0efeda78e6f71fe23a66f8763aaf6b7712d968ff066c'),
                (to_regprocedure('bri.read_am7_noordlicht_status(uuid,uuid,text,uuid)'),'c847eff86188caa41fbc999785e8fbdefcb730a081f271e73aa8a3307fd91b91'))
              AND (p.proname='read_am7_noordlicht_status' OR NOT has_function_privilege('bri_app',p.oid,'EXECUTE')))))) THEN
   RAISE EXCEPTION 'Ordinary operation still gated on eligible administrator count: re-run 0008';
 END IF;
END $$;
