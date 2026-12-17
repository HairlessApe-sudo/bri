-- 0013 readback: fails loudly if the customer workspace foundation deviates from the reviewed definition.
DO $$
DECLARE f record; name text; t text; definition text;
 api_functions text[] := ARRAY[
  'bri.set_customer_module(text,uuid,uuid,text,timestamp with time zone,text,boolean,uuid)',
  'bri.read_customer_modules(uuid,uuid,text,text)',
  'bri.request_admin_change(text,uuid,uuid,text,timestamp with time zone,text,uuid,text,jsonb,uuid,uuid)',
  'bri.create_admin_batch(text,uuid,uuid,text,timestamp with time zone,text,uuid)',
  'bri.submit_admin_batch(text,uuid,uuid,text,timestamp with time zone,uuid,uuid)',
  'bri.withdraw_admin_batch(text,uuid,uuid,text,timestamp with time zone,uuid,uuid)',
  'bri.decide_admin_changes(text,uuid,uuid,text,timestamp with time zone,uuid[],uuid)',
  'bri.read_admin_batches(text,uuid,uuid,text)',
  'bri.set_customer_setup_mode(text,uuid,uuid,text,timestamp with time zone,boolean,uuid)',
  'bri.read_customer_setup_mode(uuid,uuid,text,text)',
  'bri.read_customer_setup(text,uuid,uuid,text)',
  'bri.end_customer_setup(text,uuid,uuid,text,timestamp with time zone,uuid)',
  'bri.decide_admin_change(text,uuid,uuid,text,timestamp with time zone,uuid,boolean,text,uuid)',
  'bri.admin_change_account(text,uuid,uuid,text,timestamp with time zone,uuid,uuid)',
  'bri.complete_admin_change(text,uuid,uuid,text,timestamp with time zone,uuid,uuid,boolean,text,uuid)',
  'bri.admin_change_delivery(text,uuid,uuid,text,timestamp with time zone,uuid,uuid)',
  'bri.withdraw_admin_change(text,uuid,uuid,text,timestamp with time zone,uuid,uuid)',
  'bri.read_admin_changes(text,uuid,uuid,text,integer)',
  'bri.count_admin_changes_awaiting(text,uuid,uuid,text)',
  'bri.suspend_customer_member(text,uuid,uuid,text,timestamp with time zone,uuid,uuid)',
  'bri.read_customer_people(text,uuid,uuid,text)',
  'bri.read_customer_roles(text,uuid,uuid,text)',
  'bri.read_customer_assignments(text,uuid,uuid,text)',
  'bri.read_customer_admin_audit(text,uuid,uuid,text,integer)'];
 definer_internal text[] := ARRAY[
  'bri.customer_admin_reader(text,uuid,uuid,text)',
  'bri.customer_admin_writer(text,uuid,uuid,text,timestamp with time zone,uuid)'];
 owner_only text[] := ARRAY[
  'bri.customer_eligible_admins(text)', 'bri.customer_role_state(text,text)', 'bri.customer_unit_state(text,text)',
  'bri.admin_change_state(text,text,uuid,text,jsonb,jsonb)', 'bri.admin_change_recheck(text,bri.admin_change_requests)',
  'bri.customer_setup_active(text)', 'bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamp with time zone)',
  'bri.setup_mode_permits(text)', 'bri.actor_covers(text,uuid,text)', 'bri.admin_change_escalates(text,uuid,text,uuid,text,jsonb)',
  'bri.customer_admin_request_actor(text,uuid,uuid,text,timestamp with time zone,uuid)', 'bri.admin_batch_planned(text,uuid)',
  'bri.admin_batch_dependencies(text,uuid,text,text,jsonb)',
  'bri.admin_change_event(text,uuid,uuid,text,uuid)', 'bri.admin_change_apply(text,bri.admin_change_requests,uuid,uuid)',
  'bri.admin_change_housekeeping(text)'];
