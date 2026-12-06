-- Explicit installation extension, outside automatic migration discovery.
-- Runner owns atomic transaction. Requires separately approved Owner reader.
DO $$ BEGIN
 IF session_user<>'bri_migrator' OR current_user<>'bri_migrator' OR current_database()<>'postgres'
 OR bri.am7_prefix_matches(true) IS DISTINCT FROM true
 THEN RAISE EXCEPTION 'Exact accepted installation and restricted migration login required'; END IF;
END $$;
CREATE TABLE bri.iam_installation (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 installation_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
 project_ref text NOT NULL CHECK(project_ref='bwqdyibvuecgthtatrtv'),
 organisation_ref text NOT NULL CHECK(organisation_ref='gcqyotxtrpfnghvsdagi'),
 environment text NOT NULL CHECK(environment='development'),
 package_sha256 text NOT NULL CHECK(package_sha256 ~ '^[0-9a-f]{64}$'),
 consumed_at timestamptz, principal_id uuid REFERENCES bri.auth_principals,
 CHECK ((consumed_at IS NULL)=(principal_id IS NULL))
);
INSERT INTO bri.iam_installation(project_ref,organisation_ref,environment,package_sha256)
 VALUES('bwqdyibvuecgthtatrtv','gcqyotxtrpfnghvsdagi','development',current_setting('bri.iam_package_digest'));
