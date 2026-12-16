-- DB-6: customer workspace foundation (Release 4). Separate extension after 0012. Runs as bri_migrator in one
-- transaction (installer). Requires 0009-0012.
--
-- 1. Platform-controlled customer modules (bri.customer_modules). BRS enables or disables optional modules
--    ('knowledge', 'ai') per customer. No row = disabled, so new and existing customers start with optional modules
--    off. Written only by bri.set_customer_module (platform administrator with authority over the customer and a
--    TOTP verification within 60 minutes); read by the customer's own API sessions (tenant-isolated) and by
--    platform administrators. A module setting grants nobody access to anything: it only switches a module on for
--    the customer's own users, whose access still comes from their own roles.
-- 2. Customer administrator authority. An active, confirmed administrator of an activated customer (membership
--    type 'admin', TOTP within 15 minutes: bri.customer_admin_actor) manages the customer's own:
--      * roles ('cr-' prefix) with permissions from a fixed allowlist of information permissions;
--      * role assignments of members to organisation units, never to themselves (a second administrator must);
--      * members (membership type 'user'): add an existing provider account, suspend, restore.
--    Administrative authority itself is not a permission and gives no access to knowledge, documents or AI.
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
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 IF old_check NOT LIKE '%platform.customer.module_enabled%' THEN
  ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
  EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type IN (%L,%L,%L,%L,%L,%L,%L,%L,%L))',
    old_check,'platform.customer.module_enabled','platform.customer.module_disabled',
    'tenant.member.added','tenant.member.suspended','tenant.member.restored',
    'tenant.role.saved','tenant.role.deleted','tenant.role.assigned','tenant.role.unassigned');
 END IF;
END $$;
CREATE POLICY workspace_foundation_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (event_type NOT IN ('platform.customer.module_enabled','platform.customer.module_disabled',
   'tenant.member.added','tenant.member.suspended','tenant.member.restored',
   'tenant.role.saved','tenant.role.deleted','tenant.role.assigned','tenant.role.unassigned'));
CREATE POLICY workspace_foundation_audit ON bri.security_audit_events FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL
   AND event_type IN ('platform.customer.module_enabled','platform.customer.module_disabled',
     'tenant.member.added','tenant.member.suspended','tenant.member.restored',
     'tenant.role.saved','tenant.role.deleted','tenant.role.assigned','tenant.role.unassigned'));
CREATE POLICY workspace_foundation_audit_read ON bri.security_audit_events FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL);

-- Module changes appear in the existing Platform Administration audit history.
DO $$
DECLARE definition text;
BEGIN
 definition := pg_get_functiondef('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure);
 IF position('platform.customer.module_enabled' IN definition) = 0 THEN
   definition := replace(definition, '''platform.client_admin.onboarding_sent''];',
     '''platform.client_admin.onboarding_sent'',''platform.customer.module_enabled'',''platform.customer.module_disabled''];');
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

-- Roles: app_roles/role_permissions rows with the 'cr-' prefix only; never platform or system roles.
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

CREATE FUNCTION bri.save_customer_role(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 role text, name text, permissions text[], correlation uuid) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 IF role IS NULL OR role !~ '^cr-[a-z0-9][a-z0-9-]{1,40}$' OR name IS NULL OR char_length(btrim(name)) NOT BETWEEN 1 AND 80
 OR name ~ '[[:cntrl:]]' OR permissions IS NULL OR cardinality(permissions) > 10
 OR EXISTS (SELECT FROM unnest(permissions) p(x) WHERE x IS NULL OR NOT x = ANY (bri.customer_role_permissions())) THEN
   RAISE EXCEPTION 'Customer role invalid' USING ERRCODE='22023';
 END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 INSERT INTO bri.app_roles(tenant_id,role_id,display_name) VALUES (t,role,btrim(name))
 ON CONFLICT (tenant_id,role_id) DO UPDATE SET display_name=excluded.display_name;
 DELETE FROM bri.role_permissions r WHERE r.tenant_id=t AND r.role_id=role AND NOT r.permission = ANY (permissions);
 INSERT INTO bri.role_permissions(tenant_id,role_id,permission)
   SELECT DISTINCT t, role, x FROM unnest(permissions) p(x)
   WHERE NOT EXISTS (SELECT FROM bri.role_permissions r WHERE r.tenant_id=t AND r.role_id=role AND r.permission=x);
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,NULL,'tenant.role.saved','success',correlation);
 RETURN role;
