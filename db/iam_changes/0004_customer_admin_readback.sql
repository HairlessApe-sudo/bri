-- Run before committing the dedicated runtime grant. Also supports Owner readback.
DO $$
DECLARE admin_role name := 'bri_customer_admin_api';
 expected oid := 'bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)'::regprocedure;
 reader oid := 'bri_iam_owner.customer_identity_matches(uuid,text)'::regprocedure;
BEGIN
 IF session_user NOT IN ('postgres','bri_migrator') OR current_user <> session_user OR current_database() <> 'postgres' THEN
   RAISE EXCEPTION 'Actual installation owner required';
 END IF;
 IF pg_has_role('bri_app',admin_role,'MEMBER') OR has_function_privilege('bri_app',expected,'EXECUTE')
   OR has_function_privilege('bri_app',reader,'EXECUTE') OR has_function_privilege(admin_role,reader,'EXECUTE')
   OR NOT has_function_privilege(admin_role,expected,'EXECUTE')
   OR NOT EXISTS (SELECT FROM pg_proc WHERE oid=expected AND prosecdef AND pg_get_userbyid(proowner)='bri_migrator')
   OR NOT EXISTS (SELECT FROM pg_proc WHERE oid=reader AND prosecdef AND pg_get_userbyid(proowner)='postgres')
   OR EXISTS (SELECT FROM pg_auth_members m WHERE (m.member=admin_role::regrole OR m.roleid=admin_role::regrole)
   -- Only the provider-managed creator edge is allowed (see docs/demo14-provider-role-edge.md).
   AND NOT coalesce(m.roleid=admin_role::regrole AND m.member=(SELECT oid FROM pg_roles WHERE rolname='postgres') AND m.grantor=(SELECT oid FROM pg_roles WHERE rolname='supabase_admin') AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option,false))
   OR EXISTS (SELECT FROM pg_roles WHERE rolname=admin_role AND
      (NOT rolcanlogin OR rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
   OR EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','f')
        AND has_any_column_privilege(admin_role,c.oid,'SELECT,INSERT,UPDATE,REFERENCES'))
   OR EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','f')
        AND has_table_privilege(admin_role,c.oid,'DELETE,TRUNCATE,TRIGGER'))
   OR EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND p.oid<>expected
        AND has_schema_privilege(admin_role,n.oid,'USAGE') AND has_function_privilege(admin_role,p.oid,'EXECUTE'))
 THEN RAISE EXCEPTION 'Customer administration effective ACL verification failed'; END IF;
 IF current_setting('server_version_num')::int >= 170000 THEN
   IF EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
     WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','f')
       AND has_table_privilege(admin_role,c.oid,'MAINTAIN')) THEN
     RAISE EXCEPTION 'Customer administration effective ACL verification failed: MAINTAIN';
   END IF;
 END IF;
END $$;
