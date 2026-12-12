-- DEMO-09 administrator suspension and recovery (Owner decision 10 Dec 2026).
-- Separate extension after 0007. Never bundled with the accepted IAM manifest.
-- Idempotent: re-run it (then its readback) after any later migration.
--
-- Policy:
--  * Authorized suspension and revocation are never blocked by the minimum
--    administrator count. The 0009 count guards on loss are removed.
--  * Governance state follows the eligible count: >=2 normal, 1 degraded,
--    0 administrative recovery required. It is read, not enforced, for ordinary
--    work: ordinary authorized customer operations no longer depend on the count
--    (client_is_operational and the inline copies in later functions are patched
--    to "activated"). Activation and raising the minimum still require it.
--  * Four-eyes operations stay blocked below two: requester and reviewer must
--    each be distinct eligible administrators (0010 approval_person).
--  * A compromised administrator is suspended immediately, by another (or the
--    same) customer administrator or by the platform customer administration
--    authority, with no Supabase step. Suspension invalidates the account's
--    sessions (0008 security triggers) and ends its authority and eligibility.
--  * Recovery: the platform authority prepares a replacement administrator for
--    an activated customer below the minimum; the target confirms with its own
--    password + TOTP (existing confirmation). The platform authority holds only
--    platform:client_admin:manage, never knowledge access, and cannot prepare
--    itself or a platform superadmin.
DO $$ BEGIN
 IF to_regprocedure('bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)') IS NULL
 OR to_regprocedure('bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)') IS NULL
 OR NOT EXISTS (SELECT FROM pg_views WHERE schemaname='bri' AND viewname='governance_eligible'
                AND definition LIKE '%verified_until IS NOT NULL%') THEN
   RAISE EXCEPTION 'Administrator suspension requires extensions 0006 and 0007';
 END IF;
END $$;

-- 1. Remove count-based blocking of loss (suspension, revocation, unlinking,
--    deletion, evidence rebind). Serialization (governance fence) is kept.
DROP TRIGGER IF EXISTS governance_principal_loss ON bri.auth_principals;
DROP TRIGGER IF EXISTS governance_membership_loss ON bri.auth_tenant_memberships;
DROP TRIGGER IF EXISTS governance_link_loss ON bri.auth_identity_links;
DROP TRIGGER IF EXISTS governance_platform_insert ON bri.platform_superadmins;
DROP TRIGGER IF EXISTS governance_evidence_rebind ON bri.client_totp_observations;
DROP TRIGGER IF EXISTS governance_guard_delete ON bri.auth_principals;
DROP TRIGGER IF EXISTS governance_guard_delete ON bri.auth_identity_links;
DROP TRIGGER IF EXISTS governance_guard_delete ON bri.auth_tenant_memberships;
DROP TRIGGER IF EXISTS governance_guard_delete ON bri.client_totp_observations;

-- 2. Ordinary operations: see the gate patch at the end of this file.


-- Non-count invariant kept from the dropped 0009 trigger: a customer
-- administrator account never becomes a platform superadmin (it would leave the
-- eligible set and be unsuspendable through the customer workflow).
CREATE OR REPLACE FUNCTION bri.guard_platform_grant_separation() RETURNS trigger
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF EXISTS (SELECT FROM bri.auth_tenant_memberships m WHERE m.principal_id=NEW.principal_id AND m.membership_type='admin') THEN
   RAISE EXCEPTION 'customer administrator accounts cannot hold platform grants' USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION bri.guard_platform_grant_separation() FROM PUBLIC,bri_app;
DROP TRIGGER IF EXISTS platform_grant_separation ON bri.platform_superadmins;
CREATE TRIGGER platform_grant_separation BEFORE INSERT OR UPDATE OF principal_id ON bri.platform_superadmins
FOR EACH ROW EXECUTE FUNCTION bri.guard_platform_grant_separation();

-- 3. Audit vocabulary. platform.client_admin.suspended exists in the base list.
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 IF old_check NOT LIKE '%tenant.client_admin.suspended%' THEN
  ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
  EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type IN (%L,%L))',
    old_check,'tenant.client_admin.suspended','platform.client_admin.recovery_prepared');
 END IF;
