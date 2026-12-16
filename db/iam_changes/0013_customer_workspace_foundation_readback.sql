-- 0013 readback: fails loudly if the customer workspace foundation deviates from the reviewed definition.
DO $$
DECLARE f record; name text; t text;
 admin_functions text[] := ARRAY[
  'bri.set_customer_module(text,uuid,uuid,text,timestamp with time zone,text,boolean,uuid)',
  'bri.read_customer_modules(uuid,uuid,text,text)',
  'bri.save_customer_role(text,uuid,uuid,text,timestamp with time zone,text,text,text[],uuid)',
  'bri.delete_customer_role(text,uuid,uuid,text,timestamp with time zone,text,uuid)',
  'bri.assign_customer_role(text,uuid,uuid,text,timestamp with time zone,uuid,text,text,boolean,uuid)',
  'bri.authorise_customer_member(text,uuid,uuid,text,timestamp with time zone,text,uuid)',
  'bri.add_customer_member(text,uuid,uuid,text,timestamp with time zone,uuid,text,uuid)',
  'bri.set_customer_member_status(text,uuid,uuid,text,timestamp with time zone,uuid,boolean,uuid)',
  'bri.customer_member_account(text,uuid,uuid,text,timestamp with time zone,uuid,uuid)',
  'bri.read_customer_people(text,uuid,uuid,text)',
  'bri.read_customer_roles(text,uuid,uuid,text)',
  'bri.read_customer_assignments(text,uuid,uuid,text)',
  'bri.read_customer_admin_audit(text,uuid,uuid,text,integer)'];
 internal_functions text[] := ARRAY[
  'bri.customer_admin_reader(text,uuid,uuid,text)',
  'bri.customer_admin_writer(text,uuid,uuid,text,timestamp with time zone,uuid)'];
BEGIN
  FOREACH name IN ARRAY admin_functions || internal_functions LOOP
    SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner) AS owner INTO f FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND THEN RAISE EXCEPTION '0013 readback: % missing', name; END IF;
    IF NOT f.prosecdef OR f.owner <> 'bri_migrator' OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, pg_temp'] THEN
      RAISE EXCEPTION '0013 readback: % has unexpected security attributes', name;
    END IF;
    IF has_function_privilege('bri_app', name, 'EXECUTE')
    OR has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') <> (name = ANY (admin_functions)) THEN
      RAISE EXCEPTION '0013 readback: % has unexpected EXECUTE', name;
    END IF;
    IF EXISTS (SELECT FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
               WHERE p.oid = to_regprocedure(name) AND a.grantee = 0) THEN
      RAISE EXCEPTION '0013 readback: % is executable by PUBLIC', name;
    END IF;
  END LOOP;
  -- Writers authorise through the existing actors: platform (60 minutes) and customer administrator (15 minutes).
  IF position('customer_lifecycle_actor' IN pg_get_functiondef('bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid)'::regprocedure))=0
  OR position('customer_platform_authority' IN pg_get_functiondef('bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid)'::regprocedure))=0
  OR position('platform_insight_session' IN pg_get_functiondef('bri.read_customer_modules(uuid,uuid,text,text)'::regprocedure))=0
  OR position('customer_admin_actor' IN pg_get_functiondef('bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))=0
  OR position('client_activation' IN pg_get_functiondef('bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))=0
  OR position('platform_superadmins' IN pg_get_functiondef('bri.customer_admin_reader(text,uuid,uuid,text)'::regprocedure))=0
  OR position('subject = actor' IN pg_get_functiondef('bri.assign_customer_role(text,uuid,uuid,text,timestamptz,uuid,text,text,boolean,uuid)'::regprocedure))=0
  OR position('platform.customer.module_enabled' IN pg_get_functiondef('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure))=0 THEN
    RAISE EXCEPTION '0013 readback: authority or audit reader deviates';
  END IF;
  -- Customer roles carry information permissions only, from the fixed allowlist.
  IF bri.customer_role_permissions() IS DISTINCT FROM
     ARRAY['organisation:read','knowledge:read','knowledge:propose','knowledge:review','knowledge:publish','ai_question:ask'] THEN
    RAISE EXCEPTION '0013 readback: customer role permission allowlist deviates';
  END IF;
  -- Tenant-isolated tables: forced row-level security, no PUBLIC access, the API role limited to its grants.
  FOREACH t IN ARRAY ARRAY['customer_modules','library_records','library_versions','library_events'] LOOP
    IF NOT EXISTS (SELECT FROM pg_class c WHERE c.oid = ('bri.' || t)::regclass AND c.relrowsecurity AND c.relforcerowsecurity
                   AND pg_get_userbyid(c.relowner) = 'bri_migrator')
    OR has_table_privilege('public', 'bri.' || t, 'SELECT') OR has_table_privilege('bri_app', 'bri.' || t, 'DELETE')
    OR has_table_privilege('bri_customer_admin_api', 'bri.' || t, 'SELECT') THEN
      RAISE EXCEPTION '0013 readback: table % deviates', t;
    END IF;
  END LOOP;
  IF has_table_privilege('bri_app', 'bri.customer_modules', 'INSERT') OR has_table_privilege('bri_app', 'bri.customer_modules', 'UPDATE')
  OR has_table_privilege('bri_app', 'bri.library_versions', 'UPDATE') OR has_table_privilege('bri_app', 'bri.library_events', 'UPDATE')
  OR NOT has_table_privilege('bri_app', 'bri.library_records', 'UPDATE') THEN
    RAISE EXCEPTION '0013 readback: API role table privileges deviate';
  END IF;
  IF (SELECT count(*) FROM pg_policy WHERE polrelid='bri.security_audit_events'::regclass AND polname IN
       ('workspace_foundation_audit_guard','workspace_foundation_audit','workspace_foundation_audit_read')) <> 3
  OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='bri.security_audit_events'::regclass
                 AND polname='workspace_foundation_audit_guard' AND NOT polpermissive)
  OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='bri.app_roles'::regclass AND polname='customer_roles_admin'
                 AND position('cr-%' IN pg_get_expr(polqual, polrelid)) > 0)
  OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid='bri.library_records'::regclass AND tgname='library_record_guard') THEN
    RAISE EXCEPTION '0013 readback: policies or guards deviate';
  END IF;
  IF EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='auth' AND c.relname='users'
             AND (has_table_privilege('bri_customer_admin_api',c.oid,'SELECT') OR has_table_privilege('bri_migrator',c.oid,'SELECT'))) THEN
    RAISE EXCEPTION '0013 readback: account isolation deviates';
  END IF;
END $$;
