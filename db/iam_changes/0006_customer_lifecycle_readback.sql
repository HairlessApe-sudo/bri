-- Re-runnable effective ACL readback for bri_customer_admin_api after 0006.
-- Run as postgres or bri_migrator after every later migration; raises on drift.
-- DEMO-14 A5: a PUBLIC-only grant on a provider extension relation in a schema the login cannot use is not a BRI
-- privilege (docs/demo14-provider-public-objects.md). Every other relation privilege still fails verification.
DO $$
DECLARE admin_role name := 'bri_customer_admin_api'; allowed oid[] := ARRAY[
 'bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)'::regprocedure,
 'bri.read_platform_customers(uuid,uuid,text,text)'::regprocedure,
 'bri.create_platform_customer(text,text,text,text,uuid,uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.activate_platform_customer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure]::oid[];
BEGIN
 IF pg_has_role('bri_app',admin_role,'MEMBER')
 OR EXISTS (SELECT FROM unnest(allowed) f WHERE has_function_privilege('bri_app',f,'EXECUTE') OR NOT has_function_privilege(admin_role,f,'EXECUTE'))
 OR has_function_privilege('bri_app','bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)'::regprocedure,'EXECUTE')
 OR has_function_privilege(admin_role,'bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)'::regprocedure,'EXECUTE')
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
 OR EXISTS (SELECT FROM pg_proc WHERE oid=ANY(allowed) AND (NOT prosecdef OR pg_get_userbyid(proowner)<>'bri_migrator'))
 THEN RAISE EXCEPTION 'Customer lifecycle effective ACL verification failed'; END IF;
END $$;
