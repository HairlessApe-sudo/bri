-- 0014 readback: fails loudly if the customer service state and commercial integration deviate from the reviewed
-- definition.
DO $$
DECLARE f record; name text; t record; definition text; missing text;
 platform_functions text[] := ARRAY[
  'bri.set_customer_service_state(text,uuid,uuid,text,timestamp with time zone,boolean,text,uuid)',
  'bri.read_customer_service_state(uuid,uuid,text,text)',
  'bri.read_customer_service_states(uuid,uuid,text)'];
 shared_definers text[] := ARRAY['bri.customer_suspended(text)'];
BEGIN
  -- Definer functions: owner, fixed search path, exact EXECUTE.
  FOREACH name IN ARRAY platform_functions || shared_definers || ARRAY['bri.own_organisations_suspended()'] LOOP
    SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner) AS owner INTO f FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND THEN RAISE EXCEPTION '0014 readback: % missing', name; END IF;
    IF NOT f.prosecdef OR f.owner <> 'bri_migrator' OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, pg_temp'] THEN
      RAISE EXCEPTION '0014 readback: % has unexpected security attributes', name;
    END IF;
    IF EXISTS (SELECT FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
               WHERE p.oid = to_regprocedure(name) AND a.grantee = 0) THEN
      RAISE EXCEPTION '0014 readback: % is executable by PUBLIC', name;
    END IF;
  END LOOP;
  FOREACH name IN ARRAY platform_functions LOOP
    IF has_function_privilege('bri_app', name, 'EXECUTE') OR NOT has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') THEN
      RAISE EXCEPTION '0014 readback: % has unexpected EXECUTE', name;
    END IF;
  END LOOP;
  IF NOT has_function_privilege('bri_app', 'bri.customer_suspended(text)', 'EXECUTE')
  OR NOT has_function_privilege('bri_app', 'bri.own_organisations_suspended()', 'EXECUTE')
  OR has_function_privilege('bri_customer_admin_api', 'bri.own_organisations_suspended()', 'EXECUTE') THEN
    RAISE EXCEPTION '0014 readback: suspension helpers have unexpected EXECUTE';
  END IF;

  -- Tables: forced RLS, no direct privileges for any API role, no delete path for the history.
  FOREACH name IN ARRAY ARRAY['bri.customer_service_state','bri.customer_service_history'] LOOP
    IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid = name::regclass) THEN
      RAISE EXCEPTION '0014 readback: % lacks forced RLS', name;
    END IF;
    IF has_table_privilege('bri_app', name, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
    OR has_table_privilege('bri_customer_admin_api', name, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') THEN
      RAISE EXCEPTION '0014 readback: % is directly accessible to an API role', name;
    END IF;
  END LOOP;
  IF EXISTS (SELECT FROM pg_policies WHERE schemaname='bri' AND tablename='customer_service_history' AND cmd IN ('UPDATE','DELETE','ALL')) THEN
    RAISE EXCEPTION '0014 readback: the service history is not append-only';
  END IF;

  -- Enforcement: memberships of a suspended customer are invisible to the API role; every tenant-isolated table refuses it.
  IF NOT EXISTS (SELECT FROM pg_policies WHERE schemaname='bri' AND tablename='auth_tenant_memberships'
                 AND policyname='membership_customer_not_suspended' AND permissive='RESTRICTIVE' AND roles = ARRAY['bri_app']::name[]
                 AND position('customer_suspended(tenant_id)' IN qual) > 0) THEN
    RAISE EXCEPTION '0014 readback: membership suspension policy missing';
  END IF;
  SELECT string_agg(p.tablename, ', ') INTO missing FROM pg_policies p
  WHERE p.schemaname='bri' AND p.policyname='tenant_context_isolation' AND 'bri_app' = ANY (p.roles)
    AND NOT EXISTS (SELECT FROM pg_policies s WHERE s.schemaname='bri' AND s.tablename=p.tablename
                    AND s.policyname='customer_not_suspended' AND s.permissive='RESTRICTIVE' AND s.roles = ARRAY['bri_app']::name[]
                    AND position('customer_suspended(tenant_id)' IN s.qual) > 0
                    AND position('customer_suspended(tenant_id)' IN s.with_check) > 0);
  IF missing IS NOT NULL THEN RAISE EXCEPTION '0014 readback: tenant tables without the suspension policy: %', missing; END IF;
  FOREACH name IN ARRAY ARRAY['bri.customer_admin_reader(text,uuid,uuid,text)',
                              'bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)',
                              'bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamptz)'] LOOP
    IF position('bri.customer_suspended(t)' IN pg_get_functiondef(name::regprocedure)) = 0 THEN
      RAISE EXCEPTION '0014 readback: % does not refuse a suspended customer', name;
    END IF;
  END LOOP;

  -- Platform suspension: platform actor, authority, a reason, session handling and audit.
  definition := pg_get_functiondef('bri.set_customer_service_state(text,uuid,uuid,text,timestamptz,boolean,text,uuid)'::regprocedure);
  IF position('customer_lifecycle_actor' IN definition)=0 OR position('customer_platform_authority' IN definition)=0
  OR position('char_length(why) < 3' IN definition)=0 OR position('invalidate_security_sessions' IN definition)=0
  OR position('o.tenant_id<>t AND NOT bri.customer_suspended(o.tenant_id)' IN definition)=0
  OR position('platform.customer.suspended' IN definition)=0 OR position('customer_service_history' IN definition)=0 THEN
    RAISE EXCEPTION '0014 readback: platform suspension deviates';
  END IF;

  -- Audit vocabulary and the platform history.
  IF (SELECT pg_get_expr(conbin,conrelid) FROM pg_constraint
      WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check') NOT LIKE '%platform.customer.suspended%'
  OR position('platform.customer.suspended' IN pg_get_functiondef(
       'bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure)) = 0
  OR NOT EXISTS (SELECT FROM pg_policies WHERE schemaname='bri' AND tablename='security_audit_events'
                 AND policyname='commercial_audit_guard' AND permissive='RESTRICTIVE') THEN
    RAISE EXCEPTION '0014 readback: audit vocabulary deviates';
  END IF;
END $$;
