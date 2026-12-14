-- DEMO-09 customer lifecycle extension: create customer, administrator
-- self-confirmation, customer activation.
-- Separate extension. Never bundle with the accepted initial-preparation
-- manifest (b7dd8389...) or the 0005 directory extension. Requires 0004 and 0005.
-- Callable only through the dedicated bri_customer_admin_api login, after the
-- API has verified the exact provider bearer (aal2, live verified TOTP factor).
-- DEMO-14 A5: a PUBLIC-only grant on a provider extension relation in a schema the login cannot use is not a BRI
-- privilege (docs/demo14-provider-public-objects.md). Every other relation privilege still fails verification.
DO $$ BEGIN
 IF to_regprocedure('bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)') IS NULL
 OR to_regprocedure('bri.read_platform_customers(uuid,uuid,text,text)') IS NULL THEN
   RAISE EXCEPTION 'Customer lifecycle requires the accepted preparation and directory extensions';
 END IF;
END $$;

-- Audit vocabulary: tenant creation already exists; add the two new transitions.
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
 EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type IN (%L,%L))',
   old_check,'platform.client.activated','tenant.client_admin.confirmed');
END $$;
CREATE POLICY customer_lifecycle_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (event_type NOT IN ('platform.tenant.created','platform.client.activated','tenant.client_admin.confirmed'));

-- Narrow owner write policies, effective only inside the dedicated login's calls.
CREATE POLICY customer_create_tenant ON bri.tenants FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api');
CREATE POLICY customer_create_root ON bri.org_nodes FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND node_type='root' AND parent_node_id IS NULL);
CREATE POLICY customer_create_role ON bri.app_roles FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND role_id='platform-customer-administration');
CREATE POLICY customer_create_permission ON bri.role_permissions FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND role_id='platform-customer-administration'
             AND permission='platform:client_admin:manage');
CREATE POLICY customer_create_policy ON bri.tenant_admin_policies FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND min_emergency_admins=2);
CREATE POLICY customer_create_platform_membership ON bri.auth_tenant_memberships FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND membership_type='platform_superadmin' AND status='active' AND NOT emergency_admin);
CREATE POLICY customer_create_platform_assignment ON bri.auth_role_assignments FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND role_id='platform-customer-administration' AND status='active');
CREATE POLICY customer_confirm_principal ON bri.auth_principals FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND status='pending')
 WITH CHECK (session_user='bri_customer_admin_api' AND status='active' AND deletion_requested_at IS NULL);
CREATE POLICY customer_confirm_membership ON bri.auth_tenant_memberships FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND membership_type='admin' AND status='pending')
 WITH CHECK (session_user='bri_customer_admin_api' AND membership_type='admin' AND status='active' AND NOT emergency_admin);
CREATE POLICY customer_lifecycle_audit ON bri.security_audit_events FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api'
             AND event_type IN ('platform.tenant.created','platform.client.activated','tenant.client_admin.confirmed'));
CREATE POLICY customer_lifecycle_audit_read ON bri.security_audit_events FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND event_type='platform.client_admin.prepared');

-- Private: the same platform actor proof as bri.prepare_initial_customer_admins
-- (native identity, active principal and grant, live unexpired session, TOTP
-- within 15 minutes, no pending credential operation, known provider issuer).
CREATE FUNCTION bri.customer_lifecycle_actor(uid uuid, sid uuid, issuer text, totp timestamptz)
 RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate uuid; actor uuid; checked timestamptz;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR uid IS NULL OR sid IS NULL OR issuer IS NULL OR totp IS NULL THEN
   RAISE EXCEPTION 'Customer lifecycle denied' USING ERRCODE='42501';
 END IF;
 SELECT i.principal_id INTO candidate FROM bri.auth_identity_links i
 JOIN bri.platform_superadmins g USING(principal_id)
 WHERE i.auth_user_id=uid AND i.auth_issuer=issuer AND i.status='active' AND g.status='active';
 IF candidate IS NULL THEN RAISE EXCEPTION 'Customer lifecycle denied' USING ERRCODE='42501'; END IF;
 PERFORM bri.lock_session_guard(candidate);
 checked := clock_timestamp();
 SELECT i.principal_id INTO actor FROM bri.auth_identity_links i
 JOIN bri.auth_principals p USING(principal_id)
 JOIN bri.platform_superadmins g USING(principal_id)
 JOIN bri.auth_sessions s USING(auth_user_id,principal_id)
 WHERE i.principal_id=candidate AND i.auth_user_id=uid AND s.session_id=sid AND i.status='active' AND i.provider_type='native'
   AND i.auth_issuer=issuer AND i.auth_subject=uid::text AND p.status='active' AND p.deletion_requested_at IS NULL
   AND g.status='active' AND s.revoked_at IS NULL AND s.started_at<=checked
   AND checked<least(s.expires_at,s.started_at+interval '8 hours')
   AND totp>checked-interval '15 minutes' AND totp<=checked
   AND NOT EXISTS(SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL)
   AND EXISTS(SELECT FROM bri.provider_event_source e WHERE e.issuer=i.auth_issuer);
 IF actor IS NULL THEN RAISE EXCEPTION 'Customer lifecycle denied' USING ERRCODE='42501'; END IF;
 RETURN actor;
