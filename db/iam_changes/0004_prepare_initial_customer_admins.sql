-- Explicit IAM extension; never bundled with ingestion or auto-discovered.
-- Permanent server-only operation login, no password in the migration.
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles role_entry WHERE rolname='bri_customer_admin_api' AND rolcanlogin
    AND NOT (rolsuper OR rolinherit OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
    AND NOT EXISTS (SELECT FROM pg_auth_members m WHERE (m.member=role_entry.oid OR m.roleid=role_entry.oid)
      AND NOT coalesce(m.roleid=role_entry.oid AND m.member=(SELECT oid FROM pg_roles WHERE rolname='postgres') AND m.grantor=(SELECT oid FROM pg_roles WHERE rolname='supabase_admin') AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option,false))) THEN
  RAISE EXCEPTION 'Restricted customer administration login required';
 END IF;
END $$;
CREATE POLICY customer_prepare_source ON bri.provider_event_source FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY customer_prepare_principal ON bri.auth_principals FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='pending' AND deletion_requested_at IS NULL);
CREATE POLICY customer_prepare_identity ON bri.auth_identity_links FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='active' AND provider_type='native' AND auth_subject=auth_user_id::text);
CREATE POLICY customer_prepare_membership ON bri.auth_tenant_memberships FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND status='pending' AND membership_type='admin' AND NOT emergency_admin);
-- The existing org_nodes statement trigger already takes the governance fence.
CREATE FUNCTION bri.guard_customer_admin_root() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE old_tenant text; new_tenant text;
BEGIN
 IF TG_OP='UPDATE' AND (OLD.tenant_id,OLD.node_id,OLD.node_type,OLD.parent_node_id IS NULL)
    IS NOT DISTINCT FROM (NEW.tenant_id,NEW.node_id,NEW.node_type,NEW.parent_node_id IS NULL) THEN RETURN NEW; END IF;
 IF TG_OP<>'INSERT' AND OLD.parent_node_id IS NULL THEN old_tenant:=OLD.tenant_id; END IF;
 IF TG_OP<>'DELETE' AND NEW.parent_node_id IS NULL THEN new_tenant:=NEW.tenant_id; END IF;
 IF EXISTS (SELECT FROM bri.auth_role_assignments a JOIN bri.role_permissions r USING(tenant_id,role_id)
    WHERE a.tenant_id IN (old_tenant,new_tenant) AND r.permission='platform:client_admin:manage') THEN
   RAISE EXCEPTION 'Customer administration root topology is protected' USING ERRCODE='42501';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION bri.guard_customer_admin_root() FROM PUBLIC,bri_app;
CREATE TRIGGER customer_admin_root_topology BEFORE INSERT OR UPDATE OR DELETE ON bri.org_nodes
FOR EACH ROW WHEN (current_user='bri_app') EXECUTE FUNCTION bri.guard_customer_admin_root();
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
 EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type=%L)',
   old_check,'platform.client_admin.prepared');
END $$;
CREATE POLICY customer_prepare_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (event_type <> 'platform.client_admin.prepared');