BEGIN
  FOREACH name IN ARRAY api_functions || definer_internal LOOP
    SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner) AS owner INTO f FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND THEN RAISE EXCEPTION '0013 readback: % missing', name; END IF;
    IF NOT f.prosecdef OR f.owner <> 'bri_migrator' OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, pg_temp'] THEN
      RAISE EXCEPTION '0013 readback: % has unexpected security attributes', name;
    END IF;
    IF has_function_privilege('bri_app', name, 'EXECUTE')
    OR has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') <> (name = ANY (api_functions)) THEN
      RAISE EXCEPTION '0013 readback: % has unexpected EXECUTE', name;
    END IF;
  END LOOP;
  -- Internal helpers run only inside the definer functions: not definer, executable by nobody but the owner.
  FOREACH name IN ARRAY owner_only LOOP
    SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner) AS owner INTO f FROM pg_proc p WHERE p.oid = to_regprocedure(name);
    IF NOT FOUND OR f.prosecdef OR f.owner <> 'bri_migrator' OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, pg_temp']
    OR has_function_privilege('bri_app', name, 'EXECUTE') OR has_function_privilege('bri_customer_admin_api', name, 'EXECUTE') THEN
      RAISE EXCEPTION '0013 readback: internal % deviates', name;
    END IF;
  END LOOP;
  FOREACH name IN ARRAY api_functions || definer_internal || owner_only LOOP
    IF EXISTS (SELECT FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
               WHERE p.oid = to_regprocedure(name) AND a.grantee = 0) THEN
      RAISE EXCEPTION '0013 readback: % is executable by PUBLIC', name;
    END IF;
  END LOOP;
  -- The direct write functions of the first draft must not exist: every change goes through approval.
  IF EXISTS (SELECT FROM pg_proc WHERE pronamespace='bri'::regnamespace AND proname IN
       ('save_customer_role','delete_customer_role','assign_customer_role','authorise_customer_member',
        'add_customer_member','set_customer_member_status','customer_member_account')) THEN
    RAISE EXCEPTION '0013 readback: a direct administrative write function exists';
  END IF;
  -- Authority, dual approval, minimum and revalidation are where they must be.
  definition := pg_get_functiondef('bri.decide_admin_change(text,uuid,uuid,text,timestamptz,uuid,boolean,text,uuid)'::regprocedure);
  IF position('r.requested_by = actor' IN definition)=0 OR position('governance_eligible' IN definition)=0
  OR position('admin_change_recheck' IN definition)=0 OR position('FOR UPDATE' IN definition)=0
  OR position('customer_admin_writer' IN definition)=0 THEN
    RAISE EXCEPTION '0013 readback: approval decision deviates';
  END IF;
  -- Organisation Setup Mode: waiver only for permitted, non-escalating changes by an eligible administrator; the 60-minute
  -- window only for such changes; at most one activation, ending 90 days after customer creation, never extended.
  definition := pg_get_functiondef('bri.request_admin_change(text,uuid,uuid,text,timestamptz,text,uuid,text,jsonb,uuid,uuid)'::regprocedure);
  IF position('setup_mode_permits(kind)' IN definition)=0 OR position('NOT bri.admin_change_escalates' IN definition)=0
  OR position('governance_eligible' IN definition)=0 OR position('IF long_window AND NOT waive THEN' IN definition)=0
  OR position('batch IS NULL AND bri.customer_setup_active' IN definition)=0 THEN
    RAISE EXCEPTION '0013 readback: setup mode waiver deviates';
  END IF;
  definition := pg_get_functiondef('bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamptz)'::regprocedure);
  IF position($w$totp>checked-interval '60 minutes'$w$ IN definition)=0 OR position('governance_eligible' IN definition)=0
  OR position('customer_setup_active' IN definition)=0 OR position('client_activation' IN definition)=0
  OR position('platform_superadmins' IN definition)=0 THEN
    RAISE EXCEPTION '0013 readback: setup actor deviates';
  END IF;
  IF bri.setup_mode_permits('admin.appoint') OR bri.setup_mode_permits('admin.remove') OR bri.setup_mode_permits('admin.restore')
  OR bri.setup_mode_permits('member.restore') OR NOT bri.setup_mode_permits('structure.create') THEN
    RAISE EXCEPTION '0013 readback: setup mode permitted changes deviate';
  END IF;
  IF position($w$created + interval '90 days'$w$ IN pg_get_functiondef('bri.guard_customer_setup_mode()'::regprocedure))=0
  OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid='bri.customer_setup_mode'::regclass AND tgname='customer_setup_mode_guard')
  OR EXISTS (SELECT FROM pg_policy WHERE polrelid='bri.customer_setup_mode'::regclass AND polcmd IN ('d','*'))
  OR position('customer_platform_authority' IN pg_get_functiondef('bri.set_customer_setup_mode(text,uuid,uuid,text,timestamptz,boolean,uuid)'::regprocedure))=0 THEN
    RAISE EXCEPTION '0013 readback: setup mode safeguards deviate';
  END IF;
  definition := pg_get_functiondef('bri.decide_admin_changes(text,uuid,uuid,text,timestamptz,uuid[],uuid)'::regprocedure);
  IF position('admin_change_recheck' IN definition)=0 OR position('governance_eligible' IN definition)=0
  OR position('x.requested_by <> actor' IN definition)=0 OR position('EXCEPTION WHEN raise_exception' IN definition)=0 THEN
    RAISE EXCEPTION '0013 readback: batch approval deviates';
  END IF;
  definition := pg_get_functiondef('bri.admin_change_state(text,text,uuid,text,jsonb,jsonb)'::regprocedure);
  IF position('customer_eligible_admins(t) - 1 < 2' IN definition)=0 OR position('customer_role_permissions()' IN definition)=0
  OR position('platform_superadmins' IN definition)=0 THEN
    RAISE EXCEPTION '0013 readback: change validation deviates';
  END IF;
  IF position('now_state IS DISTINCT FROM r.current_state' IN
       pg_get_functiondef('bri.admin_change_recheck(text,bri.admin_change_requests)'::regprocedure))=0
  OR position('customer_lifecycle_actor' IN pg_get_functiondef('bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid)'::regprocedure))=0
  OR position('customer_platform_authority' IN pg_get_functiondef('bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid)'::regprocedure))=0
  OR position('platform_insight_session' IN pg_get_functiondef('bri.read_customer_modules(uuid,uuid,text,text)'::regprocedure))=0
  OR position('customer_admin_actor' IN pg_get_functiondef('bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))=0
  OR position('client_activation' IN pg_get_functiondef('bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))=0
  OR position('platform_superadmins' IN pg_get_functiondef('bri.customer_admin_reader(text,uuid,uuid,text)'::regprocedure))=0
  OR position('tenant.client_admin.appointed' IN pg_get_functiondef('bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)'::regprocedure))=0
  OR position('platform.customer.module_enabled' IN pg_get_functiondef('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure))=0 THEN
    RAISE EXCEPTION '0013 readback: authority or audit reader deviates';
  END IF;
  -- Customer roles carry information permissions only, from the fixed allowlist.
  IF bri.customer_role_permissions() IS DISTINCT FROM
     ARRAY['organisation:read','knowledge:read','knowledge:propose','knowledge:review','knowledge:publish','ai_question:ask'] THEN
    RAISE EXCEPTION '0013 readback: customer role permission allowlist deviates';
  END IF;
  -- Tenant-isolated tables: forced row-level security, no PUBLIC access, API roles limited to their grants.
  FOREACH t IN ARRAY ARRAY['customer_modules','library_records','library_versions','library_events','admin_change_requests',
                           'admin_change_batches','customer_setup_mode'] LOOP
    IF NOT EXISTS (SELECT FROM pg_class c WHERE c.oid = ('bri.' || t)::regclass AND c.relrowsecurity AND c.relforcerowsecurity
                   AND pg_get_userbyid(c.relowner) = 'bri_migrator')
    OR has_table_privilege('public', 'bri.' || t, 'SELECT') OR has_table_privilege('bri_app', 'bri.' || t, 'DELETE')
    OR has_table_privilege('bri_customer_admin_api', 'bri.' || t, 'SELECT') THEN
      RAISE EXCEPTION '0013 readback: table % deviates', t;
    END IF;
  END LOOP;
  IF has_table_privilege('bri_app', 'bri.admin_change_requests', 'SELECT') OR has_table_privilege('bri_app', 'bri.customer_setup_mode', 'SELECT')
  OR has_table_privilege('bri_app', 'bri.customer_modules', 'INSERT') OR has_table_privilege('bri_app', 'bri.customer_modules', 'UPDATE')
  OR has_table_privilege('bri_app', 'bri.library_versions', 'UPDATE') OR has_table_privilege('bri_app', 'bri.library_events', 'UPDATE')
  OR NOT has_table_privilege('bri_app', 'bri.library_records', 'UPDATE') THEN
    RAISE EXCEPTION '0013 readback: API role table privileges deviate';
  END IF;
  -- Requests: one open request per item, never decided by the requesting account, kept as history, immutable.
  IF NOT EXISTS (SELECT FROM pg_indexes WHERE schemaname='bri' AND indexname='admin_change_one_open'
                 AND indexdef LIKE '%UNIQUE%' AND indexdef LIKE '%pending%approved%')
  OR NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='bri.admin_change_requests'::regclass
                 AND pg_get_constraintdef(oid) LIKE '%reviewed_by <> requested_by%')
  OR EXISTS (SELECT FROM pg_policy WHERE polrelid='bri.admin_change_requests'::regclass AND polcmd IN ('d','*'))
  OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid='bri.admin_change_requests'::regclass AND tgname='admin_change_guard') THEN
    RAISE EXCEPTION '0013 readback: approval request safeguards deviate';
  END IF;
  -- The API role cannot write the organisation structure directly.
  IF (SELECT count(*) FROM pg_policy WHERE polrelid='bri.org_nodes'::regclass AND NOT polpermissive
        AND polname LIKE 'customer_structure_no_direct_%' AND polroles = ARRAY['bri_app'::regrole::oid]) <> 3 THEN
    RAISE EXCEPTION '0013 readback: structure write guard deviates';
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