END $$;

-- 1. Create customer: tenant, single organisational root, two-administrator
-- policy, and exact customer-root platform authority for the acting platform
-- administrator (platform:client_admin:manage only; no knowledge permission).
CREATE FUNCTION bri.create_platform_customer(t text, name text, sector text, root_name text,
 uid uuid, sid uuid, issuer text, totp timestamptz, correlation uuid)
 RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR correlation IS NULL OR t IS NULL OR t !~ '^tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$' OR t ~ '--'
 OR name IS NULL OR length(btrim(name)) NOT BETWEEN 2 AND 120 OR name ~ '[[:cntrl:]\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ufff9-\ufffb\U000e0000-\U000e007f]'
 OR sector IS NULL OR length(btrim(sector)) NOT BETWEEN 2 AND 60 OR sector ~ '[[:cntrl:]\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ufff9-\ufffb\U000e0000-\U000e007f]'
 OR root_name IS NULL OR length(btrim(root_name)) NOT BETWEEN 2 AND 120 OR root_name ~ '[[:cntrl:]\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ufff9-\ufffb\U000e0000-\U000e007f]' THEN
   RAISE EXCEPTION 'Customer creation denied' USING ERRCODE='42501';
 END IF;
 -- Attribution for on_security_binding_change comes only from this call.
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 PERFORM bri.lock_user_provisioning_governance();
 actor := bri.customer_lifecycle_actor(uid,sid,issuer,totp);
 IF EXISTS (SELECT FROM bri.tenants WHERE tenant_id=t) THEN
   RAISE EXCEPTION 'Customer already exists' USING ERRCODE='23505';
 END IF;
 INSERT INTO bri.tenants(tenant_id,display_name,sector) VALUES(t,btrim(name),btrim(sector));
 INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name,parent_node_id) VALUES(t,'root','root',btrim(root_name),NULL);
 INSERT INTO bri.tenant_admin_policies(tenant_id,min_emergency_admins) VALUES(t,2);
 INSERT INTO bri.app_roles(tenant_id,role_id,display_name) VALUES(t,'platform-customer-administration','Platform customer administration');
 INSERT INTO bri.role_permissions(tenant_id,role_id,permission) VALUES(t,'platform-customer-administration','platform:client_admin:manage');
 INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status) VALUES(t,actor,'platform_superadmin','active');
 INSERT INTO bri.auth_role_assignments(tenant_id,principal_id,role_id,scope_node_id,status,assigned_by_principal_id)
  VALUES(t,actor,'platform-customer-administration','root','active',actor);
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
  VALUES(t,actor,actor,'platform.tenant.created','success',correlation);
 PERFORM set_config('bri.auth_user_id','',true), set_config('bri.correlation_id','',true);
 RETURN t;
END $$;

