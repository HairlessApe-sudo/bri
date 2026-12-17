-- DB-6: customer workspace foundation (Release 4). Separate extension after 0012. Runs as bri_migrator in one
-- transaction (installer). Requires 0009-0012.
--
-- 1. Platform-controlled customer modules (bri.customer_modules). BRS enables or disables optional modules
--    ('knowledge', 'ai') per customer. No row = disabled, so new and existing customers start with optional modules
--    off. Written only by bri.set_customer_module (platform administrator with authority over the customer and a
--    TOTP verification within 60 minutes); read by the customer's own API sessions (tenant-isolated) and by
--    platform administrators. A module setting grants nobody access to anything: it only switches a module on for
--    the customer's own users, whose access still comes from their own roles.
-- 2. Customer administrator authority with dual administrator approval. An active, confirmed administrator of an
--    activated customer (membership type 'admin', TOTP within 15 minutes: bri.customer_admin_actor) REQUESTS
--    administrative changes; a second eligible administrator account (bri.governance_eligible, never the requesting
--    account) APPROVES or rejects them. Covered: users (adding, new sign-in details, restoring), administrators
--    (appointing, removing, restoring), information roles ('cr-' prefix, allowlisted permissions only) and their
--    assignments to organisation units, and the organisation structure. A pending request changes nothing; on
--    approval the database re-checks the requester's authority, the change itself, the minimum of two eligible
--    administrator accounts and whether the configuration changed since the request, then applies it once. An
--    administrator may request changes to their own account and roles. Emergency suspension stays immediate (users:
--    bri.suspend_customer_member; administrators: bri.suspend_customer_administrator, 0008) even below the minimum;
--    restoration is a request, or the existing platform recovery (0008). Administrative authority itself is not a
--    permission and gives no access to knowledge, documents or AI.
-- 3. Knowledge library (bri.library_records / library_versions / library_events): tenant-isolated tables written
--    by the API role (bri_app) inside the customer's guarded context; the API authorises every action against the
--    caller's scoped permissions. Versions and events are append-only.
-- 4. Audit: tenant.* and platform.customer.module_* events, written only through these functions; a customer
--    administrator reads the customer's own administrative history.
-- No credentials, tokens, links or message contents are stored anywhere in this package.

DO $$
BEGIN
 IF current_user <> 'bri_migrator'
 OR to_regprocedure('bri.customer_admin_actor(text,uuid,uuid,text,timestamptz)') IS NULL
 OR to_regprocedure('bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)') IS NULL
 OR to_regprocedure('bri.platform_insight_session(uuid,uuid,text)') IS NULL
 OR to_regprocedure('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)') IS NULL
 OR to_regprocedure('bri.lock_user_provisioning_governance()') IS NULL
 OR to_regprocedure('bri_iam_owner.customer_account_states(uuid[])') IS NULL
 OR to_regprocedure('bri_iam_owner.customer_accounts_by_mailbox(text[])') IS NULL THEN
   RAISE EXCEPTION 'Customer workspace foundation requires 0009-0012 and bri_migrator';
 END IF;
END $$;

-- ---------------------------------------------------------------- audit vocabulary
CREATE FUNCTION bri.workspace_audit_events() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
 SELECT ARRAY['platform.customer.module_enabled','platform.customer.module_disabled','tenant.member.added','tenant.member.suspended','tenant.member.restored','tenant.member.credentials_issued','tenant.role.saved','tenant.role.deleted','tenant.role.assigned','tenant.role.unassigned','tenant.change.requested','tenant.change.approved','tenant.change.rejected','tenant.change.withdrawn','tenant.change.completed','tenant.change.failed','tenant.structure.changed','tenant.client_admin.appointed','tenant.client_admin.removed','tenant.client_admin.restored','tenant.change.setup_applied','platform.customer.setup_mode_enabled','platform.customer.setup_mode_ended','tenant.setup_mode.ended']
$$;
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 IF old_check NOT LIKE '%tenant.change.requested%' THEN
  ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
  EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type IN (%s))',
    old_check, (SELECT string_agg(quote_literal(x), ',') FROM unnest(bri.workspace_audit_events()) u(x)));
 END IF;
END $$;
CREATE POLICY workspace_foundation_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (NOT event_type = ANY (bri.workspace_audit_events()));
CREATE POLICY workspace_foundation_audit ON bri.security_audit_events FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL AND event_type = ANY (bri.workspace_audit_events()));
CREATE POLICY workspace_foundation_audit_read ON bri.security_audit_events FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL);

-- Module changes appear in the existing Platform Administration audit history.
DO $$
DECLARE definition text;
BEGIN
 definition := pg_get_functiondef('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure);
 IF position('platform.customer.module_enabled' IN definition) = 0 THEN
   definition := replace(definition, '''platform.client_admin.onboarding_sent''];',
     '''platform.client_admin.onboarding_sent'',''platform.customer.module_enabled'',''platform.customer.module_disabled'',''platform.customer.setup_mode_enabled'',''platform.customer.setup_mode_ended''];');
   IF position('platform.customer.module_enabled' IN definition) = 0 THEN
     RAISE EXCEPTION 'Platform audit reader has an unexpected definition';
   END IF;
   EXECUTE definition;  -- CREATE OR REPLACE keeps owner and ACL
 END IF;
END $$;

-- ---------------------------------------------------------------- 1. customer modules
CREATE TABLE bri.customer_modules (
 tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
 module text NOT NULL CHECK (module IN ('knowledge','ai')),
 enabled boolean NOT NULL,
 changed_by uuid NOT NULL REFERENCES bri.auth_principals(principal_id),
 changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id, module));
ALTER TABLE bri.customer_modules ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_modules FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.customer_modules FROM PUBLIC;
GRANT SELECT ON bri.customer_modules TO bri_app;
CREATE POLICY customer_modules_tenant_read ON bri.customer_modules FOR SELECT TO bri_app
 USING (tenant_id = NULLIF(current_setting('bri.tenant_id', true), ''));
CREATE POLICY customer_modules_platform ON bri.customer_modules FOR ALL TO bri_migrator
 USING (session_user='bri_customer_admin_api') WITH CHECK (session_user='bri_customer_admin_api');

CREATE FUNCTION bri.set_customer_module(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 module_name text, turn_on boolean, correlation uuid) RETURNS TABLE(module text, enabled boolean, changed_at timestamptz)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; previous boolean;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR t IS NULL OR module_name IS NULL OR module_name NOT IN ('knowledge','ai')
 OR turn_on IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Customer module change denied' USING ERRCODE='42501';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT bri.customer_platform_authority(t,actor) THEN
   RAISE EXCEPTION 'Customer module change denied' USING ERRCODE='42501';
 END IF;
 SELECT m.enabled INTO previous FROM bri.customer_modules m WHERE m.tenant_id=t AND m.module=module_name FOR UPDATE;
 IF coalesce(previous,false) IS DISTINCT FROM turn_on THEN
   INSERT INTO bri.customer_modules AS m(tenant_id,module,enabled,changed_by)
   VALUES (t,module_name,turn_on,actor)
   ON CONFLICT (tenant_id,module) DO UPDATE SET enabled=excluded.enabled, changed_by=excluded.changed_by, changed_at=clock_timestamp();
   INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
   VALUES (t,actor,NULL,CASE WHEN turn_on THEN 'platform.customer.module_enabled' ELSE 'platform.customer.module_disabled' END,
           'success',correlation);
 END IF;
 RETURN QUERY SELECT m.module, m.enabled, m.changed_at FROM bri.customer_modules m WHERE m.tenant_id=t AND m.module=module_name
   UNION ALL SELECT module_name, false, NULL::timestamptz
   WHERE NOT EXISTS (SELECT FROM bri.customer_modules m WHERE m.tenant_id=t AND m.module=module_name);
END $$;

CREATE FUNCTION bri.read_customer_modules(uid uuid, sid uuid, issuer text, t text)
 RETURNS TABLE(module text, enabled boolean, changed_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF NOT bri.platform_insight_session(uid,sid,issuer) OR NOT EXISTS (SELECT FROM bri.tenants x WHERE x.tenant_id=t) THEN
   RAISE EXCEPTION 'Customer modules unavailable' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT x.module, coalesce(m.enabled,false), m.changed_at
   FROM unnest(ARRAY['knowledge','ai']) x(module)
   LEFT JOIN bri.customer_modules m ON m.tenant_id=t AND m.module=x.module ORDER BY x.module DESC;
END $$;

-- ---------------------------------------------------------------- 2. customer administrator authority
-- Reader: an active administrator of an activated customer with a current BRI session (no TOTP freshness).
CREATE FUNCTION bri.customer_admin_reader(t text, uid uuid, sid uuid, issuer text) RETURNS uuid
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT i.principal_id FROM bri.auth_identity_links i
 JOIN bri.auth_principals p USING(principal_id)
 JOIN bri.auth_tenant_memberships m USING(principal_id)
 JOIN bri.auth_sessions s USING(auth_user_id,principal_id)
 WHERE session_user='bri_customer_admin_api' AND i.auth_user_id=uid AND s.session_id=sid AND i.status='active'
   AND i.provider_type='native' AND i.auth_issuer=issuer AND i.auth_subject=uid::text
   AND p.status='active' AND p.deletion_requested_at IS NULL
   AND m.tenant_id=t AND m.membership_type='admin' AND m.status='active'
   AND EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t)
   AND NOT EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=p.principal_id)
   AND s.revoked_at IS NULL AND s.started_at<=clock_timestamp()
   AND clock_timestamp()<least(s.expires_at,s.started_at+interval '8 hours')
 LIMIT 1
$$;

-- Writer: the same, plus a TOTP verification within 15 minutes (existing 0008 actor) and an active customer.
CREATE FUNCTION bri.customer_admin_writer(t text, uid uuid, sid uuid, issuer text, totp timestamptz, correlation uuid)
 RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR t IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 actor := bri.customer_admin_actor(t, uid, sid, issuer, totp);
 IF actor IS NULL OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 RETURN actor;
END $$;

CREATE FUNCTION bri.customer_role_permissions() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
 SELECT ARRAY['organisation:read','knowledge:read','knowledge:propose','knowledge:review','knowledge:publish','ai_question:ask']
$$;

-- Eligible administrator accounts (0007 persistent eligibility): distinct accounts, not necessarily distinct people.
CREATE FUNCTION bri.customer_eligible_admins(t text) RETURNS bigint
 LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT count(*) FROM bri.governance_eligible e WHERE e.tenant_id=t
$$;

-- Table policies for the definer functions below (bri_migrator, reached only through the customer administration
-- API role). Information roles carry the 'cr-' prefix and allowlisted permissions only.
CREATE POLICY customer_roles_admin ON bri.app_roles FOR ALL TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND role_id LIKE 'cr-%')
 WITH CHECK (session_user='bri_customer_admin_api' AND role_id LIKE 'cr-%');
CREATE POLICY customer_role_permissions_admin ON bri.role_permissions FOR ALL TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND role_id LIKE 'cr-%')
 WITH CHECK (session_user='bri_customer_admin_api' AND role_id LIKE 'cr-%'
   AND permission = ANY (bri.customer_role_permissions()));
CREATE POLICY customer_role_assignments_admin ON bri.auth_role_assignments FOR ALL TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND role_id LIKE 'cr-%')
 WITH CHECK (session_user='bri_customer_admin_api' AND role_id LIKE 'cr-%');
CREATE POLICY customer_member_principal ON bri.auth_principals FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='active' AND deletion_requested_at IS NULL);
CREATE POLICY customer_member_principal_read ON bri.auth_principals FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY customer_admin_principal_restore ON bri.auth_principals FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND status='suspended')
 WITH CHECK (session_user='bri_customer_admin_api' AND status='active');
CREATE POLICY customer_member_identity ON bri.auth_identity_links FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='active' AND provider_type='native' AND auth_subject=auth_user_id::text);
CREATE POLICY customer_member_membership ON bri.auth_tenant_memberships FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND membership_type='user' AND status='active' AND NOT emergency_admin);
CREATE POLICY customer_membership_change ON bri.auth_tenant_memberships FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND membership_type IN ('user','admin') AND NOT emergency_admin)
 WITH CHECK (session_user='bri_customer_admin_api' AND membership_type IN ('user','admin')
   AND status IN ('pending','active','suspended') AND NOT emergency_admin);
-- The organisation structure is changed only through approved requests: the API role (bri_app) keeps reading it but
-- can no longer write it.
CREATE POLICY customer_structure_admin ON bri.org_nodes FOR ALL TO bri_migrator
 USING (session_user='bri_customer_admin_api') WITH CHECK (session_user='bri_customer_admin_api');
