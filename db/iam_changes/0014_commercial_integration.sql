-- DB-7: customer service state and the BRS commercial integration (Stage B). Separate extension after 0013. Runs as
-- bri_migrator in one transaction (installer). Requires 0009-0013.
--
-- 1. Customer suspension (bri.customer_service_state). A suspended customer keeps all its data, structure, users,
--    roles, knowledge, audit history and module entitlements, but nobody can use its BRI environment:
--    - its memberships are invisible to the API role (restrictive policy), so no session or request reaches it;
--    - every table isolated by tenant context also refuses it (restrictive policies, defence in depth);
--    - the customer-administration reader, writer and setup actors refuse it;
--    - sessions of people whose only active organisation it is are revoked; people with another organisation keep
--      that one.
--    Reactivation restores access under the existing configuration (a new sign-in with the authenticator).
--    Until the BRS integration is live, the BRI platform administrator suspends and reactivates (TOTP within 60
--    minutes, authority over the customer, a recorded reason).
-- No credentials, tokens, links or message contents are stored anywhere in this package.

DO $$
BEGIN
 IF current_user <> 'bri_migrator'
 OR to_regclass('bri.customer_modules') IS NULL
 OR to_regprocedure('bri.customer_admin_reader(text,uuid,uuid,text)') IS NULL
 OR to_regprocedure('bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)') IS NULL
 OR to_regprocedure('bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamptz)') IS NULL
 OR to_regprocedure('bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)') IS NULL
 OR to_regprocedure('bri.customer_platform_authority(text,uuid)') IS NULL
 OR to_regprocedure('bri.invalidate_security_sessions(uuid,uuid,text,uuid,text)') IS NULL THEN
   RAISE EXCEPTION 'Commercial integration requires 0009-0013 and bri_migrator';
 END IF;
END $$;

-- ---------------------------------------------------------------- 0. audit vocabulary
CREATE FUNCTION bri.commercial_audit_events() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
 SELECT ARRAY['platform.customer.suspended','platform.customer.reactivated','platform.customer.provisioned',
              'platform.customer.linked','platform.customer.entitlements_applied','platform.customer.emergency_revision']
$$;
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 IF old_check NOT LIKE '%platform.customer.suspended%' THEN
  ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
  EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type IN (%s))',
    old_check, (SELECT string_agg(quote_literal(x), ',') FROM unnest(bri.commercial_audit_events()) u(x)));
 END IF;
END $$;
CREATE POLICY commercial_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (NOT event_type = ANY (bri.commercial_audit_events()));
CREATE POLICY commercial_audit ON bri.security_audit_events FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL AND event_type = ANY (bri.commercial_audit_events()));

