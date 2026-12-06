-- Owner-only fragment. Execute as actual project postgres; not an app migration.
-- The infrastructure login already has provider read authority. This exposes
-- only an exact identity predicate, never Auth credentials or user records.
DO $$ BEGIN
 IF session_user<>'postgres' OR current_user<>'postgres' OR current_database()<>'postgres'
 THEN RAISE EXCEPTION 'Actual installation infrastructure Owner required' USING ERRCODE='42501'; END IF;
END $$;
CREATE SCHEMA bri_iam_owner AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA bri_iam_owner FROM PUBLIC,bri_app;
GRANT USAGE ON SCHEMA bri_iam_owner TO bri_migrator;
CREATE FUNCTION bri_iam_owner.iam_provider_identity_exists(uid uuid, expected_email text) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user='postgres' AND EXISTS (
  SELECT FROM auth.users u WHERE u.id=uid AND u.email=expected_email
   AND u.email_confirmed_at IS NOT NULL AND u.raw_app_meta_data->>'provider'='email'
   AND NOT coalesce(u.is_anonymous,true) AND u.deleted_at IS NULL
   AND (u.banned_until IS NULL OR u.banned_until<=clock_timestamp()))
$$;
REVOKE ALL ON FUNCTION bri_iam_owner.iam_provider_identity_exists(uuid,text) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri_iam_owner.iam_provider_identity_exists(uuid,text) TO bri_migrator;