CREATE POLICY customer_structure_no_direct_insert ON bri.org_nodes AS RESTRICTIVE FOR INSERT TO bri_app WITH CHECK (false);
CREATE POLICY customer_structure_no_direct_update ON bri.org_nodes AS RESTRICTIVE FOR UPDATE TO bri_app USING (false);
CREATE POLICY customer_structure_no_direct_delete ON bri.org_nodes AS RESTRICTIVE FOR DELETE TO bri_app USING (false);

-- An administrator appointed by the organisation confirms through the existing self-confirmation (0006/0011),
-- exactly like an administrator prepared by Black Raven Studios.
DO $$
DECLARE definition text;
BEGIN
 definition := pg_get_functiondef('bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)'::regprocedure);
 IF position('tenant.client_admin.appointed' IN definition) = 0 THEN
   definition := replace(definition, $old$a.event_type='platform.client_admin.prepared' AND a.outcome='success'$old$,
     $new$a.event_type IN ('platform.client_admin.prepared','tenant.client_admin.appointed') AND a.outcome='success'$new$);
   IF position('tenant.client_admin.appointed' IN definition) = 0 THEN
     RAISE EXCEPTION 'Administrator confirmation has an unexpected definition';
   END IF;
   EXECUTE definition;  -- CREATE OR REPLACE keeps owner and ACL
 END IF;
END $$;

-- ------------------------------------------------ 2a. dual administrator approval of administrative changes
-- Every administrative change of a customer (users, administrators, roles, assignments, structure, restoration) is
-- first a request. It changes nothing until a second eligible administrator account approves it; the database
-- then re-checks everything and applies it in the same transaction (or, for provider-backed account changes,
-- in a completion step by the approving administrator within 10 minutes). Emergency suspension is not a request.
CREATE TABLE bri.admin_change_requests (
 tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
 request_id uuid NOT NULL DEFAULT gen_random_uuid(),
 change_kind text NOT NULL CHECK (change_kind IN ('role.save','role.delete','role.assign','role.unassign',
   'member.add','member.credentials','member.restore','admin.appoint','admin.remove','admin.restore',
   'structure.create','structure.update','structure.delete')),
 subject_principal_id uuid REFERENCES bri.auth_principals(principal_id),
 target text NOT NULL CHECK (char_length(target) BETWEEN 1 AND 300),
 conflict_key text NOT NULL CHECK (char_length(conflict_key) BETWEEN 1 AND 500),
 proposed jsonb NOT NULL CHECK (jsonb_typeof(proposed)='object'),
 current_state jsonb NOT NULL CHECK (jsonb_typeof(current_state)='object'),
 requested_by uuid NOT NULL REFERENCES bri.auth_principals(principal_id),
 requested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL,
 status text NOT NULL DEFAULT 'pending'
   CHECK (status IN ('draft','pending','approved','rejected','withdrawn','expired','completed','failed')),
 batch_id uuid,
 depends_on uuid[] NOT NULL DEFAULT '{}',
 submitted_at timestamptz,
 approval_waived boolean NOT NULL DEFAULT false,      -- applied without a second approval in Organisation Setup Mode
 reviewed_by uuid REFERENCES bri.auth_principals(principal_id),
 decided_at timestamptz,
 rejection_reason text CHECK (rejection_reason IS NULL OR char_length(rejection_reason) BETWEEN 1 AND 500),
 outcome text CHECK (outcome IS NULL OR char_length(outcome) BETWEEN 1 AND 300),
 completed_at timestamptz,
 delivered_at timestamptz,
 PRIMARY KEY (tenant_id, request_id),
 CHECK (expires_at = requested_at + interval '7 days'),
 CHECK (reviewed_by IS NULL OR reviewed_by <> requested_by),          -- never approved by the requesting account
 CHECK (status NOT IN ('approved','rejected','completed') OR (reviewed_by IS NOT NULL AND decided_at IS NOT NULL)
        OR (approval_waived AND status IN ('approved','completed'))),
 CHECK (NOT approval_waived OR (reviewed_by IS NULL AND batch_id IS NULL)),
 CHECK ((status = 'draft') <= (batch_id IS NOT NULL AND submitted_at IS NULL)),
 CHECK (cardinality(depends_on) = 0 OR batch_id IS NOT NULL),
 CHECK ((status = 'rejected') = (rejection_reason IS NOT NULL)),
 CHECK (status NOT IN ('completed','failed','expired','withdrawn') OR completed_at IS NOT NULL),
 CHECK (delivered_at IS NULL OR status = 'completed'));
-- One open request per item: conflicting concurrent requests are refused.
CREATE UNIQUE INDEX admin_change_one_open ON bri.admin_change_requests(tenant_id, conflict_key) WHERE status IN ('draft','pending','approved');
CREATE INDEX admin_change_batch ON bri.admin_change_requests(tenant_id, batch_id) WHERE batch_id IS NOT NULL;
CREATE INDEX admin_change_status ON bri.admin_change_requests(tenant_id, status, requested_at);
ALTER TABLE bri.admin_change_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.admin_change_requests FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.admin_change_requests FROM PUBLIC;
CREATE POLICY admin_change_read ON bri.admin_change_requests FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY admin_change_insert ON bri.admin_change_requests FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status IN ('draft','pending','approved','completed') AND reviewed_by IS NULL
   AND (status = 'pending' OR (status = 'draft') = (batch_id IS NOT NULL)) AND (status IN ('draft','pending') OR approval_waived));
CREATE POLICY admin_change_update ON bri.admin_change_requests FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api') WITH CHECK (session_user='bri_customer_admin_api');
-- No DELETE policy: requests are kept as history.

-- A request's content never changes; only its decision moves forward, once.
CREATE FUNCTION bri.guard_admin_change() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF (NEW.tenant_id,NEW.request_id,NEW.change_kind,NEW.target,NEW.conflict_key,NEW.proposed,NEW.current_state,
     NEW.requested_by,NEW.requested_at,NEW.expires_at,NEW.batch_id,NEW.depends_on,NEW.approval_waived) IS DISTINCT FROM
    (OLD.tenant_id,OLD.request_id,OLD.change_kind,OLD.target,OLD.conflict_key,OLD.proposed,OLD.current_state,
     OLD.requested_by,OLD.requested_at,OLD.expires_at,OLD.batch_id,OLD.depends_on,OLD.approval_waived)
 OR (NEW.subject_principal_id IS DISTINCT FROM OLD.subject_principal_id
     AND NOT (OLD.subject_principal_id IS NULL AND OLD.change_kind='member.add' AND OLD.status='approved' AND NEW.status='completed'))
 OR (NEW.submitted_at IS DISTINCT FROM OLD.submitted_at AND NOT (OLD.status='draft' AND NEW.status='pending' AND NEW.submitted_at IS NOT NULL))
 OR NOT ((OLD.status='draft' AND NEW.status IN ('pending','withdrawn','expired'))
      OR (OLD.status='pending' AND NEW.status IN ('approved','rejected','withdrawn','expired','completed','failed'))
      OR (OLD.status='approved' AND NEW.status IN ('completed','failed'))
      OR (OLD.status='completed' AND NEW.status='completed' AND OLD.delivered_at IS NULL AND NEW.delivered_at IS NOT NULL
          AND (NEW.reviewed_by,NEW.decided_at,NEW.outcome,NEW.completed_at) IS NOT DISTINCT FROM
              (OLD.reviewed_by,OLD.decided_at,OLD.outcome,OLD.completed_at)))
 OR (OLD.reviewed_by IS NOT NULL AND NEW.reviewed_by IS DISTINCT FROM OLD.reviewed_by) THEN
   RAISE EXCEPTION 'administrative change requests are immutable once decided' USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER admin_change_guard BEFORE UPDATE ON bri.admin_change_requests FOR EACH ROW EXECUTE FUNCTION bri.guard_admin_change();

CREATE FUNCTION bri.customer_role_state(t text, role text) RETURNS jsonb
 LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT jsonb_build_object('name', r.display_name, 'permissions',
   coalesce((SELECT jsonb_agg(p.permission ORDER BY p.permission) FROM bri.role_permissions p
             WHERE p.tenant_id=t AND p.role_id=r.role_id), '[]'::jsonb))
 FROM bri.app_roles r WHERE r.tenant_id=t AND r.role_id=role AND role LIKE 'cr-%'
$$;

CREATE FUNCTION bri.customer_unit_state(t text, node text) RETURNS jsonb
 LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT jsonb_build_object('name', n.display_name, 'node_type', n.node_type, 'parent_node_id', n.parent_node_id)
 FROM bri.org_nodes n WHERE n.tenant_id=t AND n.node_id=node
$$;

-- Validates a change against the organisation as it is now and returns the current configuration it depends on.
-- Called when the change is requested and again when it is executed: a different result means the request is stale.
-- The minimum of two eligible administrator accounts is checked here, so it applies at both moments.
-- planned: objects that earlier changes of the same draft batch create ('role:<id>' / 'unit:<id>' -> their proposed
-- configuration). A dependent change is validated against them and then executed after them (bri.decide_admin_changes).
CREATE FUNCTION bri.admin_change_state(t text, kind text, subject uuid, target text, proposed jsonb, planned jsonb DEFAULT NULL)
 RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE mtype text; mstatus text; role_state jsonb; unit_state jsonb; perms text[]; label text; account uuid;
 in_setup boolean; eligible boolean; assigned boolean; unit text; parent text;
