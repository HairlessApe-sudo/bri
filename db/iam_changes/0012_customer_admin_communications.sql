-- Release 2 completion: onboarding communications and the Platform Administration audit history.
-- Separate extension after 0011. Runs as bri_migrator in one transaction (installer).
--  * Two audit events, recorded only through the functions below:
--      platform.client_admin.onboarding_issued  a single-use account setup link was issued (success)
--      platform.client_admin.onboarding_sent    the onboarding emails were accepted by the mail server (success)
--                                               or could not be submitted (failure). Delivery is never claimed.
--    No credentials, tokens, links, addresses or message contents are stored: identifiers, time and outcome only.
--  * The setup link may be issued only for a pending administrator of a not yet active customer whose account
--    still has to set its own password, by a platform administrator with authority over that customer and a
--    TOTP verification within 60 minutes (bri.customer_lifecycle_actor).
--  * A sending outcome is accepted once per issued link, from the platform administrator who issued it,
--    within 15 minutes of issue.
--  * Platform audit history: the same platform lifecycle events as 0009 plus the two above, across the
--    customers the platform manages, filtered by customer, administrator, event, outcome and time.
--    Customer-internal activity stays out of reach.
DO $$ BEGIN
 IF session_user <> 'bri_migrator' OR current_setting('transaction_isolation') <> 'read committed'
 OR to_regprocedure('bri.customer_admin_account_for_provisioning(text,uuid,uuid,text,timestamptz,uuid)') IS NULL
 OR to_regprocedure('bri.read_customer_admin_accounts(uuid,uuid,text,text)') IS NULL
 OR to_regprocedure('bri.platform_insight_session(uuid,uuid,text)') IS NULL
 OR to_regprocedure('bri_iam_owner.customer_account_states(uuid[])') IS NULL
 OR position('60 minutes' IN pg_get_functiondef('bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)'::regprocedure))=0 THEN
   RAISE EXCEPTION 'Customer administrator communications require 0009, 0011 and bri_migrator';
 END IF;
END $$;

-- 1. Audit vocabulary and row access.
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 IF old_check NOT LIKE '%platform.client_admin.onboarding_issued%' THEN
  ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
  EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type IN (%L,%L))',
    old_check,'platform.client_admin.onboarding_issued','platform.client_admin.onboarding_sent');
 END IF;
END $$;
CREATE POLICY administrator_communication_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (event_type NOT IN ('platform.client_admin.onboarding_issued','platform.client_admin.onboarding_sent'));
CREATE POLICY administrator_communication_audit ON bri.security_audit_events FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL
   AND event_type IN ('platform.client_admin.onboarding_issued','platform.client_admin.onboarding_sent'));
CREATE POLICY administrator_communication_read ON bri.security_audit_events FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL
   AND event_type IN ('platform.client_admin.onboarding_issued','platform.client_admin.onboarding_sent'));

