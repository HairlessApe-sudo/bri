-- DEMO-14 Release 1 permanent correction: platform authority and customer membership are separate domains.
-- Separate extension after 0009. Requires 0004-0008. Runs as bri_migrator in one transaction (installer).
--  * Creating a customer no longer makes the platform administrator a member of it (no membership, no role
--    assignment), so it no longer ends the administrator's sessions (0008 binding triggers stay unchanged
--    for every real access change: revocation, suspension, credential change).
--  * Platform customer-administration authority (preparation, activation, suspension, recovery) comes from the
--    active platform grant itself, limited to customers created through the platform lifecycle (marker: the
--    customer's 'platform-customer-administration' role definition holding platform:client_admin:manage, which
--    no account is assigned) and to an intact single organisational root. It never grants customer knowledge,
--    documents, operational data or AI access: nothing here touches those permissions.
--  * Existing automatically generated creator memberships/assignments are retired (deleted); the 0008 triggers
--    record 'auth.access.changed' and session revocations, and every earlier audit event is kept.
DO $$ BEGIN
 IF to_regprocedure('bri.customer_platform_authority(text,uuid)') IS NULL
 OR to_regprocedure('bri.activate_platform_customer(text,uuid,uuid,text,timestamptz,uuid)') IS NULL
 OR to_regprocedure('bri.read_platform_customer_profiles(uuid,uuid,text,text)') IS NULL
 OR session_user <> 'bri_migrator' OR current_setting('transaction_isolation') <> 'read committed' THEN
   RAISE EXCEPTION 'Platform customer authority requires 0004-0009, bri_migrator and read committed';
 END IF;
END $$;

-- 1. Authority from the platform grant (no customer membership).
CREATE OR REPLACE FUNCTION bri.customer_platform_authority(t text, actor uuid) RETURNS boolean
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS (SELECT FROM bri.platform_superadmins g JOIN bri.auth_principals p USING(principal_id)
                WHERE g.principal_id=actor AND g.status='active' AND p.status='active' AND p.deletion_requested_at IS NULL)
    AND EXISTS (SELECT FROM bri.role_permissions r WHERE r.tenant_id=t AND r.role_id='platform-customer-administration'
                AND r.permission='platform:client_admin:manage')
    AND (SELECT count(*) FROM bri.org_nodes n WHERE n.tenant_id=t AND n.parent_node_id IS NULL AND n.node_type='root')=1
    AND NOT EXISTS (SELECT FROM bri.org_nodes n WHERE n.tenant_id=t AND n.parent_node_id IS NULL AND n.node_type<>'root')
$$;
REVOKE ALL ON FUNCTION bri.customer_platform_authority(text,uuid) FROM PUBLIC,bri_app,bri_customer_admin_api;

-- 2. The lifecycle marker (not an assignment) protects the root topology the authority depends on.
CREATE OR REPLACE FUNCTION bri.guard_customer_admin_root() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE old_tenant text; new_tenant text;
BEGIN
 IF TG_OP='UPDATE' AND (OLD.tenant_id,OLD.node_id,OLD.node_type,OLD.parent_node_id IS NULL)
    IS NOT DISTINCT FROM (NEW.tenant_id,NEW.node_id,NEW.node_type,NEW.parent_node_id IS NULL) THEN RETURN NEW; END IF;
 IF TG_OP<>'INSERT' AND OLD.parent_node_id IS NULL THEN old_tenant:=OLD.tenant_id; END IF;
 IF TG_OP<>'DELETE' AND NEW.parent_node_id IS NULL THEN new_tenant:=NEW.tenant_id; END IF;
 IF EXISTS (SELECT FROM bri.role_permissions r WHERE r.tenant_id IN (old_tenant,new_tenant)
            AND r.permission='platform:client_admin:manage') THEN
   RAISE EXCEPTION 'Customer administration root topology is protected' USING ERRCODE='42501';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION bri.guard_customer_admin_root() FROM PUBLIC,bri_app;