BEGIN
 IF subject IS NOT NULL THEN
   SELECT m.membership_type, m.status INTO mtype, mstatus FROM bri.auth_tenant_memberships m
   WHERE m.tenant_id=t AND m.principal_id=subject AND NOT m.emergency_admin
     AND NOT EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=subject);
   IF mtype IS NULL OR mtype NOT IN ('user','admin') THEN
     RAISE EXCEPTION 'That person is not part of this organisation.' USING ERRCODE='22023';
   END IF;
 END IF;
 IF kind IN ('role.save','role.delete','role.assign','role.unassign') THEN
   IF target IS NULL OR target !~ '^cr-[a-z0-9][a-z0-9-]{1,40}$' THEN
     RAISE EXCEPTION 'The role is not valid.' USING ERRCODE='22023';
   END IF;
   role_state := bri.customer_role_state(t, target);
   IF role_state IS NULL AND kind IN ('role.assign','role.unassign') THEN role_state := planned->('role:'||target); END IF;
 END IF;
 CASE kind
 WHEN 'role.save' THEN
   label := proposed->>'name';
   IF jsonb_typeof(proposed->'permissions') IS DISTINCT FROM 'array' OR label IS NULL OR label <> btrim(label)
   OR char_length(label) NOT BETWEEN 1 AND 80 OR label ~ '[[:cntrl:]]' THEN
     RAISE EXCEPTION 'Give the role a name and choose its permissions.' USING ERRCODE='22023';
   END IF;
   SELECT array_agg(x ORDER BY x) INTO perms FROM jsonb_array_elements_text(proposed->'permissions') p(x);
   perms := coalesce(perms, '{}');
   IF cardinality(perms) > 10 OR cardinality(perms) <> (SELECT count(DISTINCT x) FROM unnest(perms) u(x))
   OR NOT perms <@ bri.customer_role_permissions()
   OR proposed - 'name' - 'permissions' <> '{}'::jsonb
   OR proposed->'permissions' <> to_jsonb(perms) THEN
     -- Administrative or platform permissions can never be put in a customer role.
     RAISE EXCEPTION 'A role can only contain the listed information permissions.' USING ERRCODE='22023';
   END IF;
   IF role_state = proposed THEN RAISE EXCEPTION 'Nothing would change.' USING ERRCODE='22023'; END IF;
   RETURN jsonb_build_object('role', role_state);
 WHEN 'role.delete' THEN
   IF role_state IS NULL THEN RAISE EXCEPTION 'The role no longer exists.' USING ERRCODE='P0002'; END IF;
   IF EXISTS (SELECT FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.role_id=target AND a.status='active') THEN
     RAISE EXCEPTION 'This role is still assigned. Remove it from everyone first.' USING ERRCODE='55006';
   END IF;
   RETURN jsonb_build_object('role', role_state);
 WHEN 'role.assign', 'role.unassign' THEN
   unit := proposed->>'scope_node_id';
   IF subject IS NULL OR mstatus IS DISTINCT FROM 'active' OR role_state IS NULL OR unit IS NULL
   OR proposed - 'scope_node_id' <> '{}'::jsonb THEN
     RAISE EXCEPTION 'The person, role or unit is not available.' USING ERRCODE='22023';
   END IF;
   unit_state := coalesce(bri.customer_unit_state(t, unit), planned->('unit:'||unit));
   IF unit_state IS NULL THEN RAISE EXCEPTION 'The unit no longer exists.' USING ERRCODE='22023'; END IF;
   assigned := EXISTS (SELECT FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.principal_id=subject
                       AND a.role_id=target AND a.scope_node_id=unit AND a.status='active');
   IF assigned = (kind='role.assign') THEN RAISE EXCEPTION 'Nothing would change.' USING ERRCODE='22023'; END IF;
   RETURN jsonb_build_object('assigned', assigned, 'role', role_state, 'unit', unit_state->>'name', 'membership', mtype);
 WHEN 'member.add' THEN
   IF subject IS NOT NULL OR target <> lower(btrim(target)) OR target !~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'
   OR length(target) > 254 OR proposed->>'email' IS DISTINCT FROM target
   OR proposed->>'method' IS NULL OR proposed->>'method' NOT IN ('invitation','temporary_password')
   OR coalesce(char_length(proposed->>'first_name'),0) NOT BETWEEN 1 AND 80
   OR coalesce(char_length(proposed->>'last_name'),0) NOT BETWEEN 1 AND 80
   OR (proposed->>'first_name') ~ '[[:cntrl:]]' OR (proposed->>'last_name') ~ '[[:cntrl:]]'
   OR proposed - 'email' - 'first_name' - 'last_name' - 'method' <> '{}'::jsonb THEN
     RAISE EXCEPTION 'Enter the user''s name, email address and how they receive access.' USING ERRCODE='22023';
   END IF;
   SELECT a.auth_user_id INTO account FROM bri_iam_owner.customer_accounts_by_mailbox(ARRAY[target]) a;
   IF account IS NOT NULL AND EXISTS (SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id=account) THEN
     RAISE EXCEPTION 'This email address already has a BRI account.' USING ERRCODE='23505';
   END IF;
   -- Whether a sign-in account already exists at the provider does not matter (an unbound one is reused);
   -- the change depends only on the address not being in use in BRI.
   RETURN jsonb_build_object('account', 'not in BRI');
 WHEN 'member.credentials' THEN
   IF mtype IS DISTINCT FROM 'user' OR mstatus IS DISTINCT FROM 'active' OR proposed->>'method' IS NULL
   OR proposed->>'method' NOT IN ('invitation','temporary_password') OR proposed - 'method' <> '{}'::jsonb THEN
     RAISE EXCEPTION 'New sign-in details can only be issued to an active user.' USING ERRCODE='22023';
   END IF;
   SELECT s.password_change_required INTO in_setup FROM bri.auth_identity_links i
     CROSS JOIN LATERAL bri_iam_owner.customer_account_states(ARRAY[i.auth_user_id]) s
   WHERE i.principal_id=subject AND i.status='active' AND i.provider_type='native';
   IF in_setup IS NOT TRUE THEN
     RAISE EXCEPTION 'Only possible while the user has not yet chosen their own password.' USING ERRCODE='55000';
   END IF;
   RETURN jsonb_build_object('setup', 'not completed');
 WHEN 'member.restore' THEN
   IF mtype IS DISTINCT FROM 'user' OR mstatus IS DISTINCT FROM 'suspended' OR proposed <> '{}'::jsonb THEN
     RAISE EXCEPTION 'Only a suspended user can be restored.' USING ERRCODE='55000';
   END IF;
   RETURN jsonb_build_object('status', 'suspended');
 WHEN 'admin.appoint' THEN
   IF mtype IS DISTINCT FROM 'user' OR mstatus IS DISTINCT FROM 'active' OR proposed <> '{}'::jsonb THEN
     RAISE EXCEPTION 'Only an active user can be appointed as administrator.' USING ERRCODE='55000';
   END IF;
   RETURN jsonb_build_object('role', 'user', 'status', 'active');
 WHEN 'admin.remove' THEN
   IF mtype IS DISTINCT FROM 'admin' OR mstatus NOT IN ('pending','active') OR proposed <> '{}'::jsonb THEN
     RAISE EXCEPTION 'That person is not an active administrator.' USING ERRCODE='55000';
   END IF;
   eligible := EXISTS (SELECT FROM bri.governance_eligible e WHERE e.tenant_id=t AND e.principal_id=subject);
   IF eligible AND bri.customer_eligible_admins(t) - 1 < 2 THEN
     RAISE EXCEPTION 'At least two eligible administrator accounts must remain. Appoint and confirm another administrator first.'
       USING ERRCODE='55000';
   END IF;
   RETURN jsonb_build_object('role', 'administrator', 'status', mstatus, 'eligible', eligible);
 WHEN 'admin.restore' THEN
   IF mtype IS DISTINCT FROM 'admin' OR mstatus IS DISTINCT FROM 'suspended' OR proposed <> '{}'::jsonb THEN
     RAISE EXCEPTION 'Only a suspended administrator can be restored.' USING ERRCODE='55000';
   END IF;
   RETURN jsonb_build_object('role', 'administrator', 'status', 'suspended');
 WHEN 'structure.create' THEN
   parent := proposed->>'parent_node_id';
   label := proposed->>'name';
   IF target !~ '^unit-[0-9a-f]{12}$' OR bri.customer_unit_state(t, target) IS NOT NULL
   OR label IS NULL OR label <> btrim(label) OR char_length(label) NOT BETWEEN 1 AND 120 OR label ~ '[[:cntrl:]]'
   OR proposed->>'node_type' IS NULL OR proposed->>'node_type' NOT IN ('department','team','unit')
   OR proposed - 'name' - 'node_type' - 'parent_node_id' <> '{}'::jsonb THEN
     RAISE EXCEPTION 'Give the unit a name and type.' USING ERRCODE='22023';
   END IF;
   unit_state := coalesce(bri.customer_unit_state(t, parent), planned->('unit:'||parent));
   IF parent IS NULL OR unit_state IS NULL THEN RAISE EXCEPTION 'The parent unit no longer exists.' USING ERRCODE='22023'; END IF;
   RETURN jsonb_build_object('parent', unit_state);
 WHEN 'structure.update' THEN
   unit_state := bri.customer_unit_state(t, target);
   parent := proposed->>'parent_node_id';
   label := proposed->>'name';
   IF unit_state IS NULL THEN RAISE EXCEPTION 'The unit no longer exists.' USING ERRCODE='P0002'; END IF;
   IF label IS NULL OR label <> btrim(label) OR char_length(label) NOT BETWEEN 1 AND 120 OR label ~ '[[:cntrl:]]'
   OR proposed->>'node_type' IS NULL OR proposed - 'name' - 'node_type' - 'parent_node_id' <> '{}'::jsonb THEN
     RAISE EXCEPTION 'Give the unit a name and type.' USING ERRCODE='22023';
   END IF;
   IF unit_state->>'parent_node_id' IS NULL THEN
     -- The organisation itself: only its name can change.
     IF parent IS NOT NULL OR proposed->>'node_type' IS DISTINCT FROM unit_state->>'node_type' THEN
       RAISE EXCEPTION 'The organisation itself cannot be moved.' USING ERRCODE='22023';
     END IF;
   ELSIF proposed->>'node_type' NOT IN ('department','team','unit') OR parent IS NULL
      OR bri.customer_unit_state(t, parent) IS NULL THEN
     RAISE EXCEPTION 'Choose an existing parent unit.' USING ERRCODE='22023';
   ELSIF parent = target OR EXISTS (
       WITH RECURSIVE below(node_id) AS (
         SELECT n.node_id FROM bri.org_nodes n WHERE n.tenant_id=t AND n.parent_node_id=target
         UNION SELECT n.node_id FROM bri.org_nodes n JOIN below b ON n.parent_node_id=b.node_id WHERE n.tenant_id=t)
       SELECT FROM below WHERE below.node_id=parent) THEN
     RAISE EXCEPTION 'A unit cannot be placed under itself.' USING ERRCODE='22023';
   END IF;
   IF unit_state = proposed THEN RAISE EXCEPTION 'Nothing would change.' USING ERRCODE='22023'; END IF;
   RETURN jsonb_build_object('unit', unit_state);
 WHEN 'structure.delete' THEN
   unit_state := bri.customer_unit_state(t, target);
   IF unit_state IS NULL THEN RAISE EXCEPTION 'The unit no longer exists.' USING ERRCODE='P0002'; END IF;
   IF proposed <> '{}'::jsonb OR unit_state->>'parent_node_id' IS NULL THEN
     RAISE EXCEPTION 'The organisation itself cannot be removed.' USING ERRCODE='22023';
   END IF;
   IF EXISTS (SELECT FROM bri.org_nodes n WHERE n.tenant_id=t AND n.parent_node_id=target)
   OR EXISTS (SELECT FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.scope_node_id=target)
   OR EXISTS (SELECT FROM bri.library_records r WHERE r.tenant_id=t AND r.scope_node_id=target) THEN
     RAISE EXCEPTION 'This unit is still in use (teams, role assignments or knowledge).' USING ERRCODE='55006';
   END IF;
   RETURN jsonb_build_object('unit', unit_state);
 ELSE
   RAISE EXCEPTION 'Unknown administrative change.' USING ERRCODE='22023';
 END CASE;
END $$;

-- Execution-time revalidation: the requesting account still holds administrative authority, the change is still
-- valid (including the administrator minimum) and nothing it depends on changed since it was requested.
CREATE FUNCTION bri.admin_change_recheck(t text, r bri.admin_change_requests) RETURNS text
 LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE now_state jsonb;
BEGIN
 IF NOT EXISTS (SELECT FROM bri.auth_tenant_memberships m JOIN bri.auth_principals p USING(principal_id)
                WHERE m.tenant_id=t AND m.principal_id=r.requested_by AND m.membership_type='admin'
                  AND m.status='active' AND p.status='active' AND p.deletion_requested_at IS NULL) THEN
   RETURN 'The administrator who requested this no longer has administrative authority. Nothing was changed.';
 END IF;
 IF EXISTS (SELECT FROM bri.admin_change_requests d WHERE d.tenant_id=t AND d.request_id = ANY (r.depends_on) AND d.status <> 'completed') THEN
   RETURN 'This change depends on another change in its batch that has not been applied. Approve them together. Nothing was changed.';
 END IF;
 BEGIN
   now_state := bri.admin_change_state(t, r.change_kind, r.subject_principal_id, r.target, r.proposed);
 EXCEPTION WHEN invalid_parameter_value OR object_not_in_prerequisite_state OR object_in_use OR unique_violation
           OR no_data_found THEN
   RETURN left(SQLERRM || ' Nothing was changed.', 300);
 END;
 IF now_state IS DISTINCT FROM r.current_state THEN
   RETURN 'The configuration changed after this request was made. Nothing was changed; submit a new request.';
 END IF;
 RETURN NULL;
END $$;

CREATE FUNCTION bri.admin_change_event(t text, actor uuid, subject uuid, kind text, request uuid) RETURNS void
 LANGUAGE sql SET search_path=pg_catalog,pg_temp AS $$
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t, actor, subject, kind, 'success', request)
$$;

-- Applies an approved, revalidated change. Owner-only: reached solely from the approval functions below.
CREATE FUNCTION bri.admin_change_apply(t text, r bri.admin_change_requests, actor uuid, account uuid) RETURNS uuid
 LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE subject uuid := r.subject_principal_id; perms text[];
