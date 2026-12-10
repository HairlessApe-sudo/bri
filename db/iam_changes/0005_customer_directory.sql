-- Separate extension. Do not include in the accepted initial-preparation manifest.
CREATE POLICY customer_directory_tenants ON bri.tenants FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');

CREATE FUNCTION bri.read_platform_customers(uid uuid, sid uuid, issuer text, exact_customer text)
 RETURNS TABLE(tenant_id text, display_name text, activated boolean, eligible_administrators bigint, required_administrators integer)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE checked timestamptz := clock_timestamp();
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR NOT EXISTS (
   SELECT FROM bri.auth_identity_links i JOIN bri.auth_principals p USING(principal_id)
   JOIN bri.platform_superadmins g USING(principal_id) JOIN bri.auth_sessions s USING(auth_user_id,principal_id)
   WHERE i.auth_user_id=uid AND s.session_id=sid AND i.status='active' AND i.provider_type='native'
     AND i.auth_issuer=issuer AND i.auth_subject=uid::text AND p.status='active' AND p.deletion_requested_at IS NULL
     AND g.status='active' AND s.revoked_at IS NULL AND s.started_at<=checked
     AND checked<least(s.expires_at,s.started_at+interval '8 hours')
     AND NOT EXISTS(SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id AND c.confirmed_at IS NULL)
     AND EXISTS(SELECT FROM bri.provider_event_source e WHERE e.issuer=i.auth_issuer)
 ) THEN RAISE EXCEPTION 'Customer directory denied' USING ERRCODE='42501'; END IF;
 RETURN QUERY SELECT t.tenant_id,t.display_name,(a.tenant_id IS NOT NULL),coalesce(e.total,0),p.min_emergency_admins
 FROM bri.tenants t JOIN bri.tenant_admin_policies p ON p.tenant_id=t.tenant_id
 LEFT JOIN bri.client_activation a ON a.tenant_id=t.tenant_id
 LEFT JOIN LATERAL (SELECT count(*) AS total FROM bri.governance_eligible g WHERE g.tenant_id=t.tenant_id) e ON true
 WHERE exact_customer IS NULL OR t.tenant_id=exact_customer
 ORDER BY t.tenant_id LIMIT 101;
END $$;
REVOKE ALL ON FUNCTION bri.read_platform_customers(uuid,uuid,text,text) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri.read_platform_customers(uuid,uuid,text,text) TO bri_customer_admin_api;
