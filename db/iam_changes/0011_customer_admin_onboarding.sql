-- Release 2: customer administrator onboarding. Separate extension after 0010 and 0011_customer_account_reader.
-- Runs as bri_migrator in one transaction (installer).
--  * Platform lifecycle authentication freshness: 60 minutes (was 15) for the platform administrator's
--    customer operations (bri.customer_lifecycle_actor: create, activate, platform suspension, recovery) and
--    for preparing administrators. Customer administrators' own operations and self-confirmation keep 15.
--  * Administrators are prepared in any number from two (first preparation) while the customer is not active;
--    more can be added before activation. The governance floor stays a minimum of two eligible accounts.
--  * Accounts are resolved by mailbox inside BRI (no provider identifiers in the interface); an account that
--    already has a BRI identity is never reassigned. Credentials are never read or written here.
--  * Self-confirmation is refused while a BRI-issued temporary password has not been replaced.
DO $$ BEGIN
 IF session_user <> 'bri_migrator' OR current_setting('transaction_isolation') <> 'read committed'
 OR to_regprocedure('bri_iam_owner.customer_account_states(uuid[])') IS NULL
 OR to_regprocedure('bri_iam_owner.customer_accounts_by_mailbox(text[])') IS NULL
 OR position('auth_tenant_memberships' IN pg_get_functiondef('bri.customer_platform_authority(text,uuid)'::regprocedure))>0 THEN
   RAISE EXCEPTION 'Customer administrator onboarding requires 0010, 0011_customer_account_reader, bri_migrator';
 END IF;
END $$;

-- 1. Platform lifecycle actor: 60-minute TOTP freshness (unchanged otherwise).
CREATE OR REPLACE FUNCTION bri.customer_lifecycle_actor(uid uuid, sid uuid, issuer text, totp timestamptz)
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
   AND totp>checked-interval '60 minutes' AND totp<=checked
   AND NOT EXISTS(SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL)
   AND EXISTS(SELECT FROM bri.provider_event_source e WHERE e.issuer=i.auth_issuer);
 IF actor IS NULL THEN RAISE EXCEPTION 'Customer lifecycle denied' USING ERRCODE='42501'; END IF;
 RETURN actor;
END $$;

-- 2. Provisioning gate, before any account is created at the provider: proves platform authority and
--    reports, per mailbox, whether an email account exists. Refuses accounts already bound to BRI.
CREATE FUNCTION bri.authorise_customer_admin_provisioning(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 mailboxes text[]) RETURNS TABLE(mailbox text, auth_user_id uuid)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid;
BEGIN
 IF t IS NULL OR mailboxes IS NULL OR cardinality(mailboxes) NOT BETWEEN 1 AND 20
 OR EXISTS (SELECT FROM unnest(mailboxes) m(x) WHERE x IS NULL OR x !~ '^[^@[:space:]]+@[^@[:space:]]+$' OR length(x)>254)
 OR (SELECT count(DISTINCT lower(x)) FROM unnest(mailboxes) m(x)) <> cardinality(mailboxes) THEN
   RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
 END IF;
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT bri.customer_platform_authority(t,actor) OR EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t)
 OR (cardinality(mailboxes)<2 AND NOT EXISTS (SELECT FROM bri.auth_tenant_memberships m WHERE m.tenant_id=t AND m.membership_type='admin')) THEN
   RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
 END IF;
 IF EXISTS (SELECT FROM bri_iam_owner.customer_accounts_by_mailbox(mailboxes) a
            WHERE a.auth_user_id=uid OR EXISTS (SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id=a.auth_user_id
              OR (i.auth_issuer=issuer AND i.auth_subject=a.auth_user_id::text))) THEN
   RAISE EXCEPTION 'Customer identity binding unavailable or already assigned' USING ERRCODE='23505';
 END IF;
 RETURN QUERY SELECT m.x, a.auth_user_id FROM unnest(mailboxes) m(x)
   LEFT JOIN bri_iam_owner.customer_accounts_by_mailbox(mailboxes) a ON lower(a.mailbox)=lower(m.x);