-- 2b. Activation guard (0009 baseline): the platform-membership branch stays for existing paths; the platform
--     lifecycle path is accepted only inside the dedicated login (the one routine it may call that writes
--     client_activation is bri.activate_platform_customer, which proves the actor first), for an active platform
--     superadmin holding customer platform authority. The eligible-minimum check is unchanged.
CREATE OR REPLACE FUNCTION bri.guard_client_activation() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'client activation is immutable'; END IF;
    IF NOT ((NEW.activated_by IS NOT DISTINCT FROM bri.governance_actor(NEW.tenant_id) AND EXISTS (
        SELECT FROM bri.platform_superadmins s JOIN bri.auth_tenant_memberships m USING(principal_id)
        JOIN bri.auth_role_assignments a USING(tenant_id,principal_id)
        JOIN bri.role_permissions r USING(tenant_id,role_id)
        JOIN bri.org_nodes n ON (n.tenant_id,n.node_id)=(a.tenant_id,a.scope_node_id)
        WHERE s.principal_id=NEW.activated_by AND s.status='active' AND m.tenant_id=NEW.tenant_id
          AND m.membership_type='platform_superadmin' AND m.status='active' AND a.status='active'
          AND n.parent_node_id IS NULL AND r.permission='platform:client_admin:manage'))
      OR (session_user='bri_customer_admin_api' AND NEW.activated_by IS NOT NULL
          AND bri.customer_platform_authority(NEW.tenant_id, NEW.activated_by)))
    THEN RAISE EXCEPTION 'platform provisioning required' USING ERRCODE='42501'; END IF;
    IF NOT EXISTS (SELECT FROM bri.tenant_admin_policies p WHERE p.tenant_id=NEW.tenant_id
        AND p.min_emergency_admins <= (SELECT count(*) FROM bri.governance_eligible WHERE tenant_id=p.tenant_id))
    THEN RAISE EXCEPTION 'minimum eligible client administrators required' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION bri.guard_client_activation() FROM PUBLIC,bri_app;

-- 3. Functions that read customer membership as platform authority now use bri.customer_platform_authority.
CREATE OR REPLACE FUNCTION bri.create_platform_customer(t text, name text, sector text, root_name text,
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
 -- Attribution for audit and any binding trigger comes only from this call.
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
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
  VALUES(t,actor,actor,'platform.tenant.created','success',correlation);
 PERFORM set_config('bri.auth_user_id','',true), set_config('bri.correlation_id','',true);
 RETURN t;
END $$;

CREATE OR REPLACE FUNCTION bri.prepare_initial_customer_admins(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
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
 IF actor IS NULL OR NOT bri.customer_platform_authority(t,actor)
 OR NOT EXISTS (SELECT FROM bri.tenant_admin_policies a WHERE a.tenant_id=t AND a.min_emergency_admins=2)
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

CREATE OR REPLACE FUNCTION bri.activate_platform_customer(t text, uid uuid, sid uuid, issuer text, totp timestamptz, correlation uuid)
 RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR t IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Customer activation denied' USING ERRCODE='42501';
 END IF;
 PERFORM bri.lock_user_provisioning_governance();
 actor := bri.customer_lifecycle_actor(uid,sid,issuer,totp);
 IF NOT bri.customer_platform_authority(t,actor)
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

-- Creation may no longer write a platform membership or assignment.
DROP POLICY customer_create_platform_membership ON bri.auth_tenant_memberships;
DROP POLICY customer_create_platform_assignment ON bri.auth_role_assignments;

-- 4. Retire the automatically generated creator memberships and assignments (exact 0006 shape only:
--    a platform superadmin's platform_superadmin membership / platform-customer-administration assignment in a
--    lifecycle customer). Customer accounts can never hold a platform grant (0008 separation guard), so no
--    customer permission matches. Deleting fires the 0008 binding triggers: audited access change + session end.
CREATE POLICY retire_creator_assignment ON bri.auth_role_assignments FOR DELETE TO bri_migrator
 USING (session_user='bri_migrator' AND role_id='platform-customer-administration'
        AND EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=auth_role_assignments.principal_id));
CREATE POLICY retire_creator_membership ON bri.auth_tenant_memberships FOR DELETE TO bri_migrator
 USING (session_user='bri_migrator' AND membership_type='platform_superadmin'
        AND EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=auth_tenant_memberships.principal_id)
        AND EXISTS (SELECT FROM bri.role_permissions r WHERE r.tenant_id=auth_tenant_memberships.tenant_id
                    AND r.role_id='platform-customer-administration' AND r.permission='platform:client_admin:manage'));