-- 2. Administrator self-confirmation. The TARGET account, after its own
-- password + TOTP sign-in, activates only its own platform-prepared pending
-- administrator membership. Every confirmation (also after activation) records
-- a fresh 15-minute eligibility observation from the API's live provider proof.
-- It never creates identities, never touches other principals or tenants, and
-- grants no role or knowledge permission.
CREATE FUNCTION bri.confirm_customer_administrator(uid uuid, issuer text, totp timestamptz, correlation uuid)
 RETURNS TABLE(tenant_id text, principal_id uuid, first_confirmation boolean)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE subject uuid; t text; checked timestamptz; first boolean := false;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR uid IS NULL OR issuer IS NULL OR totp IS NULL OR correlation IS NULL
 OR NOT EXISTS (SELECT FROM bri.provider_event_source e WHERE e.issuer=$2) THEN
   RAISE EXCEPTION 'Administrator confirmation denied' USING ERRCODE='42501';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 PERFORM bri.lock_user_provisioning_governance();
 SELECT i.principal_id, m.tenant_id INTO subject, t FROM bri.auth_identity_links i
 JOIN bri.auth_principals p USING(principal_id)
 JOIN bri.auth_tenant_memberships m USING(principal_id)
 WHERE i.auth_user_id=uid AND i.auth_issuer=$2 AND i.auth_subject=uid::text AND i.provider_type='native'
   AND i.status='active' AND p.deletion_requested_at IS NULL AND p.status IN ('pending','active')
   AND m.membership_type='admin' AND m.status IN ('pending','active') AND NOT m.emergency_admin
   AND NOT EXISTS (SELECT FROM bri.platform_superadmins s WHERE s.principal_id=i.principal_id)
   AND EXISTS (SELECT FROM bri.security_audit_events a WHERE a.tenant_id=m.tenant_id AND a.subject_principal_id=i.principal_id
               AND a.event_type='platform.client_admin.prepared' AND a.outcome='success');
 IF subject IS NULL OR (SELECT count(*) FROM bri.auth_tenant_memberships x WHERE x.principal_id=subject)<>1
 OR EXISTS (SELECT FROM bri.auth_identity_links o WHERE o.principal_id=subject AND o.auth_user_id<>uid) THEN
   RAISE EXCEPTION 'Administrator confirmation denied' USING ERRCODE='42501';
 END IF;
 PERFORM bri.lock_session_guard(subject);
 checked := clock_timestamp();
 IF totp<=checked-interval '15 minutes' OR totp>checked
 OR EXISTS (SELECT FROM bri.session_guards g WHERE g.principal_id=subject
            AND (totp<=g.latest_provider_change OR totp<=g.primary_after))
 OR EXISTS (SELECT FROM bri.credential_operations c WHERE c.principal_id=subject AND c.confirmed_at IS NULL) THEN
   RAISE EXCEPTION 'Administrator confirmation denied' USING ERRCODE='42501';
 END IF;
 UPDATE bri.auth_principals p SET status='active', status_changed_at=checked WHERE p.principal_id=subject AND p.status='pending';
 IF FOUND THEN first := true; END IF;
 UPDATE bri.auth_tenant_memberships m SET status='active', status_changed_at=checked
  WHERE m.principal_id=subject AND m.tenant_id=t AND m.membership_type='admin' AND m.status='pending';
 IF FOUND THEN first := true; END IF;
 -- Evidence time is the provider TOTP time, so any later provider negative supersedes it
 -- (0007: eligibility then persists until a negative or a credential change.)
 PERFORM bri.record_client_totp_observation(t,subject,uid,$2,totp,totp+interval '15 minutes');
 IF first THEN
   INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
    VALUES(t,subject,subject,'tenant.client_admin.confirmed','success',correlation);
 END IF;
 PERFORM set_config('bri.auth_user_id','',true), set_config('bri.correlation_id','',true);
 RETURN QUERY SELECT t, subject, first;
END $$;

-- 3. Activation: exact customer-root platform authority, then the existing
-- immutable bri.client_activation guard enforces the eligible minimum.
CREATE FUNCTION bri.activate_platform_customer(t text, uid uuid, sid uuid, issuer text, totp timestamptz, correlation uuid)
 RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR t IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Customer activation denied' USING ERRCODE='42501';
 END IF;
 PERFORM bri.lock_user_provisioning_governance();
 actor := bri.customer_lifecycle_actor(uid,sid,issuer,totp);
 IF NOT EXISTS (
   SELECT FROM bri.auth_tenant_memberships m JOIN bri.auth_role_assignments a USING(tenant_id,principal_id)
   JOIN bri.role_permissions r USING(tenant_id,role_id)
   JOIN bri.org_nodes n ON (n.tenant_id,n.node_id)=(a.tenant_id,a.scope_node_id)
   WHERE m.principal_id=actor AND m.tenant_id=t AND m.membership_type='platform_superadmin'
     AND m.status='active' AND a.status='active' AND n.parent_node_id IS NULL AND n.node_type='root'
     AND r.permission='platform:client_admin:manage'
     AND NOT EXISTS (SELECT FROM bri.org_nodes other WHERE other.tenant_id=t AND other.parent_node_id IS NULL AND other.node_id<>n.node_id))
 OR EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN
   RAISE EXCEPTION 'Customer activation denied' USING ERRCODE='42501';
 END IF;
 -- bri.governance_actor(t) reads these transaction-local settings.
 PERFORM set_config('bri.tenant_id',t,true);
 PERFORM set_config('bri.auth_user_id',uid::text,true);
 INSERT INTO bri.client_activation(tenant_id,activated_by) VALUES(t,actor);
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
  VALUES(t,actor,actor,'platform.client.activated','success',correlation);
 PERFORM set_config('bri.tenant_id','',true);
 PERFORM set_config('bri.auth_user_id','',true);