-- Suspension and reactivation appear in the existing Platform Administration audit history.
DO $$
DECLARE definition text;
BEGIN
 definition := pg_get_functiondef('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure);
 IF position('platform.customer.suspended' IN definition) = 0 THEN
   definition := replace(definition, '''platform.customer.setup_mode_ended''];',
     '''platform.customer.setup_mode_ended'',''platform.customer.suspended'',''platform.customer.reactivated'',''platform.customer.provisioned'',''platform.customer.linked'',''platform.customer.entitlements_applied'',''platform.customer.emergency_revision''];');
   IF position('platform.customer.suspended' IN definition) = 0 THEN
     RAISE EXCEPTION 'Platform audit reader has an unexpected definition';
   END IF;
   EXECUTE definition;  -- CREATE OR REPLACE keeps owner and ACL
 END IF;
END $$;

-- ---------------------------------------------------------------- 1. customer service state
CREATE TABLE bri.customer_service_state (
 tenant_id text PRIMARY KEY REFERENCES bri.tenants(tenant_id),
 status text NOT NULL CHECK (status IN ('active','suspended')),
 reason text NOT NULL CHECK (char_length(reason) BETWEEN 3 AND 500 AND reason !~ '[\x00-\x08\x0b-\x1f\x7f]'),
 changed_by uuid REFERENCES bri.auth_principals(principal_id),
 changed_via text NOT NULL CHECK (changed_via IN ('platform','integration','emergency')),
 changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK ((changed_via = 'integration') = (changed_by IS NULL)));
-- Every change, with its reason (append-only).
CREATE TABLE bri.customer_service_history (
 tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
 changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 status text NOT NULL CHECK (status IN ('active','suspended')),
 reason text NOT NULL,
 changed_by uuid REFERENCES bri.auth_principals(principal_id),
 changed_via text NOT NULL CHECK (changed_via IN ('platform','integration','emergency')),
 operator text CHECK (operator IS NULL OR char_length(operator) <= 200),
 request_id uuid NOT NULL,
 PRIMARY KEY (tenant_id, changed_at));
ALTER TABLE bri.customer_service_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_service_state FORCE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_service_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_service_history FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.customer_service_state, bri.customer_service_history FROM PUBLIC;
-- Written only by the definer functions below; read by them (no direct access for any API role).
CREATE POLICY customer_service_state_owner ON bri.customer_service_state FOR ALL TO bri_migrator
 USING (session_user IN ('bri_customer_admin_api','bri_app','bri_migrator'))
 WITH CHECK (session_user='bri_customer_admin_api');
CREATE POLICY customer_service_history_read ON bri.customer_service_history FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY customer_service_history_append ON bri.customer_service_history FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api');

-- Is the customer suspended? Used by policies of the API role and by the actors. Reveals only this one fact.
CREATE FUNCTION bri.customer_suspended(t text) RETURNS boolean
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS (SELECT FROM bri.customer_service_state s WHERE s.tenant_id=t AND s.status='suspended')
$$;

-- Session start: are all of the caller's own active organisations suspended? (Distinguishes "suspended" from "no
-- access" for the sign-in message; reveals nothing about any other account.)
CREATE FUNCTION bri.own_organisations_suspended() RETURNS boolean
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 WITH mine AS (
  SELECT m.tenant_id FROM bri.auth_identity_links i
  JOIN bri.auth_tenant_memberships m USING(principal_id)
  WHERE session_user='bri_app' AND i.auth_user_id=nullif(current_setting('bri.auth_user_id',true),'')::uuid
    AND i.status='active' AND m.status='active')
 SELECT EXISTS (SELECT FROM mine) AND NOT EXISTS (SELECT FROM mine WHERE NOT bri.customer_suspended(mine.tenant_id))
$$;

-- The API role never sees a suspended customer's memberships: no session, no tenant context, no request.
CREATE POLICY membership_customer_not_suspended ON bri.auth_tenant_memberships AS RESTRICTIVE FOR SELECT TO bri_app
 USING (NOT bri.customer_suspended(tenant_id));

-- Defence in depth: every table isolated by tenant context refuses a suspended customer.
DO $$
DECLARE r record; n integer := 0;
BEGIN
 FOR r IN SELECT DISTINCT p.schemaname, p.tablename FROM pg_policies p
          WHERE p.schemaname='bri' AND p.policyname='tenant_context_isolation' AND 'bri_app' = ANY (p.roles)
 LOOP
   EXECUTE format('CREATE POLICY customer_not_suspended ON %I.%I AS RESTRICTIVE TO bri_app USING (NOT bri.customer_suspended(tenant_id)) '
                  'WITH CHECK (NOT bri.customer_suspended(tenant_id))', r.schemaname, r.tablename);
   n := n + 1;
 END LOOP;
 IF n = 0 THEN RAISE EXCEPTION 'No tenant-isolated tables found'; END IF;
END $$;

-- The customer-administration actors refuse a suspended customer (exact edits; anything unexpected stops here).
DO $$
DECLARE definition text; edited text;
  procs text[] := ARRAY['bri.customer_admin_reader(text,uuid,uuid,text)',
                        'bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)',
                        'bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamptz)'];
  olds text[] := ARRAY[
   '   AND EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t)' || chr(10),
   ' IF actor IS NULL OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN',
   ' IF NOT bri.customer_setup_active(t) OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN RETURN NULL; END IF;'];
  news text[] := ARRAY[
   '   AND EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) AND NOT bri.customer_suspended(t)' || chr(10),
   ' IF actor IS NULL OR bri.customer_suspended(t) OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN',
   ' IF bri.customer_suspended(t) OR NOT bri.customer_setup_active(t) OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN RETURN NULL; END IF;'];
BEGIN
 FOR i IN 1..3 LOOP
   definition := pg_get_functiondef(procs[i]::regprocedure);
   IF (length(definition) - length(replace(definition, olds[i], ''))) / length(olds[i]) <> 1 THEN
     RAISE EXCEPTION 'Unexpected definition of %', procs[i];
   END IF;
   edited := replace(definition, olds[i], news[i]);
   EXECUTE edited;  -- CREATE OR REPLACE keeps owner and ACL
 END LOOP;
END $$;

-- Platform suspension and reactivation (interim, and the emergency path after the integration is live).
CREATE FUNCTION bri.set_customer_service_state(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 suspend boolean, why text, correlation uuid) RETURNS TABLE(status text, changed_at timestamptz, sessions_ended integer)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; previous text; target text; ended integer := 0; p uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR t IS NULL OR suspend IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Customer service change denied' USING ERRCODE='42501';
 END IF;
 why := btrim(coalesce(why, ''));
 IF char_length(why) < 3 OR char_length(why) > 500 OR why ~ '[\x00-\x08\x0b-\x1f\x7f]' THEN
   RAISE EXCEPTION 'Give a reason of 3 to 500 characters.' USING ERRCODE='22023';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT bri.customer_platform_authority(t,actor) THEN
   RAISE EXCEPTION 'Customer service change denied' USING ERRCODE='42501';
 END IF;
 target := CASE WHEN suspend THEN 'suspended' ELSE 'active' END;
 SELECT s.status INTO previous FROM bri.customer_service_state s WHERE s.tenant_id=t FOR UPDATE;
 IF coalesce(previous,'active') = target THEN
   RAISE EXCEPTION '%', CASE WHEN suspend THEN 'This customer is already suspended.' ELSE 'This customer is not suspended.' END
     USING ERRCODE='55000';
 END IF;
 INSERT INTO bri.customer_service_state AS s(tenant_id,status,reason,changed_by,changed_via)
 VALUES (t,target,why,actor,'platform')
 ON CONFLICT (tenant_id) DO UPDATE SET status=excluded.status, reason=excluded.reason, changed_by=excluded.changed_by,
   changed_via=excluded.changed_via, changed_at=clock_timestamp();
 INSERT INTO bri.customer_service_history(tenant_id,status,reason,changed_by,changed_via,request_id)
 VALUES (t,target,why,actor,'platform',correlation);
 IF suspend THEN
   -- End the sessions of people whose only active organisation this is. Others keep their other organisations;
   -- this one disappears from their next request.
   FOR p IN SELECT m.principal_id FROM bri.auth_tenant_memberships m
            WHERE m.tenant_id=t AND m.status='active'
              AND NOT EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=m.principal_id AND g.status='active')
              AND NOT EXISTS (SELECT FROM bri.auth_tenant_memberships o WHERE o.principal_id=m.principal_id AND o.status='active'
                              AND o.tenant_id<>t AND NOT bri.customer_suspended(o.tenant_id))
   LOOP
     PERFORM bri.invalidate_security_sessions(p, actor, 'membership', correlation, t);  -- organisation access withdrawn
     ended := ended + 1;
   END LOOP;
 END IF;
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,NULL,CASE WHEN suspend THEN 'platform.customer.suspended' ELSE 'platform.customer.reactivated' END,'success',correlation);
 RETURN QUERY SELECT s.status, s.changed_at, ended FROM bri.customer_service_state s WHERE s.tenant_id=t;