END $$;

CREATE FUNCTION bri.delete_customer_role(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 role text, correlation uuid) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 IF role IS NULL OR role NOT LIKE 'cr-%' THEN RAISE EXCEPTION 'Customer role invalid' USING ERRCODE='22023'; END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 IF EXISTS (SELECT FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.role_id=role AND a.status='active') THEN
   RAISE EXCEPTION 'Customer role is still assigned' USING ERRCODE='55006';
 END IF;
 DELETE FROM bri.auth_role_assignments a WHERE a.tenant_id=t AND a.role_id=role;
 DELETE FROM bri.role_permissions r WHERE r.tenant_id=t AND r.role_id=role;
 DELETE FROM bri.app_roles r WHERE r.tenant_id=t AND r.role_id=role;
 IF NOT FOUND THEN RAISE EXCEPTION 'Customer role not found' USING ERRCODE='P0002'; END IF;
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,NULL,'tenant.role.deleted','success',correlation);
END $$;

CREATE FUNCTION bri.assign_customer_role(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 subject uuid, role text, scope text, assign boolean, correlation uuid) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 IF subject IS NULL OR role IS NULL OR role NOT LIKE 'cr-%' OR scope IS NULL OR assign IS NULL THEN
   RAISE EXCEPTION 'Customer role assignment invalid' USING ERRCODE='22023';
 END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 IF subject = actor THEN  -- a second administrator assigns an administrator's own roles
   RAISE EXCEPTION 'Administrators cannot change their own roles' USING ERRCODE='42501';
 END IF;
 IF NOT EXISTS (SELECT FROM bri.auth_tenant_memberships m WHERE m.tenant_id=t AND m.principal_id=subject
                AND m.membership_type IN ('user','admin') AND m.status='active')
 OR NOT EXISTS (SELECT FROM bri.app_roles r WHERE r.tenant_id=t AND r.role_id=role)
 OR NOT EXISTS (SELECT FROM bri.org_nodes n WHERE n.tenant_id=t AND n.node_id=scope) THEN
   RAISE EXCEPTION 'Customer role assignment invalid' USING ERRCODE='22023';
 END IF;
 IF assign THEN
   INSERT INTO bri.auth_role_assignments(tenant_id,principal_id,role_id,scope_node_id,status,assigned_by_principal_id)
   VALUES (t,subject,role,scope,'active',actor)
   ON CONFLICT (tenant_id,principal_id,role_id,scope_node_id) DO UPDATE
     SET status='active', assigned_by_principal_id=excluded.assigned_by_principal_id, assigned_at=clock_timestamp()
     WHERE bri.auth_role_assignments.status<>'active';
 ELSE
   UPDATE bri.auth_role_assignments a SET status='revoked'
   WHERE a.tenant_id=t AND a.principal_id=subject AND a.role_id=role AND a.scope_node_id=scope AND a.status='active';
 END IF;
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,subject,CASE WHEN assign THEN 'tenant.role.assigned' ELSE 'tenant.role.unassigned' END,'success',correlation);
END $$;

-- Members (membership type 'user'). The API creates or finds the provider account first (bri.authorise_customer_member),
-- then binds it here. Members are active immediately; signing in still requires their own password and authenticator.
CREATE POLICY customer_member_principal ON bri.auth_principals FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='active' AND deletion_requested_at IS NULL);
CREATE POLICY customer_member_principal_read ON bri.auth_principals FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY customer_member_identity ON bri.auth_identity_links FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='active' AND provider_type='native' AND auth_subject=auth_user_id::text);
CREATE POLICY customer_member_membership ON bri.auth_tenant_memberships FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND membership_type='user' AND status='active' AND NOT emergency_admin);
CREATE POLICY customer_member_membership_status ON bri.auth_tenant_memberships FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND membership_type='user' AND status IN ('active','suspended'))
 WITH CHECK (session_user='bri_customer_admin_api' AND membership_type='user' AND status IN ('active','suspended'));