END $$;

-- 3. Prepare administrators: two or more at first preparation, more while the customer is not active.
CREATE FUNCTION bri.prepare_customer_admins(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 targets jsonb, correlation uuid) RETURNS uuid[]
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; target record; pending_principal uuid; results uuid[] := '{}'; existing bigint;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR t IS NULL OR issuer IS NULL OR correlation IS NULL OR jsonb_typeof(targets) <> 'array'
 OR jsonb_array_length(targets) NOT BETWEEN 1 AND 20
 OR EXISTS (SELECT FROM jsonb_array_elements(targets) e WHERE jsonb_typeof(e)<>'object'
            OR (SELECT count(*) FROM jsonb_object_keys(e))<>2 OR NOT (e ? 'auth_user_id' AND e ? 'mailbox'))
 THEN RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501'; END IF;
 PERFORM bri.lock_user_provisioning_governance();
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 SELECT count(*) INTO existing FROM bri.auth_tenant_memberships m WHERE m.tenant_id=t AND m.membership_type='admin';
 IF NOT bri.customer_platform_authority(t,actor)
 OR NOT EXISTS (SELECT FROM bri.tenant_admin_policies a WHERE a.tenant_id=t AND a.min_emergency_admins=2)
 OR EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t)
 OR (existing=0 AND jsonb_array_length(targets)<2) THEN
   RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
 END IF;
 FOR target IN SELECT (e->>'auth_user_id')::uuid AS id, e->>'mailbox' AS mailbox FROM jsonb_array_elements(targets) e LOOP
   IF target.id IS NULL OR target.id=uid OR target.mailbox IS NULL
   OR (SELECT count(*) FROM jsonb_array_elements(targets) e WHERE (e->>'auth_user_id')::uuid=target.id
         OR lower(e->>'mailbox')=lower(target.mailbox))<>1 THEN
     RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
   END IF;
   IF bri_iam_owner.customer_identity_matches(target.id,target.mailbox) IS DISTINCT FROM true
   OR EXISTS(SELECT FROM bri.auth_identity_links i WHERE i.auth_user_id=target.id
              OR (i.auth_issuer=issuer AND i.auth_subject=target.id::text)
              OR (i.provider_issuer=issuer AND i.provider_subject=target.id::text)) THEN
     RAISE EXCEPTION 'Customer identity binding unavailable or already assigned' USING ERRCODE='23505';
   END IF;
   INSERT INTO bri.auth_principals(status) VALUES('pending') RETURNING principal_id INTO STRICT pending_principal;
   INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject)
    VALUES(target.id,pending_principal,issuer,target.id::text,'native',issuer,target.id::text);
   INSERT INTO bri.auth_tenant_memberships(tenant_id,principal_id,membership_type,status)
    VALUES(t,pending_principal,'admin','pending');
   INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
    VALUES(t,actor,pending_principal,'platform.client_admin.prepared','success',correlation);
   results := array_append(results,pending_principal);
 END LOOP;
 RETURN results;
END $$;

-- 4. One prepared administrator's account, for re-sending an invitation or issuing a new temporary password.
--    Only for a pending administrator of a not yet active customer, with platform authority (60 minutes).
CREATE FUNCTION bri.customer_admin_account_for_provisioning(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 subject uuid) RETURNS TABLE(auth_user_id uuid, mailbox text, password_change_required boolean, last_sign_in_at timestamptz)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; target uuid;
BEGIN
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF t IS NULL OR subject IS NULL OR NOT bri.customer_platform_authority(t,actor)
 OR EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN
   RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501';
 END IF;
 SELECT i.auth_user_id INTO target FROM bri.auth_identity_links i JOIN bri.auth_tenant_memberships m USING(principal_id)
  WHERE i.principal_id=subject AND m.tenant_id=t AND m.membership_type='admin' AND m.status='pending' AND i.status='active'
    AND i.provider_type='native' AND i.auth_issuer=issuer;
 IF target IS NULL THEN RAISE EXCEPTION 'Customer preparation denied' USING ERRCODE='42501'; END IF;
 RETURN QUERY SELECT a.auth_user_id, a.mailbox, a.password_change_required, a.last_sign_in_at
   FROM bri_iam_owner.customer_account_states(ARRAY[target]) a;