BEGIN
 CASE r.change_kind
 WHEN 'role.save' THEN
   SELECT coalesce(array_agg(x),'{}') INTO perms FROM jsonb_array_elements_text(r.proposed->'permissions') p(x);
   INSERT INTO bri.app_roles(tenant_id,role_id,display_name) VALUES (t, r.target, r.proposed->>'name')
   ON CONFLICT (tenant_id,role_id) DO UPDATE SET display_name=excluded.display_name;
   DELETE FROM bri.role_permissions x WHERE x.tenant_id=t AND x.role_id=r.target AND NOT x.permission = ANY (perms);
   INSERT INTO bri.role_permissions(tenant_id,role_id,permission)
     SELECT t, r.target, x FROM unnest(perms) u(x)
     WHERE NOT EXISTS (SELECT FROM bri.role_permissions y WHERE y.tenant_id=t AND y.role_id=r.target AND y.permission=x);
   PERFORM bri.admin_change_event(t, actor, NULL, 'tenant.role.saved', r.request_id);
 WHEN 'role.delete' THEN
   DELETE FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.role_id=r.target;
   DELETE FROM bri.role_permissions x WHERE x.tenant_id=t AND x.role_id=r.target;
   DELETE FROM bri.app_roles x WHERE x.tenant_id=t AND x.role_id=r.target;
   PERFORM bri.admin_change_event(t, actor, NULL, 'tenant.role.deleted', r.request_id);
 WHEN 'role.assign' THEN
   INSERT INTO bri.auth_role_assignments(tenant_id,principal_id,role_id,scope_node_id,status,assigned_by_principal_id)
   VALUES (t, subject, r.target, r.proposed->>'scope_node_id', 'active', r.requested_by)
   ON CONFLICT (tenant_id,principal_id,role_id,scope_node_id) DO UPDATE
     SET status='active', assigned_by_principal_id=excluded.assigned_by_principal_id, assigned_at=clock_timestamp()
     WHERE bri.auth_role_assignments.status<>'active';
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.role.assigned', r.request_id);
 WHEN 'role.unassign' THEN
   UPDATE bri.auth_role_assignments a SET status='revoked'
   WHERE a.tenant_id=t AND a.principal_id=subject AND a.role_id=r.target AND a.scope_node_id=r.proposed->>'scope_node_id'
     AND a.status='active';
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.role.unassigned', r.request_id);
 WHEN 'member.add' THEN
   PERFORM bri.lock_user_provisioning_governance();
   IF account IS NULL OR bri_iam_owner.customer_identity_matches(account, r.target) IS DISTINCT FROM true
   OR EXISTS (SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id=account
              OR i.auth_subject=account::text OR i.provider_subject=account::text) THEN
     RAISE EXCEPTION 'Customer identity binding unavailable or already assigned' USING ERRCODE='23505';
   END IF;
   INSERT INTO bri.auth_principals(status) VALUES ('active') RETURNING principal_id INTO STRICT subject;
   INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject)
   SELECT account, subject, i.auth_issuer, account::text, 'native', i.auth_issuer, account::text
   FROM bri.auth_identity_links i WHERE i.principal_id=actor AND i.status='active' AND i.provider_type='native' LIMIT 1;
   INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status) VALUES (t, subject, 'user', 'active');
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.member.added', r.request_id);
 WHEN 'member.credentials' THEN
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.member.credentials_issued', r.request_id);
 WHEN 'member.restore' THEN
   UPDATE bri.auth_tenant_memberships m SET status='active', status_changed_at=clock_timestamp()
   WHERE m.tenant_id=t AND m.principal_id=subject AND m.membership_type='user' AND m.status='suspended';
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.member.restored', r.request_id);
 WHEN 'admin.appoint' THEN
   -- A pending administrator: authority starts only after their own confirmation with password and authenticator.
   UPDATE bri.auth_tenant_memberships m SET membership_type='admin', status='pending', status_changed_at=clock_timestamp()
   WHERE m.tenant_id=t AND m.principal_id=subject AND m.membership_type='user' AND m.status='active';
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.client_admin.appointed', r.request_id);
 WHEN 'admin.remove' THEN
   -- Administrative authority ends; the account stays an ordinary user with its information roles.
   UPDATE bri.auth_tenant_memberships m SET membership_type='user', status='active', status_changed_at=clock_timestamp()
   WHERE m.tenant_id=t AND m.principal_id=subject AND m.membership_type='admin' AND m.status IN ('pending','active');
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.client_admin.removed', r.request_id);
 WHEN 'admin.restore' THEN
   UPDATE bri.auth_principals p SET status='active', status_changed_at=clock_timestamp()
   WHERE p.principal_id=subject AND p.status='suspended';
   UPDATE bri.auth_tenant_memberships m SET status='active', status_changed_at=clock_timestamp()
   WHERE m.tenant_id=t AND m.principal_id=subject AND m.membership_type='admin' AND m.status='suspended';
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.client_admin.restored', r.request_id);
 WHEN 'structure.create' THEN
   INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name,parent_node_id)
   VALUES (t, r.target, r.proposed->>'node_type', r.proposed->>'name', r.proposed->>'parent_node_id');
   PERFORM bri.admin_change_event(t, actor, NULL, 'tenant.structure.changed', r.request_id);
 WHEN 'structure.update' THEN
   UPDATE bri.org_nodes n SET display_name=r.proposed->>'name', node_type=r.proposed->>'node_type',
     parent_node_id=r.proposed->>'parent_node_id'
   WHERE n.tenant_id=t AND n.node_id=r.target;
   PERFORM bri.admin_change_event(t, actor, NULL, 'tenant.structure.changed', r.request_id);
 WHEN 'structure.delete' THEN
   DELETE FROM bri.org_nodes n WHERE n.tenant_id=t AND n.node_id=r.target;
   PERFORM bri.admin_change_event(t, actor, NULL, 'tenant.structure.changed', r.request_id);
 END CASE;
 RETURN subject;
END $$;

-- Requests that were not decided within 7 days expire; approved account changes that were not completed within
-- 10 minutes fail. Neither changed anything.
CREATE FUNCTION bri.admin_change_housekeeping(t text) RETURNS void
 LANGUAGE sql SET search_path=pg_catalog,pg_temp AS $$
 UPDATE bri.admin_change_requests r SET status='expired', completed_at=clock_timestamp(),
   outcome='Not decided within 7 days. Nothing was changed.'
 WHERE r.tenant_id=t AND r.status IN ('draft','pending') AND r.expires_at<=clock_timestamp();
 UPDATE bri.admin_change_requests r SET status='failed', completed_at=clock_timestamp(),
   outcome='Approved but not completed in time. Nothing was changed; submit a new request.'
 WHERE r.tenant_id=t AND r.status='approved' AND coalesce(r.decided_at, r.requested_at)<=clock_timestamp()-interval '10 minutes';
$$;

-- ------------------------------------------------ 2b. Organisation Setup Mode
-- A temporary customer configuration state, not a role. Enabled by a BRS platform administrator with authority over
-- the customer, once, within 90 days of the customer's creation; it ends at that 90-day mark at the latest and can be
-- ended early (by BRS or by a customer administrator). It cannot be extended or restarted: one row per customer,
-- whose dates never change. While active, an eligible customer administrator's permitted setup changes apply without
-- a second approval and accept an authenticator verification within 60 minutes. It grants BRS no access to anything.
CREATE TABLE bri.customer_setup_mode (
 tenant_id text PRIMARY KEY REFERENCES bri.tenants(tenant_id),
 enabled_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL,
 enabled_by uuid NOT NULL REFERENCES bri.auth_principals(principal_id),
 ended_at timestamptz,
 ended_by uuid REFERENCES bri.auth_principals(principal_id),
 CHECK (expires_at > enabled_at),
 CHECK ((ended_at IS NULL) = (ended_by IS NULL)),
 CHECK (ended_at IS NULL OR ended_at >= enabled_at));
ALTER TABLE bri.customer_setup_mode ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_setup_mode FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.customer_setup_mode FROM PUBLIC;
CREATE POLICY customer_setup_mode_read ON bri.customer_setup_mode FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY customer_setup_mode_insert ON bri.customer_setup_mode FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND ended_at IS NULL);
CREATE POLICY customer_setup_mode_end ON bri.customer_setup_mode FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND ended_at IS NULL)
 WITH CHECK (session_user='bri_customer_admin_api' AND ended_at IS NOT NULL);
-- No DELETE policy: an activation is never removed, so it cannot be restarted.

CREATE FUNCTION bri.guard_customer_setup_mode() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE created timestamptz;
BEGIN
 SELECT x.created_at INTO STRICT created FROM bri.tenants x WHERE x.tenant_id=NEW.tenant_id;
 IF TG_OP = 'INSERT' THEN
   IF NEW.expires_at <> created + interval '90 days' OR NEW.enabled_at >= NEW.expires_at THEN
     RAISE EXCEPTION 'Organisation setup mode ends 90 days after the customer was created' USING ERRCODE='42501';
   END IF;
 ELSIF (NEW.tenant_id,NEW.enabled_at,NEW.expires_at,NEW.enabled_by) IS DISTINCT FROM (OLD.tenant_id,OLD.enabled_at,OLD.expires_at,OLD.enabled_by)
    OR OLD.ended_at IS NOT NULL THEN
   RAISE EXCEPTION 'Organisation setup mode cannot be extended or restarted' USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER customer_setup_mode_guard BEFORE INSERT OR UPDATE ON bri.customer_setup_mode
 FOR EACH ROW EXECUTE FUNCTION bri.guard_customer_setup_mode();

CREATE FUNCTION bri.customer_setup_active(t text) RETURNS boolean
 LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS (SELECT FROM bri.customer_setup_mode m WHERE m.tenant_id=t AND m.ended_at IS NULL
                AND m.enabled_at <= clock_timestamp() AND clock_timestamp() < m.expires_at)
$$;

CREATE FUNCTION bri.set_customer_setup_mode(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 turn_on boolean, correlation uuid)
 RETURNS TABLE(active boolean, enabled_at timestamptz, expires_at timestamptz, ended_at timestamptz, available_until timestamptz)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; created timestamptz;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR t IS NULL OR turn_on IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Organisation setup mode change denied' USING ERRCODE='42501';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT bri.customer_platform_authority(t,actor) THEN
   RAISE EXCEPTION 'Organisation setup mode change denied' USING ERRCODE='42501';
 END IF;
 SELECT x.created_at INTO STRICT created FROM bri.tenants x WHERE x.tenant_id=t;
 PERFORM 1 FROM bri.customer_setup_mode m WHERE m.tenant_id=t FOR UPDATE;
 IF turn_on THEN
   IF EXISTS (SELECT FROM bri.customer_setup_mode m WHERE m.tenant_id=t) THEN
     RAISE EXCEPTION 'Organisation setup mode was already used for this customer and cannot be restarted.' USING ERRCODE='55000';
   END IF;
   IF clock_timestamp() >= created + interval '90 days' THEN
     RAISE EXCEPTION 'Organisation setup mode is only available in the first 90 days after the customer was created.' USING ERRCODE='55000';
   END IF;
   INSERT INTO bri.customer_setup_mode(tenant_id,expires_at,enabled_by) VALUES (t, created + interval '90 days', actor);
   PERFORM bri.admin_change_event(t, actor, NULL, 'platform.customer.setup_mode_enabled', correlation);
 ELSE
   UPDATE bri.customer_setup_mode m SET ended_at=clock_timestamp(), ended_by=actor
   WHERE m.tenant_id=t AND m.ended_at IS NULL AND clock_timestamp() < m.expires_at;
   IF NOT FOUND THEN RAISE EXCEPTION 'Organisation setup mode is not active.' USING ERRCODE='55000'; END IF;
   PERFORM bri.admin_change_event(t, actor, NULL, 'platform.customer.setup_mode_ended', correlation);
 END IF;
 RETURN QUERY SELECT bri.customer_setup_active(t), m.enabled_at, m.expires_at, m.ended_at, created + interval '90 days'
   FROM bri.customer_setup_mode m WHERE m.tenant_id=t;
END $$;

-- Platform view (BRS) and customer view of the same state.
CREATE FUNCTION bri.read_customer_setup_mode(uid uuid, sid uuid, issuer text, t text)
 RETURNS TABLE(active boolean, enabled_at timestamptz, expires_at timestamptz, ended_at timestamptz,
               available_until timestamptz, can_enable boolean)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE created timestamptz;
BEGIN
 IF NOT bri.platform_insight_session(uid,sid,issuer) THEN
   RAISE EXCEPTION 'Organisation setup mode unavailable' USING ERRCODE='42501';
 END IF;
 SELECT x.created_at INTO created FROM bri.tenants x WHERE x.tenant_id=t;
 IF created IS NULL THEN RAISE EXCEPTION 'Organisation setup mode unavailable' USING ERRCODE='42501'; END IF;
 RETURN QUERY SELECT bri.customer_setup_active(t), m.enabled_at, m.expires_at, m.ended_at, created + interval '90 days',
   m.tenant_id IS NULL AND clock_timestamp() < created + interval '90 days'
 FROM (SELECT 1) one LEFT JOIN bri.customer_setup_mode m ON m.tenant_id=t;
END $$;