CREATE TABLE bri.iam_bootstrap_audit (
 event_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 installation_id uuid NOT NULL UNIQUE REFERENCES bri.iam_installation(installation_id),
 infrastructure_actor text NOT NULL CHECK(infrastructure_actor='postgres'),
 operation text NOT NULL DEFAULT 'initial_platform_bootstrap' CHECK(operation='initial_platform_bootstrap'),
 provider_user_id uuid NOT NULL, provider_issuer text NOT NULL,
 principal_id uuid NOT NULL REFERENCES bri.auth_principals,
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE bri.iam_installation ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.iam_installation FORCE ROW LEVEL SECURITY;
ALTER TABLE bri.iam_bootstrap_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.iam_bootstrap_audit FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.iam_installation,bri.iam_bootstrap_audit FROM PUBLIC,bri_app;
CREATE POLICY iam_installation_owner_read ON bri.iam_installation FOR SELECT TO bri_migrator USING(session_user='postgres');
CREATE POLICY iam_installation_consume ON bri.iam_installation FOR UPDATE TO bri_migrator
 USING(session_user='postgres' AND consumed_at IS NULL)
 WITH CHECK(session_user='postgres' AND consumed_at IS NOT NULL AND principal_id IS NOT NULL);
CREATE POLICY iam_bootstrap_audit_append ON bri.iam_bootstrap_audit FOR INSERT TO bri_migrator
 WITH CHECK(session_user='postgres' AND infrastructure_actor=session_user);
CREATE TRIGGER iam_bootstrap_audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON bri.iam_bootstrap_audit
 FOR EACH STATEMENT EXECUTE FUNCTION bri.deny_audit_mutation();
CREATE FUNCTION bri.iam_bootstrap_open() RETURNS boolean LANGUAGE sql STABLE
 SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user='postgres' AND current_user='bri_migrator'
 AND EXISTS(SELECT FROM bri.iam_installation WHERE consumed_at IS NULL)
$$;
REVOKE ALL ON FUNCTION bri.iam_bootstrap_open() FROM PUBLIC,bri_app;
CREATE POLICY iam_initial_principal ON bri.auth_principals FOR INSERT TO bri_migrator
 WITH CHECK(bri.iam_bootstrap_open() AND status='active' AND deletion_requested_at IS NULL);
CREATE POLICY iam_initial_identity ON bri.auth_identity_links FOR INSERT TO bri_migrator
 WITH CHECK(bri.iam_bootstrap_open() AND status='active' AND provider_type='native'
 AND auth_issuer='https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1' AND auth_subject=auth_user_id::text);
CREATE POLICY iam_initial_platform ON bri.platform_superadmins FOR INSERT TO bri_migrator
 WITH CHECK(bri.iam_bootstrap_open() AND status='active' AND created_by_principal_id=principal_id);
CREATE FUNCTION bri.bootstrap_platform_admin(installation uuid, project text, environment text, uid uuid, expected_email text)
 RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE s bri.iam_installation; who uuid; issuer constant text:='https://bwqdyibvuecgthtatrtv.supabase.co/auth/v1';
BEGIN
 IF session_user<>'postgres' OR current_database()<>'postgres'
 OR current_setting('transaction_isolation')<>'read committed'
 THEN RAISE EXCEPTION 'Infrastructure Owner installation operation only' USING ERRCODE='42501'; END IF;
 PERFORM bri.lock_user_provisioning_governance();
 SELECT * INTO s FROM bri.iam_installation FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Bootstrap closed or unavailable' USING ERRCODE='42501'; END IF;
 IF s.installation_id IS DISTINCT FROM installation OR s.project_ref IS DISTINCT FROM project
 OR s.environment IS DISTINCT FROM environment OR s.consumed_at IS NOT NULL
 OR uid IS NULL OR uid='00000000-0000-0000-0000-000000000000'::uuid
 OR bri_iam_owner.iam_provider_identity_exists(uid,expected_email) IS DISTINCT FROM true
 OR EXISTS(SELECT FROM bri.am7_permit) OR EXISTS(SELECT FROM bri.am7_consumed WHERE operation='appoint')
 OR EXISTS(SELECT FROM bri.platform_superadmins)
 THEN RAISE EXCEPTION 'Bootstrap unavailable or conflicting installation/provider state' USING ERRCODE='42501'; END IF;
 SELECT i.principal_id INTO who FROM bri.auth_identity_links i
 WHERE i.auth_user_id=uid OR (i.auth_issuer,i.auth_subject)=(issuer,uid::text)
 OR (i.provider_issuer,i.provider_subject)=(issuer,uid::text);
 IF FOUND THEN
  IF NOT EXISTS(SELECT FROM bri.auth_identity_links i JOIN bri.auth_principals p USING(principal_id)
   WHERE i.auth_user_id=uid AND i.principal_id=who AND i.auth_issuer=issuer AND i.auth_subject=uid::text
   AND i.provider_type='native' AND i.provider_issuer=issuer AND i.provider_subject=uid::text
   AND i.status='active' AND p.status='active' AND p.deletion_requested_at IS NULL)
   OR EXISTS(SELECT FROM bri.auth_tenant_memberships WHERE principal_id=who)
   OR EXISTS(SELECT FROM bri.auth_identity_links WHERE principal_id=who AND auth_user_id<>uid)
  THEN RAISE EXCEPTION 'Existing identity cannot be adopted' USING ERRCODE='42501'; END IF;
 ELSE
  who:=gen_random_uuid();
  INSERT INTO bri.auth_principals(principal_id,status) VALUES(who,'active');
  INSERT INTO bri.auth_identity_links(auth_user_id,principal_id,auth_issuer,auth_subject,provider_type,provider_issuer,provider_subject)
   VALUES(uid,who,issuer,uid::text,'native',issuer,uid::text);
 END IF;
 INSERT INTO bri.platform_superadmins(principal_id,status,created_by_principal_id) VALUES(who,'active',who);
 INSERT INTO bri.iam_bootstrap_audit(installation_id,infrastructure_actor,provider_user_id,provider_issuer,principal_id)
  VALUES(installation,session_user,uid,issuer,who);
 UPDATE bri.iam_installation SET consumed_at=clock_timestamp(),principal_id=who WHERE singleton;
 IF NOT FOUND THEN RAISE EXCEPTION 'Bootstrap consumption failed'; END IF;
 REVOKE EXECUTE ON FUNCTION bri.bootstrap_platform_admin(uuid,text,text,uuid,text) FROM postgres;
 RETURN who;
END $$;
REVOKE ALL ON FUNCTION bri.bootstrap_platform_admin(uuid,text,text,uuid,text) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri.bootstrap_platform_admin(uuid,text,text,uuid,text) TO postgres;