CREATE FUNCTION bri.prepare_initial_customer_admins(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 first_uid uuid, first_mailbox text, second_uid uuid, second_mailbox text, correlation uuid)
 RETURNS uuid[] LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; candidate_actor uuid; target uuid; pending_principal uuid; results uuid[] := '{}'; checked timestamptz;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR t IS NULL OR issuer IS NULL OR correlation IS NULL OR first_uid IS NULL OR second_uid IS NULL
 OR first_uid=second_uid OR first_uid=uid OR second_uid=uid OR first_mailbox IS NULL OR second_mailbox IS NULL
 OR lower(first_mailbox)=lower(second_mailbox) THEN
   RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
 END IF;
 PERFORM bri.lock_user_provisioning_governance();
 SELECT i.principal_id INTO candidate_actor FROM bri.auth_identity_links i
 JOIN bri.platform_superadmins g USING(principal_id)
 WHERE i.auth_user_id=uid AND i.auth_issuer=issuer AND i.status='active' AND g.status='active';
 IF candidate_actor IS NULL THEN
   RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
 END IF;
 PERFORM bri.lock_session_guard(candidate_actor);
 checked := clock_timestamp();
 SELECT i.principal_id INTO actor FROM bri.auth_identity_links i
 JOIN bri.auth_principals p USING(principal_id)
 JOIN bri.platform_superadmins g USING(principal_id)
 JOIN bri.auth_sessions s USING(auth_user_id,principal_id)
 WHERE i.principal_id=candidate_actor AND i.auth_user_id=uid AND s.session_id=sid AND i.status='active' AND i.provider_type='native'
   AND i.auth_issuer=issuer AND i.auth_subject=uid::text AND p.status='active' AND p.deletion_requested_at IS NULL
   AND g.status='active' AND s.revoked_at IS NULL AND s.started_at<=checked
   AND checked<least(s.expires_at,s.started_at+interval '8 hours')
   AND totp>checked-interval '15 minutes' AND totp<=checked
   AND NOT EXISTS(SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL)
   AND EXISTS(SELECT FROM bri.provider_event_source e WHERE e.issuer=i.auth_issuer);
 IF actor IS NULL OR NOT EXISTS (
   SELECT FROM bri.auth_tenant_memberships m JOIN bri.auth_role_assignments a USING(tenant_id,principal_id)
   JOIN bri.role_permissions r USING(tenant_id,role_id)
   JOIN bri.org_nodes n ON (n.tenant_id,n.node_id)=(a.tenant_id,a.scope_node_id)
   WHERE m.principal_id=actor AND m.tenant_id=t AND m.membership_type='platform_superadmin'
     AND m.status='active' AND a.status='active' AND n.parent_node_id IS NULL AND n.node_type='root'
     AND r.permission='platform:client_admin:manage'
     AND NOT EXISTS (SELECT FROM bri.org_nodes other WHERE other.tenant_id=t AND other.parent_node_id IS NULL AND other.node_id<>n.node_id)
 ) OR NOT EXISTS (SELECT FROM bri.tenant_admin_policies a WHERE a.tenant_id=t AND a.min_emergency_admins=2)
 OR EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t)
 OR EXISTS (SELECT FROM bri.auth_tenant_memberships m WHERE m.tenant_id=t AND m.membership_type='admin') THEN
   RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
 END IF;
 IF bri_iam_owner.customer_identity_matches(first_uid,first_mailbox) IS DISTINCT FROM true
 OR bri_iam_owner.customer_identity_matches(second_uid,second_mailbox) IS DISTINCT FROM true
 OR EXISTS(SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id IN (first_uid,second_uid)
            OR (i.auth_issuer=issuer AND i.auth_subject IN (first_uid::text,second_uid::text))
            OR (i.provider_issuer=issuer AND i.provider_subject IN (first_uid::text,second_uid::text))) THEN
   RAISE EXCEPTION 'Customer identity binding unavailable or already assigned' USING ERRCODE='23505';
 END IF;
 FOREACH target IN ARRAY ARRAY[first_uid,second_uid] LOOP
   INSERT INTO bri.auth_principals(status) VALUES('pending') RETURNING principal_id INTO STRICT pending_principal;
   INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject)
    VALUES(target,pending_principal,issuer,target::text,'native',issuer,target::text);
   INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status)
    VALUES(t,pending_principal,'admin','pending');
   INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
    VALUES(t,actor,pending_principal,'platform.client_admin.prepared','success',correlation);
   results := array_append(results,pending_principal);
 END LOOP;
 RETURN results;
END $$;
-- The dedicated backend verifies the exact provider bearer before this call.
REVOKE ALL ON FUNCTION bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid) FROM PUBLIC,bri_app;
GRANT USAGE ON SCHEMA bri TO bri_customer_admin_api;
GRANT EXECUTE ON FUNCTION bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid) TO bri_customer_admin_api;
