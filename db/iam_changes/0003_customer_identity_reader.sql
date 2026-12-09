-- Install as infrastructure postgres, separately from the runtime migration.
DO $$ BEGIN
 IF session_user <> 'postgres' OR current_user <> 'postgres' OR current_database() <> 'postgres' THEN
   RAISE EXCEPTION 'Installation owner required' USING ERRCODE='42501';
 END IF;
END $$;
CREATE FUNCTION bri_iam_owner.customer_identity_matches(uid uuid, mailbox text) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user='bri_customer_admin_api' AND EXISTS (
   SELECT FROM auth.users u WHERE u.id=uid AND lower(u.email)=lower(mailbox)
     AND u.raw_app_meta_data->>'provider'='email' AND NOT coalesce(u.is_anonymous,true)
     AND u.deleted_at IS NULL AND (u.banned_until IS NULL OR u.banned_until<=clock_timestamp())
 );
$$;
REVOKE ALL ON FUNCTION bri_iam_owner.customer_identity_matches(uuid,text) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri_iam_owner.customer_identity_matches(uuid,text) TO bri_migrator;