CREATE FUNCTION bri.read_customer_setup(t text, uid uuid, sid uuid, issuer text)
 RETURNS TABLE(active boolean, enabled_at timestamptz, expires_at timestamptz, ended_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF bri.customer_admin_reader(t, uid, sid, issuer) IS NULL THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT bri.customer_setup_active(t), m.enabled_at, m.expires_at, m.ended_at
 FROM (SELECT 1) one LEFT JOIN bri.customer_setup_mode m ON m.tenant_id=t;
END $$;

-- A customer administrator may end setup mode early (never start or extend it).
CREATE FUNCTION bri.end_customer_setup(t text, uid uuid, sid uuid, issuer text, totp timestamptz, correlation uuid) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 UPDATE bri.customer_setup_mode m SET ended_at=clock_timestamp(), ended_by=actor
 WHERE m.tenant_id=t AND m.ended_at IS NULL AND clock_timestamp() < m.expires_at;
 IF NOT FOUND THEN RAISE EXCEPTION 'Organisation setup mode is not active.' USING ERRCODE='55000'; END IF;
 PERFORM bri.admin_change_event(t, actor, NULL, 'tenant.setup_mode.ended', correlation);
END $$;

-- The setup-mode actor: an active, confirmed and ELIGIBLE administrator of an activated customer whose setup mode is
-- active, with a live session and an authenticator verification within 60 minutes that is newer than any credential
-- change. Same checks as bri.customer_admin_actor (0008) apart from the window, plus eligibility and setup mode.
CREATE FUNCTION bri.customer_admin_setup_actor(t text, uid uuid, sid uuid, issuer text, totp timestamptz)
 RETURNS uuid LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate uuid; actor uuid; checked timestamptz;
BEGIN
 IF NOT bri.customer_setup_active(t) OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN RETURN NULL; END IF;
 SELECT i.principal_id INTO candidate FROM bri.auth_identity_links i
 JOIN bri.auth_tenant_memberships m USING(principal_id)
 WHERE i.auth_user_id=uid AND i.auth_issuer=issuer AND i.status='active' AND m.tenant_id=t
   AND m.membership_type='admin' AND m.status='active';
 IF candidate IS NULL THEN RETURN NULL; END IF;
 PERFORM bri.lock_session_guard(candidate);
 checked := clock_timestamp();
 SELECT i.principal_id INTO actor FROM bri.auth_identity_links i
 JOIN bri.auth_principals p USING(principal_id)
 JOIN bri.auth_tenant_memberships m USING(principal_id)
 JOIN bri.auth_sessions s USING(auth_user_id,principal_id)
 WHERE i.principal_id=candidate AND i.auth_user_id=uid AND s.session_id=sid AND i.status='active' AND i.provider_type='native'
   AND i.auth_issuer=issuer AND i.auth_subject=uid::text AND p.status='active' AND p.deletion_requested_at IS NULL
   AND m.tenant_id=t AND m.membership_type='admin' AND m.status='active'
   AND NOT EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=p.principal_id)
   AND s.revoked_at IS NULL AND s.started_at<=checked AND checked<least(s.expires_at,s.started_at+interval '8 hours')
   AND totp>checked-interval '60 minutes' AND totp<=checked
   AND NOT EXISTS (SELECT FROM bri.session_guards g WHERE g.principal_id=p.principal_id
                   AND (totp<=g.latest_provider_change OR totp<=g.primary_after))
   AND NOT EXISTS(SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL)
   AND EXISTS(SELECT FROM bri.provider_event_source e WHERE e.issuer=i.auth_issuer)
   AND EXISTS(SELECT FROM bri.governance_eligible e WHERE e.tenant_id=t AND e.principal_id=p.principal_id);
 RETURN actor;
END $$;

-- Changes setup mode may apply without a second approval. Never: administrators, restoration, governance.
CREATE FUNCTION bri.setup_mode_permits(kind text) RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT kind IN ('structure.create','structure.update','structure.delete','member.add','member.credentials',
                 'role.save','role.delete','role.assign','role.unassign')
$$;

-- Does any active role of the administrator apply at this unit (assigned there or on a unit above it)?
CREATE FUNCTION bri.actor_covers(t text, actor uuid, node text) RETURNS boolean
 LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 WITH RECURSIVE up(node_id, parent) AS (
   SELECT n.node_id, n.parent_node_id FROM bri.org_nodes n WHERE n.tenant_id=t AND n.node_id=node
   UNION SELECT n.node_id, n.parent_node_id FROM bri.org_nodes n JOIN up ON n.node_id=up.parent WHERE n.tenant_id=t)
 SELECT EXISTS (SELECT FROM up JOIN bri.auth_role_assignments a ON a.scope_node_id=up.node_id
                WHERE a.tenant_id=t AND a.principal_id=actor AND a.status='active')
$$;

-- Would the change give the acting administrator additional information access, directly or indirectly?
CREATE FUNCTION bri.admin_change_escalates(t text, actor uuid, kind text, subject uuid, target text, proposed jsonb) RETURNS boolean
 LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE old_parent text; new_parent text;
BEGIN
 IF kind = 'role.assign' THEN RETURN subject = actor; END IF;
 IF kind = 'role.save' THEN
   -- Widening a role the administrator holds grants them the added permissions.
   RETURN EXISTS (SELECT FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.principal_id=actor AND a.role_id=target AND a.status='active')
      AND EXISTS (SELECT FROM jsonb_array_elements_text(proposed->'permissions') p(x)
                  WHERE NOT EXISTS (SELECT FROM bri.role_permissions r WHERE r.tenant_id=t AND r.role_id=target AND r.permission=x));
 END IF;
 IF kind = 'structure.update' THEN
   -- Moving a unit under a unit where the administrator holds a role extends that role over the moved unit.
   SELECT n.parent_node_id INTO old_parent FROM bri.org_nodes n WHERE n.tenant_id=t AND n.node_id=target;
   new_parent := proposed->>'parent_node_id';
   IF new_parent IS NULL OR new_parent IS NOT DISTINCT FROM old_parent THEN RETURN false; END IF;
   RETURN bri.actor_covers(t, actor, new_parent) AND NOT bri.actor_covers(t, actor, old_parent);
 END IF;
 RETURN false;
END $$;

-- Batches: an administrator prepares several changes as drafts in a batch, reviews them and submits them together.
-- Drafts change nothing and are not visible to other administrators until submitted.
CREATE TABLE bri.admin_change_batches (
 tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
 batch_id uuid NOT NULL DEFAULT gen_random_uuid(),
 title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 120),
 created_by uuid NOT NULL REFERENCES bri.auth_principals(principal_id),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','submitted','withdrawn')),
 submitted_at timestamptz,
 PRIMARY KEY (tenant_id, batch_id),
 CHECK ((status = 'submitted') = (submitted_at IS NOT NULL)));
ALTER TABLE bri.admin_change_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.admin_change_batches FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.admin_change_batches FROM PUBLIC;
CREATE POLICY admin_change_batch_read ON bri.admin_change_batches FOR SELECT TO bri_migrator USING (session_user='bri_customer_admin_api');
CREATE POLICY admin_change_batch_insert ON bri.admin_change_batches FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='draft');
CREATE POLICY admin_change_batch_update ON bri.admin_change_batches FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND status='draft') WITH CHECK (session_user='bri_customer_admin_api' AND status<>'draft');
ALTER TABLE bri.admin_change_requests ADD FOREIGN KEY (tenant_id, batch_id) REFERENCES bri.admin_change_batches(tenant_id, batch_id);

-- The acting administrator for a request: the ordinary writer (TOTP within 15 minutes), or, only where setup mode
-- applies, the setup actor (TOTP within 60 minutes). long_window tells the caller which one it is.
CREATE FUNCTION bri.customer_admin_request_actor(t text, uid uuid, sid uuid, issuer text, totp timestamptz, correlation uuid,
 OUT actor uuid, OUT long_window boolean) LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 long_window := false;
 IF totp IS NOT NULL AND totp > clock_timestamp()-interval '15 minutes' THEN
   actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
   RETURN;
 END IF;
 IF session_user <> 'bri_customer_admin_api' OR t IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 actor := bri.customer_admin_setup_actor(t, uid, sid, issuer, totp);
 IF actor IS NULL THEN RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501'; END IF;
 long_window := true;
END $$;

-- Objects created by the batch's drafts, and the drafts a new change depends on.
CREATE FUNCTION bri.admin_batch_planned(t text, batch uuid) RETURNS jsonb
 LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT coalesce(jsonb_object_agg(CASE r.change_kind WHEN 'role.save' THEN 'role:' ELSE 'unit:' END || r.target, r.proposed), '{}'::jsonb)
 FROM bri.admin_change_requests r
 WHERE r.tenant_id=t AND r.batch_id=batch AND r.status='draft' AND r.change_kind IN ('role.save','structure.create')
   AND (r.change_kind <> 'role.save' OR bri.customer_role_state(t, r.target) IS NULL)
$$;
CREATE FUNCTION bri.admin_batch_dependencies(t text, batch uuid, kind text, target text, proposed jsonb) RETURNS uuid[]
 LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 -- Positional parameters: the request table has columns named target and proposed.
 SELECT coalesce(array_agg(r.request_id ORDER BY r.requested_at), '{}')
 FROM bri.admin_change_requests r
 WHERE r.tenant_id=$1 AND r.batch_id=$2 AND r.status='draft' AND (
      ($3 IN ('role.assign','role.unassign') AND r.change_kind='role.save' AND r.target=$4
         AND bri.customer_role_state($1, $4) IS NULL)
   OR ($3 IN ('role.assign','role.unassign') AND r.change_kind='structure.create' AND r.target=$5->>'scope_node_id')
   OR ($3 = 'structure.create' AND r.change_kind='structure.create' AND r.target=$5->>'parent_node_id'))
$$;

CREATE FUNCTION bri.create_admin_batch(t text, uid uuid, sid uuid, issuer text, totp timestamptz, title text, correlation uuid)
 RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; created uuid;
BEGIN
 IF title IS NULL OR char_length(btrim(title)) NOT BETWEEN 1 AND 120 OR title ~ '[[:cntrl:]]' THEN
   RAISE EXCEPTION 'Give the batch a short name.' USING ERRCODE='22023';
 END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 INSERT INTO bri.admin_change_batches(tenant_id,title,created_by) VALUES (t, btrim(title), actor) RETURNING batch_id INTO created;
 RETURN created;
END $$;

