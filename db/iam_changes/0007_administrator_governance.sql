-- DEMO-09 Owner governance decision (10 Dec 2026). Separate extension after
-- 0006; never bundled with the accepted b7dd8389 manifest.
--  * Administrator eligibility is persistent: an active, native, non-platform
--    customer admin whose most recent provider MFA evidence is positive.
--    It no longer lapses when authentication freshness lapses. A provider
--    negative (factor removed/reset, recorded by 0011 as verified_until NULL),
--    any provider credential change (password or factor, 0011
--    latest_provider_change) after the evidence, an unconfirmed credential
--    operation, suspension, deactivation, deletion request or link loss still
--    removes it immediately. After a credential change the administrator
--    regains eligibility only by confirming again with a newer TOTP.
--    Eligibility now relies on provider security events arriving: monitor the
--    provider-event ingest (see deploy/BRI-BRSTUDIOS-DEPLOYMENT.md). Activation and client_is_operational therefore no longer
--    need simultaneous recent sign-in by both administrators.
--  * Explicit four-eyes approvals keep two distinct eligible accounts, with a
--    4-hour authentication freshness window (was 15 minutes).
--  * Ordinary administration is unchanged (one authorized administrator with
--    its existing action freshness).
DO $$ BEGIN
 IF to_regprocedure('bri.confirm_customer_administrator(uuid,text,timestamptz,uuid)') IS NULL THEN
   RAISE EXCEPTION 'Administrator governance requires the customer lifecycle extension';
 END IF;
END $$;

-- Same columns, so every dependent function/view keeps working unchanged.
CREATE OR REPLACE VIEW bri.governance_eligible AS
SELECT m.tenant_id,m.principal_id,i.auth_user_id
FROM bri.auth_tenant_memberships m
JOIN bri.auth_principals p USING (principal_id)
JOIN bri.client_totp_observations e USING (tenant_id,principal_id)
JOIN bri.auth_identity_links i ON (i.auth_user_id,i.principal_id,i.auth_issuer) =
                                 (e.auth_user_id,e.principal_id,e.auth_issuer)
WHERE m.membership_type='admin' AND m.status='active' AND p.status='active'
  AND p.deletion_requested_at IS NULL AND i.status='active' AND i.provider_type='native'
  AND i.auth_subject=i.auth_user_id::text
  -- Persistent: latest evidence must be a positive MFA observation already
  -- made; its 15-minute verified_until is an evidence field, not an expiry.
  AND e.observed_at <= clock_timestamp() AND e.verified_until IS NOT NULL
  AND NOT EXISTS (SELECT FROM bri.session_guards g WHERE g.principal_id=p.principal_id
                  AND g.latest_provider_change >= e.observed_at)
  AND NOT EXISTS (SELECT FROM bri.credential_operations c WHERE c.principal_id=p.principal_id
                  AND c.confirmed_at IS NULL)
  AND NOT EXISTS (SELECT FROM bri.platform_superadmins s WHERE s.principal_id=p.principal_id);
REVOKE ALL ON bri.governance_eligible FROM PUBLIC,bri_app;

-- Four-eyes approval actor: patch only the freshness fragment of the LIVE
-- definition (later migrations may have patched other parts in place).
DO $upgrade$
DECLARE definition text;
BEGIN
 definition := pg_get_functiondef('bri.approval_actor(text)'::regprocedure);
 IF array_length(string_to_array(definition, $new$stamp < clock_timestamp()-interval '4 hours'$new$), 1) = 2
    AND position('15 minutes' IN definition) = 0 THEN
   RETURN;  -- already applied: re-running 0007 is a no-op
 END IF;
 IF array_length(string_to_array(definition, $old$stamp < clock_timestamp()-interval '15 minutes'$old$), 1) <> 2 THEN
   RAISE EXCEPTION 'unexpected approval actor definition';
 END IF;
 EXECUTE replace(definition, $old$stamp < clock_timestamp()-interval '15 minutes'$old$,
                             $new$stamp < clock_timestamp()-interval '4 hours'$new$);
END $upgrade$;
