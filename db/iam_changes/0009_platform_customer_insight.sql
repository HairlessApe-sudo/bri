-- 0009 Platform customer insight (DEMO-11). Separate extension after 0005–0008.
-- Read-only. No table, column, constraint or existing-function change; it does not alter
-- the accepted IAM manifest or the 0005–0008 qualification package.
--
-- Three platform reads over information BRI already stores:
--   profile    : organisation type (tenants.sector), creation date, administrators prepared
--   structure  : organisation units (bri.org_nodes) — unit metadata only
--   audit      : platform-relevant customer lifecycle events (bri.security_audit_events)
-- Same caller rule as 0005 read_platform_customers: the dedicated login
-- bri_customer_admin_api acting for an active platform administrator with a live,
-- unrevoked native session. Platform authority never reads knowledge, documents,
-- financial or operational data, and customer-internal audit stays out of reach.

-- Internal: the 0005 platform-session predicate, in one place for the three reads.
CREATE FUNCTION bri.platform_insight_session(uid uuid, sid uuid, issuer text)
 RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user = 'bri_customer_admin_api' AND EXISTS (
   SELECT FROM bri.auth_identity_links i JOIN bri.auth_principals p USING(principal_id)
   JOIN bri.platform_superadmins g USING(principal_id) JOIN bri.auth_sessions s USING(auth_user_id,principal_id)
   WHERE i.auth_user_id=uid AND s.session_id=sid AND i.status='active' AND i.provider_type='native'
     AND i.auth_issuer=issuer AND i.auth_subject=uid::text AND p.status='active' AND p.deletion_requested_at IS NULL
     AND g.status='active' AND s.revoked_at IS NULL AND s.started_at<=clock_timestamp()
     AND clock_timestamp()<least(s.expires_at,s.started_at+interval '8 hours')
     AND NOT EXISTS(SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL)
     AND EXISTS(SELECT FROM bri.provider_event_source e WHERE e.issuer=i.auth_issuer))
$$;
REVOKE ALL ON FUNCTION bri.platform_insight_session(uuid,uuid,text) FROM PUBLIC, bri_app, bri_customer_admin_api;

-- Row access for the definer functions, only while the dedicated login is the session user.
CREATE POLICY platform_insight_structure ON bri.org_nodes FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY platform_insight_audit ON bri.security_audit_events FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL AND event_type IN (
   'platform.tenant.created','platform.client_admin.prepared','tenant.client_admin.confirmed',
   'platform.client.activated','platform.client_admin.suspended','tenant.client_admin.suspended',
   'platform.client_admin.recovery_prepared'));

CREATE FUNCTION bri.read_platform_customer_profiles(uid uuid, sid uuid, issuer text, exact_customer text)
 RETURNS TABLE(tenant_id text, sector text, created_at timestamptz, prepared_administrators bigint)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT bri.platform_insight_session(uid, sid, issuer) THEN
   RAISE EXCEPTION 'Customer directory denied' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT t.tenant_id, t.sector, t.created_at,
   (SELECT count(DISTINCT e.subject_principal_id) FROM bri.security_audit_events e
     WHERE e.tenant_id=t.tenant_id AND e.outcome='success'
       AND e.event_type IN ('platform.client_admin.prepared','platform.client_admin.recovery_prepared'))
 FROM bri.tenants t JOIN bri.tenant_admin_policies p ON p.tenant_id=t.tenant_id
 WHERE exact_customer IS NULL OR t.tenant_id=exact_customer
 ORDER BY t.tenant_id LIMIT 101;
END $$;

CREATE FUNCTION bri.read_platform_customer_structure(uid uuid, sid uuid, issuer text, customer text)
 RETURNS TABLE(node_id text, node_type text, display_name text, parent_node_id text, created_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT bri.platform_insight_session(uid, sid, issuer) THEN
   RAISE EXCEPTION 'Customer structure denied' USING ERRCODE='42501';
 END IF;
 -- Only customers managed by the platform (they carry an administrator policy).
 RETURN QUERY SELECT n.node_id, n.node_type, n.display_name, n.parent_node_id, n.created_at
 FROM bri.org_nodes n JOIN bri.tenant_admin_policies p ON p.tenant_id=n.tenant_id
 WHERE n.tenant_id=customer
 ORDER BY n.parent_node_id NULLS FIRST, n.display_name, n.node_id LIMIT 501;
END $$;

CREATE FUNCTION bri.read_platform_customer_audit(uid uuid, sid uuid, issuer text, customer text,
   before_at timestamptz, before_id uuid, event_kind text, page_size integer)
 RETURNS TABLE(event_id uuid, occurred_at timestamptz, event_type text, outcome text,
               actor_principal_id uuid, subject_principal_id uuid)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT bri.platform_insight_session(uid, sid, issuer) THEN
   RAISE EXCEPTION 'Customer audit denied' USING ERRCODE='42501';
 END IF;
 IF page_size IS NULL OR page_size < 1 OR page_size > 100 OR (before_at IS NULL) <> (before_id IS NULL) THEN
   RAISE EXCEPTION 'Invalid audit page' USING ERRCODE='22023';
 END IF;
 -- No request payloads, reasons, session or credential data: identifiers and outcome only.
 RETURN QUERY SELECT e.event_id, e.occurred_at, e.event_type, e.outcome, e.actor_principal_id, e.subject_principal_id
 FROM bri.security_audit_events e JOIN bri.tenant_admin_policies p ON p.tenant_id=e.tenant_id
 WHERE e.tenant_id=customer
   AND e.event_type IN ('platform.tenant.created','platform.client_admin.prepared','tenant.client_admin.confirmed',
     'platform.client.activated','platform.client_admin.suspended','tenant.client_admin.suspended',
     'platform.client_admin.recovery_prepared')
   AND (event_kind IS NULL OR e.event_type=event_kind)
   AND (before_at IS NULL OR (e.occurred_at, e.event_id) < (before_at, before_id))
 ORDER BY e.occurred_at DESC, e.event_id DESC LIMIT page_size + 1;
END $$;

REVOKE ALL ON FUNCTION bri.read_platform_customer_profiles(uuid,uuid,text,text) FROM PUBLIC, bri_app;
REVOKE ALL ON FUNCTION bri.read_platform_customer_structure(uuid,uuid,text,text) FROM PUBLIC, bri_app;
REVOKE ALL ON FUNCTION bri.read_platform_customer_audit(uuid,uuid,text,text,timestamptz,uuid,text,integer) FROM PUBLIC, bri_app;
GRANT EXECUTE ON FUNCTION bri.read_platform_customer_profiles(uuid,uuid,text,text) TO bri_customer_admin_api;
GRANT EXECUTE ON FUNCTION bri.read_platform_customer_structure(uuid,uuid,text,text) TO bri_customer_admin_api;
GRANT EXECUTE ON FUNCTION bri.read_platform_customer_audit(uuid,uuid,text,text,timestamptz,uuid,text,integer) TO bri_customer_admin_api;