-- 2. Onboarding target: one prepared administrator whose account still needs its own password.
CREATE FUNCTION bri.customer_admin_onboarding_target(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 subject uuid) RETURNS TABLE(auth_user_id uuid, mailbox text, first_name text, last_name text, customer_name text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; target uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR t IS NULL OR subject IS NULL THEN
   RAISE EXCEPTION 'Customer onboarding denied' USING ERRCODE='42501';
 END IF;
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT bri.customer_platform_authority(t,actor) OR EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN
   RAISE EXCEPTION 'Customer onboarding denied' USING ERRCODE='42501';
 END IF;
 SELECT i.auth_user_id INTO target FROM bri.auth_identity_links i JOIN bri.auth_tenant_memberships m USING(principal_id)
  WHERE i.principal_id=subject AND m.tenant_id=t AND m.membership_type='admin' AND m.status='pending' AND i.status='active'
    AND i.provider_type='native' AND i.auth_issuer=issuer;
 IF target IS NULL THEN RAISE EXCEPTION 'Customer onboarding denied' USING ERRCODE='42501'; END IF;
 -- Only an account that has not set its own password yet: onboarding never resets an account in use.
 IF NOT EXISTS (SELECT FROM bri_iam_owner.customer_account_states(ARRAY[target]) s WHERE s.password_change_required) THEN
   RAISE EXCEPTION 'Account setup already completed' USING ERRCODE='23505';
 END IF;
 RETURN QUERY SELECT s.auth_user_id, s.mailbox, s.first_name, s.last_name, n.display_name
   FROM bri_iam_owner.customer_account_states(ARRAY[target]) s CROSS JOIN bri.tenants n WHERE n.tenant_id=t;
END $$;

-- 3. Communication record. stage 'issued' returns the new event id (the reference for the outcome);
--    stage 'sent' takes that reference and records success or failure exactly once.
CREATE FUNCTION bri.record_customer_admin_onboarding(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 subject uuid, stage text, result text, reference uuid, correlation uuid) RETURNS uuid
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; recorded uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR current_setting('transaction_isolation') <> 'read committed'
 OR t IS NULL OR subject IS NULL OR correlation IS NULL
 OR NOT ((stage='issued' AND result='success' AND reference IS NULL)
      OR (stage='sent' AND result IN ('success','failure') AND reference IS NOT NULL)) THEN
   RAISE EXCEPTION 'Customer onboarding denied' USING ERRCODE='42501';
 END IF;
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT bri.customer_platform_authority(t,actor)
 OR NOT EXISTS (SELECT FROM bri.auth_tenant_memberships m WHERE m.principal_id=subject AND m.tenant_id=t
                AND m.membership_type='admin' AND m.status='pending') THEN
   RAISE EXCEPTION 'Customer onboarding denied' USING ERRCODE='42501';
 END IF;
 IF stage='sent' THEN
   PERFORM pg_advisory_xact_lock(hashtextextended('bri.onboarding:'||reference::text,0));
   IF NOT EXISTS (SELECT FROM bri.security_audit_events e WHERE e.event_id=reference AND e.tenant_id=t
                  AND e.subject_principal_id=subject AND e.actor_principal_id=actor
                  AND e.event_type='platform.client_admin.onboarding_issued' AND e.outcome='success'
                  AND e.occurred_at>clock_timestamp()-interval '15 minutes')
   OR EXISTS (SELECT FROM bri.security_audit_events e WHERE e.tenant_id=t AND e.request_id=reference
              AND e.event_type='platform.client_admin.onboarding_sent') THEN
     RAISE EXCEPTION 'Customer onboarding outcome refused' USING ERRCODE='23505';
   END IF;
 END IF;
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
  VALUES(t,actor,subject,
         CASE stage WHEN 'issued' THEN 'platform.client_admin.onboarding_issued' ELSE 'platform.client_admin.onboarding_sent' END,
         result, CASE stage WHEN 'issued' THEN correlation ELSE reference END)
  RETURNING event_id INTO STRICT recorded;
 RETURN recorded;
END $$;

-- 4. Communication status per prepared administrator (latest issue and latest sending outcome).
CREATE FUNCTION bri.read_customer_admin_communications(uid uuid, sid uuid, issuer text, customer text)
 RETURNS TABLE(principal_id uuid, last_issued_at timestamptz, last_sent_at timestamptz, last_sent_outcome text,
               sent_count bigint)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT bri.platform_insight_session(uid, sid, issuer) OR NOT EXISTS
    (SELECT FROM bri.role_permissions r WHERE r.tenant_id=customer AND r.permission='platform:client_admin:manage') THEN
   RAISE EXCEPTION 'Customer directory denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY
 SELECT m.principal_id,
   (SELECT max(e.occurred_at) FROM bri.security_audit_events e WHERE e.tenant_id=customer AND e.subject_principal_id=m.principal_id
      AND e.event_type='platform.client_admin.onboarding_issued'),
   s.occurred_at, s.outcome,
   (SELECT count(*) FROM bri.security_audit_events e WHERE e.tenant_id=customer AND e.subject_principal_id=m.principal_id
      AND e.event_type='platform.client_admin.onboarding_sent' AND e.outcome='success')
 FROM bri.auth_tenant_memberships m
 LEFT JOIN LATERAL (SELECT e.occurred_at, e.outcome FROM bri.security_audit_events e
   WHERE e.tenant_id=customer AND e.subject_principal_id=m.principal_id AND e.event_type='platform.client_admin.onboarding_sent'
   ORDER BY e.occurred_at DESC, e.event_id DESC LIMIT 1) s ON true
 WHERE m.tenant_id=customer AND m.membership_type='admin'
 ORDER BY m.created_at, m.principal_id;
END $$;

-- 5. Platform audit history across managed customers. Names and mailboxes only for customer administrator
--    accounts (subjects); the acting account is shown by role. Keyset pagination, newest first.
CREATE FUNCTION bri.read_platform_audit(uid uuid, sid uuid, issuer text, customer text, subject uuid, event_kind text,
 event_outcome text, since timestamptz, until timestamptz, before_at timestamptz, before_id uuid, page_size integer)
 RETURNS TABLE(event_id uuid, occurred_at timestamptz, tenant_id text, customer_name text, event_type text, outcome text,
               actor_principal_id uuid, subject_principal_id uuid, subject_first_name text, subject_last_name text,
               subject_mailbox text)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE kinds text[] := ARRAY['platform.tenant.created','platform.client_admin.prepared','tenant.client_admin.confirmed',
  'platform.client.activated','platform.client_admin.suspended','tenant.client_admin.suspended',
  'platform.client_admin.recovery_prepared','platform.client_admin.onboarding_issued','platform.client_admin.onboarding_sent'];
BEGIN
 IF NOT bri.platform_insight_session(uid, sid, issuer) THEN
   RAISE EXCEPTION 'Platform audit denied' USING ERRCODE='42501';
 END IF;
 IF page_size IS NULL OR page_size < 1 OR page_size > 100 OR (before_at IS NULL) <> (before_id IS NULL)
 OR (event_kind IS NOT NULL AND NOT event_kind = ANY(kinds))
 OR (event_outcome IS NOT NULL AND event_outcome NOT IN ('success','denied','failure'))
 OR (since IS NOT NULL AND until IS NOT NULL AND since > until)
 OR (subject IS NOT NULL AND customer IS NULL) THEN
   RAISE EXCEPTION 'Invalid audit page' USING ERRCODE='22023';
 END IF;
 RETURN QUERY
 WITH page AS (
   SELECT e.event_id, e.occurred_at, e.tenant_id, n.display_name, e.event_type, e.outcome, e.actor_principal_id,
          e.subject_principal_id
   FROM bri.security_audit_events e JOIN bri.tenant_admin_policies p ON p.tenant_id=e.tenant_id
   JOIN bri.tenants n ON n.tenant_id=e.tenant_id
   WHERE e.event_type = ANY(kinds)
     AND (customer IS NULL OR e.tenant_id=customer)
     AND (subject IS NULL OR e.subject_principal_id=subject)
     AND (event_kind IS NULL OR e.event_type=event_kind)
     AND (event_outcome IS NULL OR e.outcome=event_outcome)
     AND (since IS NULL OR e.occurred_at>=since)
     AND (until IS NULL OR e.occurred_at<until)
     AND (before_at IS NULL OR (e.occurred_at, e.event_id) < (before_at, before_id))
   ORDER BY e.occurred_at DESC, e.event_id DESC LIMIT page_size + 1),
 subjects AS (
   SELECT DISTINCT ON (pg.subject_principal_id) pg.subject_principal_id, i.auth_user_id
   FROM page pg JOIN bri.auth_identity_links i ON i.principal_id=pg.subject_principal_id
   JOIN bri.auth_tenant_memberships m ON m.principal_id=pg.subject_principal_id AND m.tenant_id=pg.tenant_id
     AND m.membership_type='admin'
   WHERE i.provider_type='native' AND i.auth_issuer=issuer),
 accounts AS (
   SELECT s.subject_principal_id, a.first_name, a.last_name, a.mailbox FROM subjects s
   JOIN bri_iam_owner.customer_account_states((SELECT array_agg(auth_user_id) FROM subjects)) a ON a.auth_user_id=s.auth_user_id)
 SELECT pg.event_id, pg.occurred_at, pg.tenant_id, pg.display_name, pg.event_type, pg.outcome, pg.actor_principal_id,
        pg.subject_principal_id, a.first_name, a.last_name, a.mailbox
 FROM page pg LEFT JOIN accounts a ON a.subject_principal_id=pg.subject_principal_id
 ORDER BY pg.occurred_at DESC, pg.event_id DESC;
END $$;

REVOKE ALL ON FUNCTION bri.customer_admin_onboarding_target(text,uuid,uuid,text,timestamptz,uuid) FROM PUBLIC,bri_app;
REVOKE ALL ON FUNCTION bri.record_customer_admin_onboarding(text,uuid,uuid,text,timestamptz,uuid,text,text,uuid,uuid) FROM PUBLIC,bri_app;
REVOKE ALL ON FUNCTION bri.read_customer_admin_communications(uuid,uuid,text,text) FROM PUBLIC,bri_app;
REVOKE ALL ON FUNCTION bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri.customer_admin_onboarding_target(text,uuid,uuid,text,timestamptz,uuid),
  bri.record_customer_admin_onboarding(text,uuid,uuid,text,timestamptz,uuid,text,text,uuid,uuid),
  bri.read_customer_admin_communications(uuid,uuid,text,text),
  bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)
  TO bri_customer_admin_api;
