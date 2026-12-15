-- 0012 readback: fails loudly if the communication and audit functions or policies deviate from the reviewed definition.
DO $$
DECLARE f record; name text; check_text text; expected text[] := ARRAY[
  'bri.customer_admin_onboarding_target(text,uuid,uuid,text,timestamp with time zone,uuid)',
  'bri.record_customer_admin_onboarding(text,uuid,uuid,text,timestamp with time zone,uuid,text,text,uuid,uuid)',
  'bri.read_customer_admin_communications(uuid,uuid,text,text)',
  'bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamp with time zone,timestamp with time zone,timestamp with time zone,uuid,integer)'];
BEGIN
  FOREACH name IN ARRAY expected LOOP
    SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner) AS owner INTO f FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND THEN RAISE EXCEPTION '0012 readback: % missing', name; END IF;
    IF NOT f.prosecdef OR f.owner <> 'bri_migrator' OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, pg_temp'] THEN
      RAISE EXCEPTION '0012 readback: % has unexpected security attributes', name;
    END IF;
    IF has_function_privilege('bri_app', name, 'EXECUTE') OR NOT has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') THEN
      RAISE EXCEPTION '0012 readback: % has unexpected EXECUTE', name;
    END IF;
  END LOOP;
  SELECT pg_get_expr(conbin,conrelid) INTO STRICT check_text FROM pg_constraint
   WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
  IF position('platform.client_admin.onboarding_issued' IN check_text)=0 OR position('platform.client_admin.onboarding_sent' IN check_text)=0 THEN
    RAISE EXCEPTION '0012 readback: audit vocabulary missing';
  END IF;
  IF (SELECT count(*) FROM pg_policy WHERE polrelid='bri.security_audit_events'::regclass AND polname IN
       ('administrator_communication_audit_guard','administrator_communication_audit','administrator_communication_read')) <> 3
  OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='bri.security_audit_events'::regclass
                 AND polname='administrator_communication_audit_guard' AND NOT polpermissive) THEN
    RAISE EXCEPTION '0012 readback: audit policies deviate';
  END IF;
  IF position('password_change_required' IN pg_get_functiondef('bri.customer_admin_onboarding_target(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))=0
  OR position('customer_lifecycle_actor' IN pg_get_functiondef('bri.record_customer_admin_onboarding(text,uuid,uuid,text,timestamptz,uuid,text,text,uuid,uuid)'::regprocedure))=0
  OR position('platform_insight_session' IN pg_get_functiondef('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure))=0
  OR EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='auth' AND c.relname='users'
             AND (has_table_privilege('bri_customer_admin_api',c.oid,'SELECT') OR has_table_privilege('bri_migrator',c.oid,'SELECT'))) THEN
    RAISE EXCEPTION '0012 readback: authority, setup state or account isolation deviates';
  END IF;
END $$;
