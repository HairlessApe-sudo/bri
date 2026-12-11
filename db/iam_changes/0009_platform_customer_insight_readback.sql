-- 0009 readback: fails loudly if the installed reads deviate from the reviewed definition.
DO $$
DECLARE f record; expected text[] := ARRAY[
  'bri.platform_insight_session(uuid,uuid,text)',
  'bri.read_platform_customer_profiles(uuid,uuid,text,text)',
  'bri.read_platform_customer_structure(uuid,uuid,text,text)',
  'bri.read_platform_customer_audit(uuid,uuid,text,text,timestamp with time zone,uuid,text,integer)'];
  name text;
BEGIN
  FOREACH name IN ARRAY expected LOOP
    SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner) AS owner, p.provolatile INTO f
      FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND THEN RAISE EXCEPTION '0009 readback: % missing', name; END IF;
    IF NOT f.prosecdef OR f.owner <> 'bri_migrator' OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, pg_temp'] OR f.provolatile <> 's' THEN
      RAISE EXCEPTION '0009 readback: % has unexpected security attributes', name;
    END IF;
    IF has_function_privilege('bri_app', name, 'EXECUTE') THEN RAISE EXCEPTION '0009 readback: bri_app can execute %', name; END IF;
    IF name LIKE 'bri.platform_insight_session%' THEN
      IF has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') THEN RAISE EXCEPTION '0009 readback: helper is callable'; END IF;
    ELSIF NOT has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') THEN
      RAISE EXCEPTION '0009 readback: dedicated login cannot execute %', name;
    END IF;
  END LOOP;
  IF (SELECT count(*) FROM pg_policies WHERE schemaname='bri' AND policyname IN ('platform_insight_structure','platform_insight_audit')
        AND cmd='SELECT' AND roles='{bri_migrator}') <> 2 THEN
    RAISE EXCEPTION '0009 readback: policies missing or widened';
  END IF;
  IF has_table_privilege('bri_customer_admin_api','bri.security_audit_events','SELECT')
     OR has_table_privilege('bri_customer_admin_api','bri.org_nodes','SELECT') THEN
    RAISE EXCEPTION '0009 readback: dedicated login has direct table access';
  END IF;
END $$;