END $$;
DROP POLICY IF EXISTS administrator_suspension_audit_guard ON bri.security_audit_events;
CREATE POLICY administrator_suspension_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (event_type NOT IN ('platform.client_admin.suspended','tenant.client_admin.suspended','platform.client_admin.recovery_prepared'));
DROP POLICY IF EXISTS administrator_suspension_audit ON bri.security_audit_events;
CREATE POLICY administrator_suspension_audit ON bri.security_audit_events FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND event_type IN
  ('platform.client_admin.suspended','tenant.client_admin.suspended','platform.client_admin.recovery_prepared','platform.client_admin.prepared'));

-- Narrow owner write policies for the dedicated login: suspend admin accounts only.
DROP POLICY IF EXISTS administrator_suspend_principal ON bri.auth_principals;
CREATE POLICY administrator_suspend_principal ON bri.auth_principals FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND status IN ('pending','active'))
 WITH CHECK (session_user='bri_customer_admin_api' AND status='suspended');
DROP POLICY IF EXISTS administrator_suspend_membership ON bri.auth_tenant_memberships;
CREATE POLICY administrator_suspend_membership ON bri.auth_tenant_memberships FOR UPDATE TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND membership_type='admin' AND status IN ('pending','active'))
 WITH CHECK (session_user='bri_customer_admin_api' AND membership_type='admin' AND status='suspended');

-- Platform customer-administration authority on exactly this customer's root.
CREATE OR REPLACE FUNCTION bri.customer_platform_authority(t text, actor uuid) RETURNS boolean
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS (
   SELECT FROM bri.auth_tenant_memberships m JOIN bri.auth_role_assignments a USING(tenant_id,principal_id)
   JOIN bri.role_permissions r USING(tenant_id,role_id)
   JOIN bri.org_nodes n ON (n.tenant_id,n.node_id)=(a.tenant_id,a.scope_node_id)
   WHERE m.principal_id=actor AND m.tenant_id=t AND m.membership_type='platform_superadmin'
     AND m.status='active' AND a.status='active' AND n.parent_node_id IS NULL AND n.node_type='root'
     AND r.permission='platform:client_admin:manage'
     AND NOT EXISTS (SELECT FROM bri.org_nodes other WHERE other.tenant_id=t AND other.parent_node_id IS NULL AND other.node_id<>n.node_id))
$$;

-- Active customer administrator of t with a live session and a fresh TOTP that
-- is newer than any credential change. Eligibility is NOT required: a remaining
-- administrator whose evidence lapsed keeps ordinary administrative capability.
CREATE OR REPLACE FUNCTION bri.customer_admin_actor(t text, uid uuid, sid uuid, issuer text, totp timestamptz)
 RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate uuid; actor uuid; checked timestamptz;
BEGIN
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
   AND totp>checked-interval '15 minutes' AND totp<=checked
   AND NOT EXISTS (SELECT FROM bri.session_guards g WHERE g.principal_id=p.principal_id
                   AND (totp<=g.latest_provider_change OR totp<=g.primary_after))
   AND NOT EXISTS(SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL)
   AND EXISTS(SELECT FROM bri.provider_event_source e WHERE e.issuer=i.auth_issuer);
 RETURN actor;
END $$;