END $$;

REVOKE ALL ON FUNCTION bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz),
 bri.create_platform_customer(text,text,text,text,uuid,uuid,text,timestamptz,uuid),
 bri.confirm_customer_administrator(uuid,text,timestamptz,uuid),
 bri.activate_platform_customer(text,uuid,uuid,text,timestamptz,uuid) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri.create_platform_customer(text,text,text,text,uuid,uuid,text,timestamptz,uuid),
 bri.confirm_customer_administrator(uuid,text,timestamptz,uuid),
 bri.activate_platform_customer(text,uuid,uuid,text,timestamptz,uuid) TO bri_customer_admin_api;

-- Future bri_migrator functions are not executable by PUBLIC unless granted
-- explicitly (the dedicated login must never inherit new ones). PostgreSQL can
-- only remove the global PUBLIC default globally, not per schema. Later
-- migrations must GRANT EXECUTE to bri_app where needed (fails closed otherwise).
ALTER DEFAULT PRIVILEGES FOR ROLE bri_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Effective ACL readback for the whole dedicated login after this extension.
-- The same check is db/iam_changes/0006_customer_lifecycle_readback.sql: run it
-- after EVERY later migration (installer/CI), not only here.
DO $$
DECLARE admin_role name := 'bri_customer_admin_api'; allowed oid[] := ARRAY[
 'bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)'::regprocedure,
 'bri.read_platform_customers(uuid,uuid,text,text)'::regprocedure,
 'bri.create_platform_customer(text,text,text,text,uuid,uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)'::regprocedure,
 'bri.activate_platform_customer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure]::oid[];
BEGIN
 IF pg_has_role('bri_app',admin_role,'MEMBER')
 OR EXISTS (SELECT FROM unnest(allowed) f WHERE has_function_privilege('bri_app',f,'EXECUTE') OR NOT has_function_privilege(admin_role,f,'EXECUTE'))
 OR has_function_privilege('bri_app','bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)'::regprocedure,'EXECUTE')
 OR has_function_privilege(admin_role,'bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)'::regprocedure,'EXECUTE')
 OR EXISTS (SELECT FROM pg_auth_members m WHERE (m.member=admin_role::regrole OR m.roleid=admin_role::regrole)
   -- Only the provider-managed creator edge is allowed (see docs/demo14-provider-role-edge.md).
   AND NOT coalesce(m.roleid=admin_role::regrole AND m.member=(SELECT oid FROM pg_roles WHERE rolname='postgres') AND m.grantor=(SELECT oid FROM pg_roles WHERE rolname='supabase_admin') AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option,false))
 OR EXISTS (SELECT FROM pg_roles WHERE rolname=admin_role AND
    (NOT rolcanlogin OR rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
 OR EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND c.relkind IN ('r','p','v','m','f')
      AND (has_any_column_privilege(admin_role,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')
           OR has_table_privilege(admin_role,c.oid,'DELETE,TRUNCATE,TRIGGER'))
      AND NOT (n.nspname !~ '^bri' AND NOT has_schema_privilege(admin_role,n.oid,'USAGE')
             AND EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_class'::regclass AND d.objid=c.oid
                         AND d.refclassid='pg_extension'::regclass AND d.deptype='e')
             AND NOT EXISTS (SELECT FROM aclexplode(c.relacl) x WHERE x.grantee=admin_role::regrole::oid)
             AND NOT EXISTS (SELECT FROM pg_attribute a, aclexplode(a.attacl) x
                             WHERE a.attrelid=c.oid AND x.grantee=admin_role::regrole::oid)))
 OR EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND p.oid<>ALL(allowed)
      AND has_schema_privilege(admin_role,n.oid,'USAGE') AND has_function_privilege(admin_role,p.oid,'EXECUTE'))
 OR EXISTS (SELECT FROM pg_proc WHERE oid=ANY(allowed) AND (NOT prosecdef OR pg_get_userbyid(proowner)<>'bri_migrator'))
 THEN RAISE EXCEPTION 'Customer lifecycle effective ACL verification failed'; END IF;
END $$;