CREATE FUNCTION bri.authorise_customer_member(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 mailbox text, correlation uuid) RETURNS uuid
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; existing uuid;
BEGIN
 IF mailbox IS NULL OR mailbox !~ '^[^@[:space:]]+@[^@[:space:]]+$' OR length(mailbox) > 254 THEN
   RAISE EXCEPTION 'Customer member invalid' USING ERRCODE='22023';
 END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 SELECT a.auth_user_id INTO existing FROM bri_iam_owner.customer_accounts_by_mailbox(ARRAY[mailbox]) a;
 IF existing IS NOT NULL AND (existing=uid OR EXISTS (SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id=existing
      OR (i.auth_issuer=issuer AND i.auth_subject=existing::text))) THEN
   RAISE EXCEPTION 'Customer identity binding unavailable or already assigned' USING ERRCODE='23505';
 END IF;
 RETURN existing;  -- NULL: the API creates the provider account
END $$;

CREATE FUNCTION bri.add_customer_member(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 account uuid, mailbox text, correlation uuid) RETURNS uuid
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; created uuid;
BEGIN
 IF account IS NULL OR mailbox IS NULL OR account=uid THEN RAISE EXCEPTION 'Customer member invalid' USING ERRCODE='22023'; END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 PERFORM bri.lock_user_provisioning_governance();
 IF bri_iam_owner.customer_identity_matches(account,mailbox) IS DISTINCT FROM true
 OR EXISTS (SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id=account
            OR (i.auth_issuer=issuer AND i.auth_subject=account::text)
            OR (i.provider_issuer=issuer AND i.provider_subject=account::text)) THEN
   RAISE EXCEPTION 'Customer identity binding unavailable or already assigned' USING ERRCODE='23505';
 END IF;
 INSERT INTO bri.auth_principals(status) VALUES ('active') RETURNING principal_id INTO STRICT created;
 INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject)
 VALUES (account,created,issuer,account::text,'native',issuer,account::text);
 INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status) VALUES (t,created,'user','active');
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,created,'tenant.member.added','success',correlation);
 RETURN created;
END $$;

CREATE FUNCTION bri.set_customer_member_status(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 subject uuid, suspend boolean, correlation uuid) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid;
BEGIN
 IF subject IS NULL OR suspend IS NULL THEN RAISE EXCEPTION 'Customer member invalid' USING ERRCODE='22023'; END IF;
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 UPDATE bri.auth_tenant_memberships m SET status=CASE WHEN suspend THEN 'suspended' ELSE 'active' END, status_changed_at=clock_timestamp()
 WHERE m.tenant_id=t AND m.principal_id=subject AND m.membership_type='user'
   AND m.status=CASE WHEN suspend THEN 'active' ELSE 'suspended' END;
 IF NOT FOUND THEN RAISE EXCEPTION 'Customer member status unchanged' USING ERRCODE='55000'; END IF;
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,subject,CASE WHEN suspend THEN 'tenant.member.suspended' ELSE 'tenant.member.restored' END,'success',correlation);
 RETURN CASE WHEN suspend THEN 'suspended' ELSE 'active' END;
END $$;