CREATE FUNCTION bri.request_admin_change(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 kind text, subject uuid, target text, proposed jsonb, batch uuid, correlation uuid)
 RETURNS TABLE(request_id uuid, status text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; long_window boolean; state jsonb; created uuid; conflict text; now_ts timestamptz; waive boolean;
 initial text; deps uuid[] := '{}'; planned jsonb; r bri.admin_change_requests;
BEGIN
 IF kind IS NULL OR target IS NULL OR proposed IS NULL OR jsonb_typeof(proposed) <> 'object' THEN
   RAISE EXCEPTION 'The request is not valid.' USING ERRCODE='22023';
 END IF;
 SELECT x.actor, x.long_window INTO actor, long_window FROM bri.customer_admin_request_actor(t, uid, sid, issuer, totp, correlation) x;
 PERFORM bri.lock_user_provisioning_governance();
 PERFORM bri.admin_change_housekeeping(t);
 IF batch IS NOT NULL THEN
   IF NOT EXISTS (SELECT FROM bri.admin_change_batches b WHERE b.tenant_id=t AND b.batch_id=batch AND b.status='draft'
                  AND b.created_by=actor) THEN
     RAISE EXCEPTION 'That batch is no longer open for changes.' USING ERRCODE='55000';
   END IF;
   planned := bri.admin_batch_planned(t, batch);
   deps := bri.admin_batch_dependencies(t, batch, kind, target, proposed);
 END IF;
 state := bri.admin_change_state(t, kind, subject, target, proposed, planned);
 -- Organisation Setup Mode: permitted changes by an eligible administrator apply without a second approval, unless
 -- they would give the acting administrator more information access. Batches always go to a second administrator.
 waive := batch IS NULL AND bri.customer_setup_active(t) AND bri.setup_mode_permits(kind)
          AND EXISTS (SELECT FROM bri.governance_eligible e WHERE e.tenant_id=t AND e.principal_id=actor)
          AND NOT bri.admin_change_escalates(t, actor, kind, subject, target, proposed);
 IF long_window AND NOT waive THEN
   RAISE EXCEPTION 'Changes that need a second administrator require an authenticator verification within the last 15 minutes. Verify again and retry.'
     USING ERRCODE='42501';
 END IF;
 conflict := CASE
   WHEN kind IN ('role.assign','role.unassign') THEN 'assignment:'||subject||':'||target||':'||(proposed->>'scope_node_id')
   WHEN kind IN ('role.save','role.delete') THEN 'role:'||target
   WHEN kind = 'member.add' THEN 'mailbox:'||target
   WHEN kind LIKE 'structure.%' THEN 'unit:'||target
   ELSE 'person:'||subject END;
 initial := CASE WHEN batch IS NOT NULL THEN 'draft' WHEN waive AND kind IN ('member.add','member.credentials') THEN 'approved'
                 WHEN waive THEN 'completed' ELSE 'pending' END;
 now_ts := clock_timestamp();
 BEGIN
   INSERT INTO bri.admin_change_requests(tenant_id,change_kind,subject_principal_id,target,conflict_key,proposed,
     current_state,requested_by,requested_at,expires_at,batch_id,depends_on,approval_waived,status,completed_at,outcome)
   VALUES (t, kind, subject, target, conflict, proposed, state, actor, now_ts, now_ts + interval '7 days', batch, deps, waive,
     CASE WHEN initial = 'completed' THEN 'pending' ELSE initial END, NULL, NULL)
   RETURNING * INTO r;
 EXCEPTION WHEN unique_violation THEN
   RAISE EXCEPTION 'A request for this is already waiting for approval.' USING ERRCODE='23505';
 END;
 created := r.request_id;
 IF batch IS NOT NULL THEN
   RETURN QUERY SELECT created, 'draft'::text;   -- the requested event is recorded when the batch is submitted
   RETURN;
 END IF;
 IF NOT waive THEN
   PERFORM bri.admin_change_event(t, actor, subject, 'tenant.change.requested', created);
   RETURN QUERY SELECT created, 'pending'::text;
   RETURN;
 END IF;
 PERFORM bri.admin_change_event(t, actor, subject, 'tenant.change.setup_applied', created);
 IF initial = 'approved' THEN   -- provider-backed: the same request completes it (bri.complete_admin_change)
   RETURN QUERY SELECT created, 'approved'::text;
   RETURN;
 END IF;
 PERFORM bri.admin_change_apply(t, r, actor, NULL);
 UPDATE bri.admin_change_requests x SET status='completed', completed_at=clock_timestamp(),
   outcome='Applied during organisation setup (no second approval needed).'
 WHERE x.tenant_id=t AND x.request_id=created;
 PERFORM bri.admin_change_event(t, actor, subject, 'tenant.change.completed', created);
 RETURN QUERY SELECT created, 'completed'::text;
END $$;

CREATE FUNCTION bri.submit_admin_batch(t text, uid uuid, sid uuid, issuer text, totp timestamptz, batch uuid, correlation uuid)
 RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; n integer; r record;
BEGIN
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 PERFORM bri.lock_user_provisioning_governance();
 PERFORM bri.admin_change_housekeeping(t);
 PERFORM 1 FROM bri.admin_change_batches b WHERE b.tenant_id=t AND b.batch_id=batch AND b.status='draft' AND b.created_by=actor FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'That batch is no longer open for changes.' USING ERRCODE='55000'; END IF;
 SELECT count(*) INTO n FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.batch_id=batch AND x.status='draft';
 IF n = 0 THEN RAISE EXCEPTION 'Add at least one change to the batch first.' USING ERRCODE='22023'; END IF;
 FOR r IN SELECT x.request_id, x.subject_principal_id FROM bri.admin_change_requests x
          WHERE x.tenant_id=t AND x.batch_id=batch AND x.status='draft' ORDER BY x.requested_at LOOP
   UPDATE bri.admin_change_requests x SET status='pending', submitted_at=clock_timestamp() WHERE x.tenant_id=t AND x.request_id=r.request_id;
   PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.requested', r.request_id);
 END LOOP;
 UPDATE bri.admin_change_batches b SET status='submitted', submitted_at=clock_timestamp() WHERE b.tenant_id=t AND b.batch_id=batch;
 RETURN n;
END $$;

CREATE FUNCTION bri.withdraw_admin_batch(t text, uid uuid, sid uuid, issuer text, totp timestamptz, batch uuid, correlation uuid)
 RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 PERFORM 1 FROM bri.admin_change_batches b WHERE b.tenant_id=t AND b.batch_id=batch AND b.status='draft' AND b.created_by=actor FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'That batch is no longer open for changes.' USING ERRCODE='55000'; END IF;
 UPDATE bri.admin_change_requests x SET status='withdrawn', completed_at=clock_timestamp(), outcome='Batch discarded before submission. Nothing was changed.'
 WHERE x.tenant_id=t AND x.batch_id=batch AND x.status='draft';
 UPDATE bri.admin_change_batches b SET status='withdrawn' WHERE b.tenant_id=t AND b.batch_id=batch;
END $$;

-- Approve several submitted requests in one action. Dependent changes (one creates what another uses) form an atomic
-- group executed in a safe order: if any change of a group cannot be applied, none of that group is applied.
-- Independent changes are applied or refused on their own. Every change keeps its own validation and audit trail.
CREATE FUNCTION bri.decide_admin_changes(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 requests uuid[], correlation uuid)
 RETURNS TABLE(request_id uuid, status text, outcome text, change_kind text, subject_principal_id uuid)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; now_ts timestamptz; selected uuid[]; grp uuid[]; done uuid[] := '{}'; r bri.admin_change_requests;
 problem text; failed_id uuid; item uuid; changed boolean;
BEGIN
 IF requests IS NULL OR cardinality(requests) NOT BETWEEN 1 AND 100 THEN
   RAISE EXCEPTION 'Select between 1 and 100 requests.' USING ERRCODE='22023';
 END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 PERFORM bri.lock_user_provisioning_governance();
 PERFORM bri.admin_change_housekeeping(t);
 IF NOT EXISTS (SELECT FROM bri.governance_eligible e WHERE e.tenant_id=t AND e.principal_id=actor) THEN
   RAISE EXCEPTION 'Only a confirmed, eligible administrator can decide requests.' USING ERRCODE='42501';
 END IF;
 PERFORM 1 FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id = ANY (requests) ORDER BY x.request_id FOR UPDATE;
 -- Only open requests of others take part; the rest are reported back unchanged.
 RETURN QUERY SELECT x.request_id, x.status,
   CASE WHEN x.requested_by=actor THEN 'You cannot decide your own request.' ELSE 'This request is not waiting for approval.' END,
   x.change_kind, x.subject_principal_id
 FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id = ANY (requests)
   AND (x.status <> 'pending' OR x.requested_by = actor);
 SELECT coalesce(array_agg(x.request_id), '{}') INTO selected FROM bri.admin_change_requests x
 WHERE x.tenant_id=t AND x.request_id = ANY (requests) AND x.status='pending' AND x.requested_by <> actor;
 now_ts := clock_timestamp();
 WHILE cardinality(selected) > cardinality(done) LOOP
   -- Next group: the first unprocessed request and everything connected to it through dependencies (both ways).
   SELECT ARRAY[x] INTO grp FROM unnest(selected) x WHERE NOT x = ANY (done) LIMIT 1;
   LOOP
     changed := false;
     FOR item IN SELECT x.request_id FROM bri.admin_change_requests x
                 WHERE x.tenant_id=t AND x.request_id = ANY (selected) AND NOT x.request_id = ANY (grp)
                   AND (x.depends_on && grp OR EXISTS (SELECT FROM bri.admin_change_requests g WHERE g.tenant_id=t
                        AND g.request_id = ANY (grp) AND x.request_id = ANY (g.depends_on))) LOOP
       grp := grp || item; changed := true;
     END LOOP;
     EXIT WHEN NOT changed;
   END LOOP;
   done := done || grp;
   failed_id := NULL; problem := NULL;
   -- A change whose prerequisite is neither selected nor applied stays waiting (nothing is decided).
   IF EXISTS (SELECT FROM bri.admin_change_requests x, unnest(x.depends_on) d
              WHERE x.tenant_id=t AND x.request_id = ANY (grp) AND NOT d = ANY (grp)
                AND NOT EXISTS (SELECT FROM bri.admin_change_requests y WHERE y.tenant_id=t AND y.request_id=d AND y.status='completed')) THEN
     RETURN QUERY SELECT x.request_id, x.status, 'Select this together with the change it depends on. Nothing was decided.'::text,
       x.change_kind, x.subject_principal_id FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id = ANY (grp);
     selected := array(SELECT u FROM unnest(selected) u WHERE NOT u = ANY (grp));
     done := array(SELECT u FROM unnest(done) u WHERE NOT u = ANY (grp));
     CONTINUE;
   END IF;
   BEGIN
     -- Safe order: creations before the changes that use them, removals last; dependencies before dependents.
     FOR r IN SELECT x.* FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id = ANY (grp)
              ORDER BY cardinality(x.depends_on),
                CASE x.change_kind WHEN 'structure.create' THEN 0 WHEN 'role.save' THEN 1 WHEN 'structure.update' THEN 2
                  WHEN 'member.add' THEN 3 WHEN 'member.restore' THEN 3 WHEN 'admin.restore' THEN 3 WHEN 'admin.appoint' THEN 4
                  WHEN 'role.assign' THEN 5 WHEN 'role.unassign' THEN 6 WHEN 'member.credentials' THEN 7 WHEN 'admin.remove' THEN 8
                  WHEN 'role.delete' THEN 9 ELSE 10 END, x.requested_at LOOP
       problem := bri.admin_change_recheck(t, r);
       IF problem IS NOT NULL THEN failed_id := r.request_id; RAISE EXCEPTION '%', problem USING ERRCODE='P0001'; END IF;
       PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.approved', r.request_id);
       IF r.change_kind IN ('member.add','member.credentials') THEN
         UPDATE bri.admin_change_requests x SET status='approved', reviewed_by=actor, decided_at=now_ts
         WHERE x.tenant_id=t AND x.request_id=r.request_id;
       ELSE
         PERFORM bri.admin_change_apply(t, r, actor, NULL);
         UPDATE bri.admin_change_requests x SET status='completed', reviewed_by=actor, decided_at=now_ts,
           outcome='Approved and applied.', completed_at=clock_timestamp()
         WHERE x.tenant_id=t AND x.request_id=r.request_id;
         PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.completed', r.request_id);
       END IF;
     END LOOP;
   EXCEPTION WHEN raise_exception THEN
     problem := SQLERRM;   -- everything this group did is rolled back
   END;
   IF failed_id IS NOT NULL THEN
     FOR r IN SELECT x.* FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id = ANY (grp) LOOP
       UPDATE bri.admin_change_requests x SET status='failed', reviewed_by=actor, decided_at=now_ts, completed_at=clock_timestamp(),
         outcome=left(CASE WHEN r.request_id=failed_id THEN problem
                      ELSE 'Not applied: a change it belongs with could not be applied, so the group was left unchanged.' END, 300)
       WHERE x.tenant_id=t AND x.request_id=r.request_id;
       PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.failed', r.request_id);
     END LOOP;
   END IF;
 END LOOP;
 RETURN QUERY SELECT x.request_id, x.status, x.outcome, x.change_kind, x.subject_principal_id
 FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id = ANY (selected);
END $$;

CREATE FUNCTION bri.decide_admin_change(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 request uuid, approve boolean, reason text, correlation uuid)
 RETURNS TABLE(status text, outcome text, change_kind text, subject_principal_id uuid)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; r bri.admin_change_requests; problem text; now_ts timestamptz;
BEGIN
 IF request IS NULL OR approve IS NULL THEN RAISE EXCEPTION 'The request is not valid.' USING ERRCODE='22023'; END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 PERFORM bri.lock_user_provisioning_governance();
 PERFORM bri.admin_change_housekeeping(t);
 SELECT * INTO r FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id=request FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Request not found.' USING ERRCODE='P0002'; END IF;
 IF r.status <> 'pending' THEN
   RAISE EXCEPTION '%', CASE r.status WHEN 'expired' THEN 'This request has expired.' ELSE 'This request has already been decided.' END
     USING ERRCODE='55000';
 END IF;
 IF r.requested_by = actor THEN
   RAISE EXCEPTION 'You cannot decide your own request. Another administrator must approve or reject it.' USING ERRCODE='42501';
 END IF;
 IF NOT EXISTS (SELECT FROM bri.governance_eligible e WHERE e.tenant_id=t AND e.principal_id=actor) THEN
   RAISE EXCEPTION 'Only a confirmed, eligible administrator can decide requests.' USING ERRCODE='42501';
 END IF;
 now_ts := clock_timestamp();
 IF NOT approve THEN
   IF reason IS NULL OR char_length(btrim(reason)) NOT BETWEEN 1 AND 500 OR reason ~ '[[:cntrl:]]' THEN
     RAISE EXCEPTION 'Give a reason for the rejection.' USING ERRCODE='22023';
   END IF;
   UPDATE bri.admin_change_requests x SET status='rejected', reviewed_by=actor, decided_at=now_ts,
     rejection_reason=btrim(reason), completed_at=now_ts, outcome='Rejected. Nothing was changed.'
   WHERE x.tenant_id=t AND x.request_id=request;
   PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.rejected', request);
   RETURN QUERY SELECT 'rejected'::text, 'Rejected. Nothing was changed.'::text, r.change_kind, r.subject_principal_id;
   RETURN;
 END IF;
 problem := bri.admin_change_recheck(t, r);
 IF problem IS NOT NULL THEN
   UPDATE bri.admin_change_requests x SET status='failed', reviewed_by=actor, decided_at=now_ts, outcome=problem, completed_at=now_ts
   WHERE x.tenant_id=t AND x.request_id=request;
   PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.failed', request);
   RETURN QUERY SELECT 'failed'::text, problem, r.change_kind, r.subject_principal_id;
   RETURN;
 END IF;
 PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.approved', request);
 IF r.change_kind IN ('member.add','member.credentials') THEN
   -- Provider-backed: the approving administrator's API call completes it (bri.complete_admin_change).
   UPDATE bri.admin_change_requests x SET status='approved', reviewed_by=actor, decided_at=now_ts
   WHERE x.tenant_id=t AND x.request_id=request;
   RETURN QUERY SELECT 'approved'::text, NULL::text, r.change_kind, r.subject_principal_id;
   RETURN;
 END IF;
 PERFORM bri.admin_change_apply(t, r, actor, NULL);
 UPDATE bri.admin_change_requests x SET status='completed', reviewed_by=actor, decided_at=now_ts,
   outcome='Approved and applied.', completed_at=clock_timestamp()
 WHERE x.tenant_id=t AND x.request_id=request;
 PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.completed', request);
 RETURN QUERY SELECT 'completed'::text, 'Approved and applied.'::text, r.change_kind, r.subject_principal_id;
END $$;

-- What the approving administrator's API call needs to perform an approved account change at the sign-in provider.
CREATE FUNCTION bri.admin_change_account(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 request uuid, correlation uuid)
 RETURNS TABLE(change_kind text, method text, auth_user_id uuid, mailbox text, first_name text, last_name text,
               password_change_required boolean, customer_name text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; long_window boolean; r bri.admin_change_requests; account uuid;
BEGIN
 SELECT x.actor, x.long_window INTO actor, long_window FROM bri.customer_admin_request_actor(t, uid, sid, issuer, totp, correlation) x;
 SELECT * INTO r FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id=request;
 IF NOT FOUND OR r.status <> 'approved' OR (long_window AND NOT r.approval_waived)
 OR NOT (r.reviewed_by = actor OR (r.approval_waived AND r.requested_by = actor))
 OR coalesce(r.decided_at, r.requested_at) <= clock_timestamp()-interval '10 minutes' THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 IF r.change_kind = 'member.add' THEN
   SELECT a.auth_user_id INTO account FROM bri_iam_owner.customer_accounts_by_mailbox(ARRAY[r.target]) a;
   RETURN QUERY SELECT r.change_kind, r.proposed->>'method', account, r.target, r.proposed->>'first_name',
     r.proposed->>'last_name', NULL::boolean, (SELECT x.display_name FROM bri.tenants x WHERE x.tenant_id=t);
 ELSE
   SELECT i.auth_user_id INTO account FROM bri.auth_identity_links i
   WHERE i.principal_id=r.subject_principal_id AND i.status='active' AND i.provider_type='native' AND i.auth_issuer=issuer;
   RETURN QUERY SELECT r.change_kind, r.proposed->>'method', s.auth_user_id, s.mailbox, s.first_name, s.last_name,
     s.password_change_required, (SELECT x.display_name FROM bri.tenants x WHERE x.tenant_id=t)
   FROM bri_iam_owner.customer_account_states(ARRAY[account]) s;
 END IF;
END $$;

CREATE FUNCTION bri.complete_admin_change(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 request uuid, account uuid, succeeded boolean, failure text, correlation uuid)
 RETURNS TABLE(status text, outcome text, subject_principal_id uuid)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; long_window boolean; r bri.admin_change_requests; problem text; subject uuid;
BEGIN
 IF request IS NULL OR succeeded IS NULL THEN RAISE EXCEPTION 'The request is not valid.' USING ERRCODE='22023'; END IF;
 SELECT x.actor, x.long_window INTO actor, long_window FROM bri.customer_admin_request_actor(t, uid, sid, issuer, totp, correlation) x;
 PERFORM bri.lock_user_provisioning_governance();
 PERFORM bri.admin_change_housekeeping(t);
 SELECT * INTO r FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id=request FOR UPDATE;
 IF NOT FOUND OR r.status <> 'approved' OR (long_window AND NOT r.approval_waived)
 OR NOT (r.reviewed_by = actor OR (r.approval_waived AND r.requested_by = actor)) THEN
   RAISE EXCEPTION 'This request cannot be completed.' USING ERRCODE='55000';
 END IF;
 problem := CASE WHEN NOT succeeded THEN left(coalesce(nullif(btrim(failure),''),'The account change could not be made.')
                                               || ' Nothing was changed in BRI.', 300)
                 ELSE bri.admin_change_recheck(t, r) END;
 IF problem IS NOT NULL THEN
   UPDATE bri.admin_change_requests x SET status='failed', outcome=problem, completed_at=clock_timestamp()
   WHERE x.tenant_id=t AND x.request_id=request;
   PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.failed', request);
   RETURN QUERY SELECT 'failed'::text, problem, r.subject_principal_id;
   RETURN;
 END IF;
 subject := bri.admin_change_apply(t, r, actor, account);
 UPDATE bri.admin_change_requests x SET status='completed', subject_principal_id=subject,
   outcome=CASE WHEN r.approval_waived THEN 'Applied during organisation setup (no second approval needed).' ELSE 'Approved and applied.' END,
   completed_at=clock_timestamp()
 WHERE x.tenant_id=t AND x.request_id=request;
 PERFORM bri.admin_change_event(t, actor, subject, 'tenant.change.completed', request);
 RETURN QUERY SELECT 'completed'::text, 'Approved and applied.'::text, subject;
END $$;

-- Setup email for an approved and completed account change, once, by the approving administrator.
CREATE FUNCTION bri.admin_change_delivery(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 request uuid, correlation uuid)
 RETURNS TABLE(auth_user_id uuid, mailbox text, first_name text, last_name text, password_change_required boolean,
               customer_name text, subject_principal_id uuid)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; long_window boolean; r bri.admin_change_requests; account uuid;
BEGIN
 SELECT x.actor, x.long_window INTO actor, long_window FROM bri.customer_admin_request_actor(t, uid, sid, issuer, totp, correlation) x;
 SELECT * INTO r FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id=request FOR UPDATE;
 IF NOT FOUND OR r.status <> 'completed' OR r.delivered_at IS NOT NULL OR (long_window AND NOT r.approval_waived)
 OR NOT (r.reviewed_by = actor OR (r.approval_waived AND r.requested_by = actor))
 OR r.change_kind NOT IN ('member.add','member.credentials') OR r.proposed->>'method' <> 'invitation'
 OR r.completed_at <= clock_timestamp()-interval '10 minutes' THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 UPDATE bri.admin_change_requests x SET delivered_at=clock_timestamp() WHERE x.tenant_id=t AND x.request_id=request;
 SELECT i.auth_user_id INTO account FROM bri.auth_identity_links i
 WHERE i.principal_id=r.subject_principal_id AND i.status='active' AND i.provider_type='native' AND i.auth_issuer=issuer;
 RETURN QUERY SELECT s.auth_user_id, s.mailbox, s.first_name, s.last_name, s.password_change_required,
   (SELECT x.display_name FROM bri.tenants x WHERE x.tenant_id=t), r.subject_principal_id
 FROM bri_iam_owner.customer_account_states(ARRAY[account]) s;
END $$;

CREATE FUNCTION bri.withdraw_admin_change(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 request uuid, correlation uuid) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; r bri.admin_change_requests;
BEGIN
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 SELECT * INTO r FROM bri.admin_change_requests x WHERE x.tenant_id=t AND x.request_id=request FOR UPDATE;
 IF NOT FOUND OR r.requested_by <> actor THEN RAISE EXCEPTION 'Request not found.' USING ERRCODE='P0002'; END IF;
 IF r.status NOT IN ('draft','pending') THEN RAISE EXCEPTION 'This request has already been decided.' USING ERRCODE='55000'; END IF;
 UPDATE bri.admin_change_requests x SET status='withdrawn', completed_at=clock_timestamp(),
   outcome=CASE WHEN r.status='draft' THEN 'Removed from the batch before submission. Nothing was changed.'
                ELSE 'Withdrawn by the requesting administrator. Nothing was changed.' END
 WHERE x.tenant_id=t AND x.request_id=request;
 PERFORM bri.admin_change_event(t, actor, r.subject_principal_id, 'tenant.change.withdrawn', request);
END $$;

CREATE FUNCTION bri.read_admin_changes(t text, uid uuid, sid uuid, issuer text, page_limit integer)
 RETURNS TABLE(request_id uuid, change_kind text, subject_principal_id uuid, target text, proposed jsonb,
               current_state jsonb, requested_by uuid, requested_at timestamptz, expires_at timestamptz, status text,
               reviewed_by uuid, decided_at timestamptz, rejection_reason text, outcome text, completed_at timestamptz,
               batch_id uuid, batch_title text, depends_on uuid[], approval_waived boolean, submitted_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 actor := bri.customer_admin_reader(t, uid, sid, issuer);
 IF actor IS NULL OR page_limit NOT BETWEEN 1 AND 500 THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT r.request_id, r.change_kind, r.subject_principal_id, r.target, r.proposed, r.current_state,
   r.requested_by, r.requested_at, r.expires_at,
   CASE WHEN r.status IN ('draft','pending') AND r.expires_at<=clock_timestamp() THEN 'expired' ELSE r.status END,
   r.reviewed_by, r.decided_at, r.rejection_reason, r.outcome, r.completed_at,
   r.batch_id, b.title, r.depends_on, r.approval_waived, r.submitted_at
 FROM bri.admin_change_requests r LEFT JOIN bri.admin_change_batches b ON b.tenant_id=r.tenant_id AND b.batch_id=r.batch_id
 WHERE r.tenant_id=t AND (r.status <> 'draft' OR r.requested_by = actor)   -- drafts are private until submitted
 ORDER BY (r.status IN ('draft','pending') AND r.expires_at>clock_timestamp()) DESC, r.requested_at DESC LIMIT page_limit;
END $$;

CREATE FUNCTION bri.read_admin_batches(t text, uid uuid, sid uuid, issuer text)
 RETURNS TABLE(batch_id uuid, title text, created_by uuid, created_at timestamptz, status text, submitted_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 actor := bri.customer_admin_reader(t, uid, sid, issuer);
 IF actor IS NULL THEN RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501'; END IF;
 RETURN QUERY SELECT b.batch_id, b.title, b.created_by, b.created_at, b.status, b.submitted_at
 FROM bri.admin_change_batches b WHERE b.tenant_id=t AND (b.status <> 'draft' OR b.created_by = actor)
 ORDER BY b.created_at DESC LIMIT 100;
END $$;

-- Sidebar indicator: open requests another administrator made, which the signed-in administrator can decide.
CREATE FUNCTION bri.count_admin_changes_awaiting(t text, uid uuid, sid uuid, issuer text) RETURNS integer
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 actor := bri.customer_admin_reader(t, uid, sid, issuer);
 IF actor IS NULL THEN RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501'; END IF;
 RETURN (SELECT count(*)::int FROM bri.admin_change_requests r WHERE r.tenant_id=t AND r.status='pending'
         AND r.expires_at>clock_timestamp() AND r.requested_by<>actor);
END $$;

-- Emergency suspension of a user: immediate, no approval. (Administrators: bri.suspend_customer_administrator, 0008.)
CREATE FUNCTION bri.suspend_customer_member(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 subject uuid, correlation uuid) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 IF subject IS NULL THEN RAISE EXCEPTION 'Customer member invalid' USING ERRCODE='22023'; END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 UPDATE bri.auth_tenant_memberships m SET status='suspended', status_changed_at=clock_timestamp()
 WHERE m.tenant_id=t AND m.principal_id=subject AND m.membership_type='user' AND m.status='active';
 IF NOT FOUND THEN RAISE EXCEPTION 'Only an active user can be suspended.' USING ERRCODE='55000'; END IF;
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,subject,'tenant.member.suspended','success',correlation);
 RETURN 'suspended';
END $$;

-- Administrator view: members and administrators (with eligibility), roles, assignments.
CREATE FUNCTION bri.read_customer_people(t text, uid uuid, sid uuid, issuer text)
 RETURNS TABLE(principal_id uuid, membership_type text, status text, mailbox text, first_name text, last_name text,
               invited_at timestamptz, email_confirmed_at timestamptz, last_sign_in_at timestamptz,
               password_change_required boolean, is_self boolean, eligible boolean)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 actor := bri.customer_admin_reader(t, uid, sid, issuer);
 IF actor IS NULL THEN RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501'; END IF;
 RETURN QUERY
 WITH people AS (
   SELECT m.principal_id AS pid, m.membership_type AS mtype, m.status AS mstatus, i.auth_user_id AS account
   FROM bri.auth_tenant_memberships m JOIN bri.auth_identity_links i ON i.principal_id=m.principal_id AND i.status='active'
     AND i.provider_type='native' AND i.auth_issuer=issuer
   WHERE m.tenant_id=t AND m.membership_type IN ('user','admin') AND m.status IN ('pending','active','suspended')
     AND NOT m.emergency_admin)
 SELECT p.pid, p.mtype, p.mstatus, a.mailbox, a.first_name, a.last_name, a.invited_at, a.email_confirmed_at,
        a.last_sign_in_at, a.password_change_required, p.pid=actor,
        EXISTS (SELECT FROM bri.governance_eligible e WHERE e.tenant_id=t AND e.principal_id=p.pid)
 FROM people p LEFT JOIN bri_iam_owner.customer_account_states((SELECT array_agg(account) FROM people)) a ON a.auth_user_id=p.account
 ORDER BY p.mtype, lower(coalesce(a.last_name,'')), lower(coalesce(a.first_name,'')), a.mailbox;
END $$;

CREATE FUNCTION bri.read_customer_roles(t text, uid uuid, sid uuid, issuer text)
 RETURNS TABLE(role_id text, display_name text, permissions text[], holders integer)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF bri.customer_admin_reader(t, uid, sid, issuer) IS NULL THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT r.role_id, r.display_name,
   coalesce((SELECT array_agg(p.permission ORDER BY p.permission) FROM bri.role_permissions p WHERE p.tenant_id=t AND p.role_id=r.role_id),'{}'),
   (SELECT count(*)::int FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.role_id=r.role_id AND a.status='active')
 FROM bri.app_roles r WHERE r.tenant_id=t AND r.role_id LIKE 'cr-%' ORDER BY lower(r.display_name);
END $$;

CREATE FUNCTION bri.read_customer_assignments(t text, uid uuid, sid uuid, issuer text)
 RETURNS TABLE(principal_id uuid, role_id text, scope_node_id text, assigned_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF bri.customer_admin_reader(t, uid, sid, issuer) IS NULL THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT a.principal_id, a.role_id, a.scope_node_id, a.assigned_at FROM bri.auth_role_assignments a
 WHERE a.tenant_id=t AND a.role_id LIKE 'cr-%' AND a.status='active' ORDER BY a.assigned_at;
END $$;

CREATE FUNCTION bri.read_customer_admin_audit(t text, uid uuid, sid uuid, issuer text, page_limit integer)
 RETURNS TABLE(event_id uuid, occurred_at timestamptz, event_type text, outcome text, actor_principal_id uuid,
               subject_principal_id uuid, request_id uuid)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF bri.customer_admin_reader(t, uid, sid, issuer) IS NULL OR page_limit NOT BETWEEN 1 AND 200 THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT e.event_id, e.occurred_at, e.event_type, e.outcome, e.actor_principal_id, e.subject_principal_id,
   CASE WHEN e.event_type LIKE 'tenant.change.%' OR EXISTS (SELECT FROM bri.admin_change_requests r
        WHERE r.tenant_id=t AND r.request_id=e.request_id) THEN e.request_id END
 FROM bri.security_audit_events e
 WHERE e.tenant_id=t AND (e.event_type LIKE 'tenant.member.%' OR e.event_type LIKE 'tenant.role.%'
   OR e.event_type LIKE 'tenant.change.%' OR e.event_type LIKE 'tenant.structure.%' OR e.event_type LIKE 'tenant.client_admin.%'
   OR e.event_type LIKE 'tenant.setup_mode.%' OR e.event_type LIKE 'platform.customer.setup_mode_%'
   OR e.event_type IN ('platform.customer.module_enabled','platform.customer.module_disabled','platform.client.activated',
                       'platform.client_admin.prepared','platform.client_admin.suspended',
                       'platform.client_admin.recovery_prepared'))
 -- Events of one approval share their transaction time: show them as requested, decided, applied, result.
 ORDER BY e.occurred_at DESC,
   CASE e.event_type WHEN 'tenant.change.completed' THEN 0 WHEN 'tenant.change.failed' THEN 0
     WHEN 'tenant.change.approved' THEN 2 WHEN 'tenant.change.rejected' THEN 2 WHEN 'tenant.change.withdrawn' THEN 2
     WHEN 'tenant.change.requested' THEN 3 WHEN 'tenant.change.setup_applied' THEN 3 ELSE 1 END,
   e.event_id DESC LIMIT page_limit;
END $$;

-- ---------------------------------------------------------------- 3. knowledge library
CREATE TABLE bri.library_records (
 tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
 record_id uuid NOT NULL DEFAULT gen_random_uuid(),
 scope_node_id text NOT NULL,
 category text NOT NULL CHECK (category IN ('policy','procedure','guidance','decision','lesson','reference','other')),
 owner_principal_id uuid NOT NULL REFERENCES bri.auth_principals(principal_id),
 status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','in_review','approved','rejected','published','withdrawn','archived')),
 current_version integer NOT NULL DEFAULT 1 CHECK (current_version >= 1),
 published_version integer CHECK (published_version >= 1),
 submitted_by uuid REFERENCES bri.auth_principals(principal_id),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id, record_id),
 FOREIGN KEY (tenant_id, scope_node_id) REFERENCES bri.org_nodes(tenant_id, node_id),
 CHECK (status <> 'published' OR published_version IS NOT NULL),
 CHECK (published_version IS NULL OR published_version <= current_version));
CREATE TABLE bri.library_versions (
 tenant_id text NOT NULL,
 record_id uuid NOT NULL,
 version integer NOT NULL CHECK (version >= 1),
 title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
 body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 200000),
 source_kind text NOT NULL CHECK (source_kind IN ('manual','document')),
 file_name text CHECK (file_name IS NULL OR char_length(file_name) BETWEEN 1 AND 200),
 media_type text CHECK (media_type IS NULL OR media_type IN ('text/plain','text/markdown',
   'application/vnd.openxmlformats-officedocument.wordprocessingml.document','application/pdf')),
 content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
 created_by uuid NOT NULL REFERENCES bri.auth_principals(principal_id),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id, record_id, version),
 FOREIGN KEY (tenant_id, record_id) REFERENCES bri.library_records(tenant_id, record_id),
 CHECK ((source_kind='document') = (file_name IS NOT NULL AND media_type IS NOT NULL)));
CREATE TABLE bri.library_events (
 tenant_id text NOT NULL,
 event_id uuid NOT NULL DEFAULT gen_random_uuid(),
 record_id uuid NOT NULL,
 version integer NOT NULL,
 action text NOT NULL CHECK (action IN ('created','edited','submitted','approved','rejected','published','withdrawn','archived','restored')),
 actor_principal_id uuid NOT NULL REFERENCES bri.auth_principals(principal_id),
 comment text CHECK (comment IS NULL OR char_length(comment) <= 1000),
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id, event_id),
 FOREIGN KEY (tenant_id, record_id, version) REFERENCES bri.library_versions(tenant_id, record_id, version));
