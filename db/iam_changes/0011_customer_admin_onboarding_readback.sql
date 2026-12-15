-- 0011 readback: fails loudly if the onboarding functions deviate from the reviewed definition.
DO $$
DECLARE f record; name text; expected text[] := ARRAY[
  'bri.authorise_customer_admin_provisioning(text,uuid,uuid,text,timestamp with time zone,text[])',
  'bri.prepare_customer_admins(text,uuid,uuid,text,timestamp with time zone,jsonb,uuid)',
  'bri.customer_admin_account_for_provisioning(text,uuid,uuid,text,timestamp with time zone,uuid)',
  'bri.read_customer_admin_accounts(uuid,uuid,text,text)'];
BEGIN
  FOREACH name IN ARRAY expected LOOP
    SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner) AS owner INTO f FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND THEN RAISE EXCEPTION '0011 readback: % missing', name; END IF;
    IF NOT f.prosecdef OR f.owner <> 'bri_migrator' OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, pg_temp'] THEN
      RAISE EXCEPTION '0011 readback: % has unexpected security attributes', name;
    END IF;
    IF has_function_privilege('bri_app', name, 'EXECUTE') OR NOT has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') THEN
      RAISE EXCEPTION '0011 readback: % has unexpected EXECUTE', name;
    END IF;
  END LOOP;
  FOREACH name IN ARRAY ARRAY['bri_iam_owner.customer_accounts_by_mailbox(text[])','bri_iam_owner.customer_account_states(uuid[])'] LOOP
    SELECT p.prosecdef, pg_get_userbyid(p.proowner) AS owner INTO f FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND OR NOT f.prosecdef OR f.owner <> 'postgres'
    OR has_function_privilege('bri_app', name, 'EXECUTE') OR has_function_privilege('bri_customer_admin_api', name, 'EXECUTE')
    OR NOT has_function_privilege('bri_migrator', name, 'EXECUTE') THEN
      RAISE EXCEPTION '0011 readback: % has unexpected attributes or EXECUTE', name;
    END IF;
  END LOOP;
  IF position($q$'60 minutes'$q$ IN pg_get_functiondef('bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)'::regprocedure))=0
  OR position('password_change_required' IN pg_get_functiondef('bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)'::regprocedure))=0
  OR position($q$'15 minutes'$q$ IN pg_get_functiondef('bri.customer_admin_actor(text,uuid,uuid,text,timestamptz)'::regprocedure))=0
  OR EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='auth' AND c.relname='users'
             AND (has_table_privilege('bri_customer_admin_api',c.oid,'SELECT') OR has_table_privilege('bri_migrator',c.oid,'SELECT'))) THEN
    RAISE EXCEPTION '0011 readback: freshness, confirmation or account isolation deviates';
  END IF;
END $$;
