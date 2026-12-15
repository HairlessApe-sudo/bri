-- Release 2: read-only account facts for platform-provisioned customer administrators. Installed by the
-- infrastructure owner (postgres), like 0003: auth.users stays unreadable to bri_migrator and every login.
-- Each function answers only for session_user bri_customer_admin_api (called through bri_migrator-owned
-- SECURITY DEFINER functions that first prove platform authority) and returns no secret, hash or token.
DO $$ BEGIN
 IF session_user <> 'postgres' OR current_user <> 'postgres' OR current_database() <> 'postgres'
 OR to_regprocedure('bri_iam_owner.customer_identity_matches(uuid,text)') IS NULL THEN
   RAISE EXCEPTION 'Installation owner and 0003 required' USING ERRCODE='42501';
 END IF;
END $$;

-- Existing email-provider account for each requested mailbox (case-insensitive), or no row.
CREATE FUNCTION bri_iam_owner.customer_accounts_by_mailbox(mailboxes text[])
 RETURNS TABLE(mailbox text, auth_user_id uuid)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT m.mailbox, u.id FROM unnest(mailboxes) AS m(mailbox)
 JOIN auth.users u ON lower(u.email)=lower(m.mailbox)
 WHERE session_user='bri_customer_admin_api' AND cardinality(mailboxes) BETWEEN 1 AND 20
   AND u.raw_app_meta_data->>'provider'='email' AND NOT coalesce(u.is_anonymous,true) AND u.deleted_at IS NULL;
$$;

-- Provisioning state for given accounts: invitation, first sign-in, temporary password still to be changed.
CREATE FUNCTION bri_iam_owner.customer_account_states(ids uuid[])
 RETURNS TABLE(auth_user_id uuid, mailbox text, first_name text, last_name text, invited_at timestamptz,
               email_confirmed_at timestamptz, last_sign_in_at timestamptz, password_change_required boolean)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT u.id, u.email, left(u.raw_user_meta_data->>'first_name',80), left(u.raw_user_meta_data->>'last_name',80),
        u.invited_at, u.email_confirmed_at, u.last_sign_in_at,
        coalesce(u.raw_app_meta_data->>'bri_password_change_required','false')='true'
 FROM auth.users u WHERE session_user='bri_customer_admin_api' AND cardinality(ids) BETWEEN 1 AND 200 AND u.id=ANY(ids);
$$;

REVOKE ALL ON FUNCTION bri_iam_owner.customer_accounts_by_mailbox(text[]) FROM PUBLIC,bri_app;
REVOKE ALL ON FUNCTION bri_iam_owner.customer_account_states(uuid[]) FROM PUBLIC,bri_app;
GRANT EXECUTE ON FUNCTION bri_iam_owner.customer_accounts_by_mailbox(text[]) TO bri_migrator;
GRANT EXECUTE ON FUNCTION bri_iam_owner.customer_account_states(uuid[]) TO bri_migrator;