-- One member's provider account, for resending onboarding or a new temporary password (members only, and only
-- while the account has not set its own password).
CREATE FUNCTION bri.customer_member_account(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 subject uuid, correlation uuid) RETURNS TABLE(auth_user_id uuid, mailbox text, first_name text, last_name text,
 password_change_required boolean, last_sign_in_at timestamptz, customer_name text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; account uuid;
BEGIN
 actor := bri.customer_admin_writer(t, uid, sid, issuer, totp, correlation);
 SELECT i.auth_user_id INTO account FROM bri.auth_identity_links i JOIN bri.auth_tenant_memberships m USING(principal_id)
 WHERE i.principal_id=subject AND m.tenant_id=t AND m.membership_type='user' AND m.status='active'
   AND i.status='active' AND i.provider_type='native' AND i.auth_issuer=issuer;
 IF account IS NULL THEN RAISE EXCEPTION 'Customer member not found' USING ERRCODE='P0002'; END IF;
 RETURN QUERY SELECT a.auth_user_id, a.mailbox, a.first_name, a.last_name, a.password_change_required, a.last_sign_in_at,
   (SELECT x.display_name FROM bri.tenants x WHERE x.tenant_id=t)
   FROM bri_iam_owner.customer_account_states(ARRAY[account]) a;
END $$;

-- Administrator view: members, roles, assignments, structure.
CREATE FUNCTION bri.read_customer_people(t text, uid uuid, sid uuid, issuer text)
 RETURNS TABLE(principal_id uuid, membership_type text, status text, mailbox text, first_name text, last_name text,
               invited_at timestamptz, email_confirmed_at timestamptz, last_sign_in_at timestamptz,
               password_change_required boolean, is_self boolean)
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
   WHERE m.tenant_id=t AND m.membership_type IN ('user','admin') AND m.status IN ('pending','active','suspended'))
 SELECT p.pid, p.mtype, p.mstatus, a.mailbox, a.first_name, a.last_name, a.invited_at, a.email_confirmed_at,
        a.last_sign_in_at, a.password_change_required, p.pid=actor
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
 RETURNS TABLE(event_id uuid, occurred_at timestamptz, event_type text, outcome text, actor_principal_id uuid, subject_principal_id uuid)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF bri.customer_admin_reader(t, uid, sid, issuer) IS NULL OR page_limit NOT BETWEEN 1 AND 200 THEN
   RAISE EXCEPTION 'Customer administration denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT e.event_id, e.occurred_at, e.event_type, e.outcome, e.actor_principal_id, e.subject_principal_id
 FROM bri.security_audit_events e
 WHERE e.tenant_id=t AND (e.event_type LIKE 'tenant.member.%' OR e.event_type LIKE 'tenant.role.%'
   OR e.event_type IN ('platform.customer.module_enabled','platform.customer.module_disabled','platform.client.activated',
                       'tenant.client_admin.confirmed','platform.client_admin.prepared','platform.client_admin.suspended'))
 ORDER BY e.occurred_at DESC, e.event_id DESC LIMIT page_limit;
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
REVOKE ALL ON FUNCTION bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid),
 bri.read_customer_modules(uuid,uuid,text,text),
 bri.customer_admin_reader(text,uuid,uuid,text),
 bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid),
 bri.save_customer_role(text,uuid,uuid,text,timestamptz,text,text,text[],uuid),
 bri.delete_customer_role(text,uuid,uuid,text,timestamptz,text,uuid),
 bri.assign_customer_role(text,uuid,uuid,text,timestamptz,uuid,text,text,boolean,uuid),
 bri.authorise_customer_member(text,uuid,uuid,text,timestamptz,text,uuid),
 bri.add_customer_member(text,uuid,uuid,text,timestamptz,uuid,text,uuid),
 bri.set_customer_member_status(text,uuid,uuid,text,timestamptz,uuid,boolean,uuid),
 bri.customer_member_account(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.read_customer_people(text,uuid,uuid,text),
 bri.read_customer_roles(text,uuid,uuid,text),
 bri.read_customer_assignments(text,uuid,uuid,text),
 bri.read_customer_admin_audit(text,uuid,uuid,text,integer),
 bri.guard_library_record() FROM PUBLIC, bri_app;
GRANT EXECUTE ON FUNCTION bri.set_customer_module(text,uuid,uuid,text,timestamptz,text,boolean,uuid),
 bri.read_customer_modules(uuid,uuid,text,text),
 bri.save_customer_role(text,uuid,uuid,text,timestamptz,text,text,text[],uuid),
 bri.delete_customer_role(text,uuid,uuid,text,timestamptz,text,uuid),
 bri.assign_customer_role(text,uuid,uuid,text,timestamptz,uuid,text,text,boolean,uuid),
 bri.authorise_customer_member(text,uuid,uuid,text,timestamptz,text,uuid),
 bri.add_customer_member(text,uuid,uuid,text,timestamptz,uuid,text,uuid),
 bri.set_customer_member_status(text,uuid,uuid,text,timestamptz,uuid,boolean,uuid),
 bri.customer_member_account(text,uuid,uuid,text,timestamptz,uuid,uuid),
 bri.read_customer_people(text,uuid,uuid,text),
 bri.read_customer_roles(text,uuid,uuid,text),
 bri.read_customer_assignments(text,uuid,uuid,text),
 bri.read_customer_admin_audit(text,uuid,uuid,text,integer) TO bri_customer_admin_api;
REVOKE ALL ON FUNCTION bri.customer_role_permissions() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bri.customer_role_permissions() TO bri_app, bri_customer_admin_api;