END $$;

-- Platform view: status, when, why and how, plus the recent history (platform administrators; no customer data).
CREATE FUNCTION bri.read_customer_service_state(uid uuid, sid uuid, issuer text, t text)
 RETURNS TABLE(status text, reason text, changed_at timestamptz, changed_via text, history jsonb)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF NOT bri.platform_insight_session(uid,sid,issuer) OR NOT EXISTS (SELECT FROM bri.tenants x WHERE x.tenant_id=t) THEN
   RAISE EXCEPTION 'Customer service state unavailable' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT coalesce(s.status,'active'), s.reason, s.changed_at, s.changed_via,
   coalesce((SELECT jsonb_agg(jsonb_build_object('status',h.status,'reason',h.reason,'at',h.changed_at,'via',h.changed_via)
                              ORDER BY h.changed_at DESC)
             FROM (SELECT * FROM bri.customer_service_history h WHERE h.tenant_id=t ORDER BY h.changed_at DESC LIMIT 20) h), '[]'::jsonb)
   FROM (SELECT 1) one LEFT JOIN bri.customer_service_state s ON s.tenant_id=t;
END $$;

-- Directory: the lifecycle status of every customer (platform administrators).
CREATE FUNCTION bri.read_customer_service_states(uid uuid, sid uuid, issuer text)
 RETURNS TABLE(tenant_id text, status text, changed_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF NOT bri.platform_insight_session(uid,sid,issuer) THEN
   RAISE EXCEPTION 'Customer service state unavailable' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT x.tenant_id, coalesce(s.status,'active'), s.changed_at
   FROM bri.tenants x LEFT JOIN bri.customer_service_state s USING(tenant_id) ORDER BY x.tenant_id;
END $$;

-- ---------------------------------------------------------------- grants
REVOKE ALL ON FUNCTION bri.commercial_audit_events(), bri.customer_suspended(text), bri.own_organisations_suspended(),
  bri.set_customer_service_state(text,uuid,uuid,text,timestamptz,boolean,text,uuid),
  bri.read_customer_service_state(uuid,uuid,text,text), bri.read_customer_service_states(uuid,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bri.commercial_audit_events() TO bri_app, bri_customer_admin_api;
GRANT EXECUTE ON FUNCTION bri.customer_suspended(text) TO bri_app, bri_customer_admin_api;
GRANT EXECUTE ON FUNCTION bri.own_organisations_suspended() TO bri_app;
GRANT EXECUTE ON FUNCTION bri.set_customer_service_state(text,uuid,uuid,text,timestamptz,boolean,text,uuid),
  bri.read_customer_service_state(uuid,uuid,text,text), bri.read_customer_service_states(uuid,uuid,text) TO bri_customer_admin_api;