CREATE INDEX library_records_scope ON bri.library_records(tenant_id, scope_node_id, status);
CREATE INDEX library_events_record ON bri.library_events(tenant_id, record_id, occurred_at);
DO $$
DECLARE r text;
BEGIN
 FOREACH r IN ARRAY ARRAY['library_records','library_versions','library_events'] LOOP
   EXECUTE format('ALTER TABLE bri.%I ENABLE ROW LEVEL SECURITY', r);
   EXECUTE format('ALTER TABLE bri.%I FORCE ROW LEVEL SECURITY', r);
   EXECUTE format('REVOKE ALL ON bri.%I FROM PUBLIC', r);
   EXECUTE format('CREATE POLICY tenant_context_isolation ON bri.%I TO bri_app USING (tenant_id = NULLIF(current_setting(''bri.tenant_id'', true), '''')) '
                  'WITH CHECK (tenant_id = NULLIF(current_setting(''bri.tenant_id'', true), ''''))', r);
 END LOOP;
END $$;
GRANT SELECT, INSERT, UPDATE ON bri.library_records TO bri_app;
GRANT SELECT, INSERT ON bri.library_versions, bri.library_events TO bri_app;  -- append-only history
-- A record's identity, owner, unit of origin and creation time never change; only its state moves.
CREATE FUNCTION bri.guard_library_record() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF (NEW.tenant_id,NEW.record_id,NEW.owner_principal_id,NEW.created_at) IS DISTINCT FROM
    (OLD.tenant_id,OLD.record_id,OLD.owner_principal_id,OLD.created_at)
 OR NEW.current_version < OLD.current_version THEN
   RAISE EXCEPTION 'library record identity is immutable' USING ERRCODE='42501';
 END IF;
 NEW.updated_at := clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER library_record_guard BEFORE UPDATE ON bri.library_records FOR EACH ROW EXECUTE FUNCTION bri.guard_library_record();