END $$;

-- 5. Administrator accounts of one customer, for the platform onboarding view (no credential data).
CREATE FUNCTION bri.read_customer_admin_accounts(uid uuid, sid uuid, issuer text, customer text)
 RETURNS TABLE(principal_id uuid, mailbox text, first_name text, last_name text, membership_status text,
               eligible boolean, invited_at timestamptz, email_confirmed_at timestamptz, last_sign_in_at timestamptz,
               password_change_required boolean, prepared_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT bri.platform_insight_session(uid, sid, issuer) OR NOT EXISTS
    (SELECT FROM bri.role_permissions r WHERE r.tenant_id=customer AND r.permission='platform:client_admin:manage') THEN
   RAISE EXCEPTION 'Customer directory denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY
 WITH admins AS (
   SELECT m.principal_id, i.auth_user_id, m.status, m.created_at FROM bri.auth_tenant_memberships m
   JOIN bri.auth_identity_links i USING(principal_id)
   WHERE m.tenant_id=customer AND m.membership_type='admin' AND i.provider_type='native' AND i.auth_issuer=issuer)
 SELECT a.principal_id, s.mailbox, s.first_name, s.last_name, a.status,
        EXISTS (SELECT FROM bri.governance_eligible g WHERE g.tenant_id=customer AND g.principal_id=a.principal_id),
        s.invited_at, s.email_confirmed_at, s.last_sign_in_at, coalesce(s.password_change_required,false), a.created_at
 FROM admins a LEFT JOIN bri_iam_owner.customer_account_states((SELECT array_agg(auth_user_id) FROM admins)) s
   ON s.auth_user_id=a.auth_user_id
 ORDER BY a.created_at, s.mailbox;
END $$;

-- 6. Self-confirmation refuses an unchanged BRI temporary password.
CREATE OR REPLACE FUNCTION bri.confirm_customer_administrator(uid uuid, issuer text, totp timestamptz, correlation uuid)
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
 OR EXISTS (SELECT FROM bri.credential_operations c WHERE c.principal_id=subject AND c.confirmed_at IS NULL)
 -- Release 2: a temporary password set by BRI must be replaced by the administrator first.
 OR EXISTS (SELECT FROM bri_iam_owner.customer_account_states(ARRAY[uid]) a WHERE a.password_change_required) THEN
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

REVOKE ALL ON FUNCTION bri.authorise_customer_admin_provisioning(text,uuid,uuid,text,timestamptz,text[]) FROM PUBLIC,bri_app;
REVOKE ALL ON FUNCTION bri.prepare_customer_admins(text,uuid,uuid,text,timestamptz,jsonb,uuid) FROM PUBLIC,bri_app;
REVOKE ALL ON FUNCTION bri.customer_admin_account_for_provisioning(text,uuid,uuid,text,timestamptz,uuid) FROM PUBLIC,bri_app;
REVOKE ALL ON FUNCTION bri.read_customer_admin_accounts(uuid,uuid,text,text) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri.authorise_customer_admin_provisioning(text,uuid,uuid,text,timestamptz,text[]),
  bri.prepare_customer_admins(text,uuid,uuid,text,timestamptz,jsonb,uuid),
  bri.customer_admin_account_for_provisioning(text,uuid,uuid,text,timestamptz,uuid),
  bri.read_customer_admin_accounts(uuid,uuid,text,text) TO bri_customer_admin_api;