DO $$
DECLARE assignments bigint; memberships bigint; correlation uuid := gen_random_uuid();
BEGIN
 PERFORM set_config('bri.correlation_id',correlation::text,true);
 PERFORM bri.lock_user_provisioning_governance();
 DELETE FROM bri.auth_role_assignments a
  WHERE a.role_id='platform-customer-administration' AND a.scope_node_id='root'
    AND EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=a.principal_id);
 GET DIAGNOSTICS assignments = ROW_COUNT;
 DELETE FROM bri.auth_tenant_memberships m
  WHERE m.membership_type='platform_superadmin'
    AND EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=m.principal_id)
    AND EXISTS (SELECT FROM bri.role_permissions r WHERE r.tenant_id=m.tenant_id
                AND r.role_id='platform-customer-administration' AND r.permission='platform:client_admin:manage')
    AND NOT EXISTS (SELECT FROM bri.auth_role_assignments a WHERE a.tenant_id=m.tenant_id AND a.principal_id=m.principal_id);
 GET DIAGNOSTICS memberships = ROW_COUNT;
 PERFORM set_config('bri.correlation_id','',true);
 RAISE NOTICE 'retired % creator assignment(s) and % creator membership(s)', assignments, memberships;
END $$;
DROP POLICY retire_creator_assignment ON bri.auth_role_assignments;
DROP POLICY retire_creator_membership ON bri.auth_tenant_memberships;

-- 5. Readback (fails closed; the installer also re-runs the 0008 effective-ACL readback afterwards).
DO $$ BEGIN
 IF EXISTS (SELECT FROM bri.auth_tenant_memberships m JOIN bri.platform_superadmins g USING(principal_id)
            WHERE m.membership_type='platform_superadmin'
              AND EXISTS (SELECT FROM bri.role_permissions r WHERE r.tenant_id=m.tenant_id
                          AND r.permission='platform:client_admin:manage'))
 OR EXISTS (SELECT FROM bri.auth_role_assignments a WHERE a.role_id='platform-customer-administration')
 OR EXISTS (SELECT FROM pg_policies WHERE schemaname='bri' AND policyname IN
            ('customer_create_platform_membership','customer_create_platform_assignment',
             'retire_creator_assignment','retire_creator_membership'))
 OR position('auth_tenant_memberships' IN pg_get_functiondef('bri.customer_platform_authority(text,uuid)'::regprocedure))>0
 OR position('auth_tenant_memberships' IN pg_get_functiondef('bri.create_platform_customer(text,text,text,text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))>0
 OR position('auth_role_assignments' IN pg_get_functiondef('bri.create_platform_customer(text,text,text,text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))>0
 OR position('customer_platform_authority(t,actor)' IN pg_get_functiondef('bri.prepare_initial_customer_admins(text,uuid,uuid,text,timestamptz,uuid,text,uuid,text,uuid)'::regprocedure))=0
 OR position('customer_platform_authority(t,actor)' IN pg_get_functiondef('bri.activate_platform_customer(text,uuid,uuid,text,timestamptz,uuid)'::regprocedure))=0
 OR has_function_privilege('bri_customer_admin_api','bri.customer_platform_authority(text,uuid)'::regprocedure,'EXECUTE')
 OR has_function_privilege('bri_app','bri.customer_platform_authority(text,uuid)'::regprocedure,'EXECUTE') THEN
   RAISE EXCEPTION 'Platform customer authority readback failed';
 END IF;
END $$;