-- ---------------------------------------------------------------- grants
-- Internal helpers: owner only (reached from the definer functions).
REVOKE ALL ON FUNCTION bri.customer_admin_reader(text,uuid,uuid,text),
 bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid),
 bri.customer_eligible_admins(text),
 bri.customer_role_state(text,text),
 bri.customer_unit_state(text,text),
 bri.admin_change_state(text,text,uuid,text,jsonb,jsonb),
 bri.customer_setup_active(text),
 bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamptz),
 bri.setup_mode_permits(text),
 bri.actor_covers(text,uuid,text),
 bri.admin_change_escalates(text,uuid,text,uuid,text,jsonb),
 bri.customer_admin_request_actor(text,uuid,uuid,text,timestamptz,uuid),
 bri.admin_batch_planned(text,uuid),
 bri.admin_batch_dependencies(text,uuid,text,text,jsonb),
 bri.guard_customer_setup_mode(),
 bri.admin_change_recheck(text,bri.admin_change_requests),
 bri.admin_change_event(text,uuid,uuid,text,uuid),
 bri.admin_change_apply(text,bri.admin_change_requests,uuid,uuid),
 bri.admin_change_housekeeping(text),
 bri.guard_admin_change(),
 bri.guard_library_record() FROM PUBLIC, bri_app;
-- The customer administration API role: requests, decisions, completion of approved account changes, emergency
-- suspension of users and the readers. It cannot change roles, assignments, accounts or structure directly.
REVOKE ALL ON FUNCTION bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid),
 bri.read_customer_modules(uuid,uuid,text,text),
 bri.request_admin_change(text,uuid,uuid,text,timestamptz,text,uuid,text,jsonb,uuid,uuid),
 bri.create_admin_batch(text,uuid,uuid,text,timestamptz,text,uuid),
 bri.submit_admin_batch(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.withdraw_admin_batch(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.decide_admin_changes(text,uuid,uuid,text,timestamptz,uuid[],uuid),
 bri.read_admin_batches(text,uuid,uuid,text),
 bri.set_customer_setup_mode(text,uuid,uuid,text,timestamptz,boolean,uuid),
 bri.read_customer_setup_mode(uuid,uuid,text,text),
 bri.read_customer_setup(text,uuid,uuid,text),
 bri.end_customer_setup(text,uuid,uuid,text,timestamptz,uuid),
 bri.decide_admin_change(text,uuid,uuid,text,timestamptz,uuid,boolean,text,uuid),
 bri.admin_change_account(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.complete_admin_change(text,uuid,uuid,text,timestamptz,uuid,uuid,boolean,text,uuid),
 bri.admin_change_delivery(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.withdraw_admin_change(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.read_admin_changes(text,uuid,uuid,text,integer),
 bri.count_admin_changes_awaiting(text,uuid,uuid,text),
 bri.suspend_customer_member(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.read_customer_people(text,uuid,uuid,text),
 bri.read_customer_roles(text,uuid,uuid,text),
 bri.read_customer_assignments(text,uuid,uuid,text),
 bri.read_customer_admin_audit(text,uuid,uuid,text,integer) FROM PUBLIC, bri_app;
GRANT EXECUTE ON FUNCTION bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid),
 bri.read_customer_modules(uuid,uuid,text,text),
 bri.request_admin_change(text,uuid,uuid,text,timestamptz,text,uuid,text,jsonb,uuid,uuid),
 bri.create_admin_batch(text,uuid,uuid,text,timestamptz,text,uuid),
 bri.submit_admin_batch(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.withdraw_admin_batch(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.decide_admin_changes(text,uuid,uuid,text,timestamptz,uuid[],uuid),
 bri.read_admin_batches(text,uuid,uuid,text),
 bri.set_customer_setup_mode(text,uuid,uuid,text,timestamptz,boolean,uuid),
 bri.read_customer_setup_mode(uuid,uuid,text,text),
 bri.read_customer_setup(text,uuid,uuid,text),
 bri.end_customer_setup(text,uuid,uuid,text,timestamptz,uuid),
 bri.decide_admin_change(text,uuid,uuid,text,timestamptz,uuid,boolean,text,uuid),
 bri.admin_change_account(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.complete_admin_change(text,uuid,uuid,text,timestamptz,uuid,uuid,boolean,text,uuid),
 bri.admin_change_delivery(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.withdraw_admin_change(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.read_admin_changes(text,uuid,uuid,text,integer),
 bri.count_admin_changes_awaiting(text,uuid,uuid,text),
 bri.suspend_customer_member(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.read_customer_people(text,uuid,uuid,text),
 bri.read_customer_roles(text,uuid,uuid,text),
 bri.read_customer_assignments(text,uuid,uuid,text),
 bri.read_customer_admin_audit(text,uuid,uuid,text,integer) TO bri_customer_admin_api;
REVOKE ALL ON FUNCTION bri.customer_role_permissions(), bri.workspace_audit_events() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bri.customer_role_permissions(), bri.workspace_audit_events() TO bri_app, bri_customer_admin_api;