-- 4. Immediate suspension of a customer administrator account.
CREATE OR REPLACE FUNCTION bri.suspend_customer_administrator(t text, target uuid, uid uuid, sid uuid, issuer text,
 totp timestamptz, correlation uuid)
 RETURNS TABLE(tenant_id text, principal_id uuid, eligible_administrators bigint, governance_state text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; via_platform boolean := false; checked timestamptz; remaining bigint; minimum integer;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR t IS NULL OR target IS NULL OR uid IS NULL OR sid IS NULL OR issuer IS NULL OR totp IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Administrator suspension denied' USING ERRCODE='42501';
 END IF;
 -- Attribution for on_security_binding_change / session invalidation.
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 PERFORM bri.lock_user_provisioning_governance();
 actor := bri.customer_admin_actor(t,uid,sid,issuer,totp);
 IF actor IS NULL THEN
   IF EXISTS (SELECT FROM bri.auth_identity_links i JOIN bri.platform_superadmins g USING(principal_id)
              WHERE i.auth_user_id=uid AND i.auth_issuer=issuer AND i.status='active' AND g.status='active') THEN
     actor := bri.customer_lifecycle_actor(uid,sid,issuer,totp);
     IF NOT bri.customer_platform_authority(t,actor) THEN actor := NULL; END IF;
     via_platform := actor IS NOT NULL;
   END IF;
 END IF;
 IF actor IS NULL THEN RAISE EXCEPTION 'Administrator suspension denied' USING ERRCODE='42501'; END IF;
 -- Target: a customer administrator account of exactly this customer (pending or active).
 IF NOT EXISTS (
   SELECT FROM bri.auth_principals p JOIN bri.auth_tenant_memberships m USING(principal_id)
   WHERE p.principal_id=target AND m.tenant_id=t AND m.membership_type='admin' AND m.status IN ('pending','active')
     AND p.status IN ('pending','active') AND NOT m.emergency_admin)
 OR EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=target)
 OR EXISTS (SELECT FROM bri.auth_tenant_memberships x WHERE x.principal_id=target AND x.tenant_id<>t) THEN
   RAISE EXCEPTION 'Administrator suspension denied' USING ERRCODE='42501';
 END IF;
 PERFORM bri.lock_session_guard(target);
 checked := clock_timestamp();
 UPDATE bri.auth_tenant_memberships m SET status='suspended', status_changed_at=checked
  WHERE m.principal_id=target AND m.tenant_id=t AND m.membership_type='admin' AND m.status IN ('pending','active');
 UPDATE bri.auth_principals p SET status='suspended', status_changed_at=checked
  WHERE p.principal_id=target AND p.status IN ('pending','active');
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
  VALUES(t,actor,target,CASE WHEN via_platform THEN 'platform.client_admin.suspended' ELSE 'tenant.client_admin.suspended' END,
         'success',correlation);
 SELECT count(*) INTO remaining FROM bri.governance_eligible e WHERE e.tenant_id=t;
 SELECT p.min_emergency_admins INTO minimum FROM bri.tenant_admin_policies p WHERE p.tenant_id=t;
 PERFORM set_config('bri.auth_user_id','',true), set_config('bri.correlation_id','',true);
 RETURN QUERY SELECT t, target, remaining,
   CASE WHEN remaining>=coalesce(minimum,2) THEN 'normal' WHEN remaining>0 THEN 'degraded' ELSE 'recovery_required' END;
END $$;

-- 5. Administrative recovery: replacement administrator for an activated
-- customer below the minimum. Same platform actor proof as preparation.
CREATE OR REPLACE FUNCTION bri.prepare_recovery_customer_administrator(t text, uid uuid, sid uuid, issuer text,
 totp timestamptz, target_uid uuid, target_mailbox text, correlation uuid)
 RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; pending_principal uuid; standing bigint; minimum integer;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR t IS NULL OR correlation IS NULL OR target_uid IS NULL OR target_uid=uid
 OR target_mailbox IS NULL OR length(target_mailbox)>254 THEN
   RAISE EXCEPTION 'Administrator recovery denied' USING ERRCODE='42501';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 PERFORM bri.lock_user_provisioning_governance();
 actor := bri.customer_lifecycle_actor(uid,sid,issuer,totp);
 IF NOT bri.customer_platform_authority(t,actor)
 OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN
   RAISE EXCEPTION 'Administrator recovery denied' USING ERRCODE='42501';
 END IF;
 -- Standing = administrator accounts that are not suspended (active or pending),
 -- eligible or not: a temporarily ineligible administrator re-confirms instead.
 SELECT count(*) INTO standing FROM bri.auth_tenant_memberships m JOIN bri.auth_principals p USING(principal_id)
  WHERE m.tenant_id=t AND m.membership_type='admin' AND m.status IN ('pending','active')
    AND p.status IN ('pending','active') AND p.deletion_requested_at IS NULL;
 SELECT p.min_emergency_admins INTO minimum FROM bri.tenant_admin_policies p WHERE p.tenant_id=t;
 -- Only to restore the minimum, never to grow the administrator group.
 IF minimum IS NULL OR standing >= minimum THEN
   RAISE EXCEPTION 'Administrator recovery not required' USING ERRCODE='55000';
 END IF;
 IF bri_iam_owner.customer_identity_matches(target_uid,target_mailbox) IS DISTINCT FROM true
 OR EXISTS(SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id=target_uid
            OR (i.auth_issuer=issuer AND i.auth_subject=target_uid::text)
            OR (i.provider_issuer=issuer AND i.provider_subject=target_uid::text)) THEN
   RAISE EXCEPTION 'Customer identity binding unavailable or already assigned' USING ERRCODE='23505';
 END IF;
 INSERT INTO bri.auth_principals(status) VALUES('pending') RETURNING auth_principals.principal_id INTO STRICT pending_principal;
 INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject)
  VALUES(target_uid,pending_principal,issuer,target_uid::text,'native',issuer,target_uid::text);
 INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status)
  VALUES(t,pending_principal,'admin','pending');
 -- 'prepared' lets the target use the existing self-confirmation; the recovery
 -- event records why it was prepared after activation.
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
  VALUES(t,actor,pending_principal,'platform.client_admin.prepared','success',correlation),
        (t,actor,pending_principal,'platform.client_admin.recovery_prepared','success',correlation);
 PERFORM set_config('bri.auth_user_id','',true), set_config('bri.correlation_id','',true);
 RETURN pending_principal;
END $$;

REVOKE ALL ON FUNCTION bri.customer_platform_authority(text,uuid),
 bri.customer_admin_actor(text,uuid,uuid,text,timestamptz),
 bri.suspend_customer_administrator(text,uuid,uuid,uuid,text,timestamptz,uuid),
 bri.prepare_recovery_customer_administrator(text,uuid,uuid,text,timestamptz,uuid,text,uuid) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri.suspend_customer_administrator(text,uuid,uuid,uuid,text,timestamptz,uuid),
 bri.prepare_recovery_customer_administrator(text,uuid,uuid,text,timestamptz,uuid,text,uuid) TO bri_customer_admin_api;

-- Governance gate patch (0008). Byte-identical copy in
-- db/iam_changes/0008_governance_gate_patch.sql, which the ingestion rollout
-- (scripts/demo05/operations/execution.py) appends inside the transaction of
-- every later migration, so a migration that re-creates an "eligible count >=
-- minimum" gate can never commit with it. Idempotent; no-op before 0008.
-- Replaces the gate with true everywhere in schema bri except activation and
-- raising the minimum. CREATE OR REPLACE keeps owner, ACL and search_path.
DO $gate$
DECLARE f record; definition text; patched text;
 gate constant text := '\(\s*SELECT\s+count\(\*\)\s+FROM\s+bri\.governance_eligible(\s+\w+)?\s+WHERE\s+(\w+\.)?tenant_id\s*=\s*(\$1|t|\w+\.tenant_id)\s*\)\s*>=\s*\w+\.min_emergency_admins';
BEGIN
 IF to_regprocedure('bri.suspend_customer_administrator(text,uuid,uuid,uuid,text,timestamptz,uuid)') IS NULL THEN RETURN; END IF;
 FOR f IN SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
          WHERE n.nspname='bri' AND p.prokind='f'
            AND p.proname NOT IN ('guard_client_activation','guard_client_minimum_change')
            AND p.prosrc ~ gate LOOP
   definition := pg_get_functiondef(f.oid);
   patched := regexp_replace(definition, gate, 'true', 'g');
   IF patched = definition OR patched ~ gate THEN RAISE EXCEPTION 'governance gate patch failed for %', f.oid::regprocedure; END IF;
   EXECUTE patched;
 END LOOP;
 IF EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname='bri' AND p.proname NOT IN ('guard_client_activation','guard_client_minimum_change')
              AND (p.prosrc ~ gate OR (p.proname NOT IN ('guard_client_admin_loss','read_platform_customers','suspend_customer_administrator',
                                                       'prepare_recovery_customer_administrator') AND (p.prosrc ~* 'governance_eligible' AND p.prosrc ~* 'min_emergency_admins')
                AND NOT ((p.oid, encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')) IN (
                     -- DEMO-14: the original AM7 Noordlicht functions (0044/0045/0047), recognised only by exact
                     -- signature and body hash: exact-two activation/withdrawal tooling and a read-only status.
                     -- They never gate suspension, revocation or ordinary operations; any change re-arms the scan.
                     (to_regprocedure('bri.am7_noordlicht(jsonb,timestamptz)'),'d6e7e1bc7047183d2fab525fd63ee5f7c7296d3e6ebe1ca0d85316cf059d9667'),
                     (to_regprocedure('bri.am7_admin_execute(uuid,jsonb)'),'4b32e68791523fa4b88c0efeda78e6f71fe23a66f8763aaf6b7712d968ff066c'),
                     (to_regprocedure('bri.read_am7_noordlicht_status(uuid,uuid,text,uuid)'),'c847eff86188caa41fbc999785e8fbdefcb730a081f271e73aa8a3307fd91b91'))
                   AND (p.proname='read_am7_noordlicht_status' OR NOT has_function_privilege('bri_app',p.oid,'EXECUTE')))))) THEN
   RAISE EXCEPTION 'unrecognised administrator-count gate: review before committing this migration';
 END IF;
END $gate$;
