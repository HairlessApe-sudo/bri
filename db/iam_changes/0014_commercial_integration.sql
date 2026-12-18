-- DB-7: customer service state and the BRS commercial integration (Stage B). Separate extension after 0013. Runs as
-- bri_migrator in one transaction (installer). Requires 0009-0013.
--
-- 1. Customer suspension (bri.customer_service_state). A suspended customer keeps all its data, structure, users,
--    roles, knowledge, audit history and module entitlements, but nobody can use its BRI environment:
--    - its memberships are invisible to the API role (restrictive policy), so no session or request reaches it;
--    - every table isolated by tenant context also refuses it (restrictive policies, defence in depth);
--    - the customer-administration reader, writer and setup actors refuse it;
--    - sessions of people whose only active organisation it is are revoked; people with another organisation keep
--      that one.
--    Reactivation restores access under the existing configuration (a new sign-in with the authenticator).
--    Until the BRS integration is live, the BRI platform administrator suspends and reactivates (TOTP within 60
--    minutes, authority over the customer, a recorded reason).
-- No credentials, tokens, links or message contents are stored anywhere in this package.

DO $$
BEGIN
 IF current_user <> 'bri_migrator'
 OR to_regclass('bri.customer_modules') IS NULL
 OR to_regprocedure('bri.customer_admin_reader(text,uuid,uuid,text)') IS NULL
 OR to_regprocedure('bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)') IS NULL
 OR to_regprocedure('bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamptz)') IS NULL
 OR to_regprocedure('bri.customer_lifecycle_actor(uuid,uuid,text,timestamptz)') IS NULL
 OR to_regprocedure('bri.customer_platform_authority(text,uuid)') IS NULL
 OR to_regprocedure('bri.invalidate_security_sessions(uuid,uuid,text,uuid,text)') IS NULL THEN
   RAISE EXCEPTION 'Commercial integration requires 0009-0013 and bri_migrator';
 END IF;
END $$;

-- ---------------------------------------------------------------- 0. audit vocabulary
CREATE FUNCTION bri.commercial_audit_events() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
 SELECT ARRAY['platform.customer.suspended','platform.customer.reactivated','platform.customer.provisioned',
              'platform.customer.linked','platform.customer.entitlements_applied','platform.customer.emergency_revision']
$$;
DO $$
DECLARE old_check text;
BEGIN
 SELECT pg_get_expr(conbin,conrelid) INTO STRICT old_check FROM pg_constraint
 WHERE conrelid='bri.security_audit_events'::regclass AND conname='security_audit_events_event_type_check';
 IF old_check NOT LIKE '%platform.customer.suspended%' THEN
  ALTER TABLE bri.security_audit_events DROP CONSTRAINT security_audit_events_event_type_check;
  EXECUTE format('ALTER TABLE bri.security_audit_events ADD CONSTRAINT security_audit_events_event_type_check CHECK ((%s) OR event_type IN (%s))',
    old_check, (SELECT string_agg(quote_literal(x), ',') FROM unnest(bri.commercial_audit_events()) u(x)));
 END IF;
END $$;
CREATE POLICY commercial_audit_guard ON bri.security_audit_events AS RESTRICTIVE FOR INSERT TO bri_app
 WITH CHECK (NOT event_type = ANY (bri.commercial_audit_events()));
CREATE POLICY commercial_audit ON bri.security_audit_events FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api' AND tenant_id IS NOT NULL AND event_type = ANY (bri.commercial_audit_events()));

-- Suspension and reactivation appear in the existing Platform Administration audit history.
DO $$
DECLARE definition text;
BEGIN
 definition := pg_get_functiondef('bri.read_platform_audit(uuid,uuid,text,text,uuid,text,text,timestamptz,timestamptz,timestamptz,uuid,integer)'::regprocedure);
 IF position('platform.customer.suspended' IN definition) = 0 THEN
   definition := replace(definition, '''platform.customer.setup_mode_ended''];',
     '''platform.customer.setup_mode_ended'',''platform.customer.suspended'',''platform.customer.reactivated'',''platform.customer.provisioned'',''platform.customer.linked'',''platform.customer.entitlements_applied'',''platform.customer.emergency_revision''];');
   IF position('platform.customer.suspended' IN definition) = 0 THEN
     RAISE EXCEPTION 'Platform audit reader has an unexpected definition';
   END IF;
   EXECUTE definition;  -- CREATE OR REPLACE keeps owner and ACL
 END IF;
END $$;

-- ---------------------------------------------------------------- 1. customer service state
CREATE TABLE bri.customer_service_state (
 tenant_id text PRIMARY KEY REFERENCES bri.tenants(tenant_id),
 status text NOT NULL CHECK (status IN ('active','suspended')),
 reason text NOT NULL CHECK (char_length(reason) BETWEEN 3 AND 500 AND reason !~ '[\x00-\x08\x0b-\x1f\x7f]'),
 changed_by uuid REFERENCES bri.auth_principals(principal_id),
 changed_via text NOT NULL CHECK (changed_via IN ('platform','integration','emergency')),
 changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK ((changed_via = 'integration') = (changed_by IS NULL)));
-- Every change, with its reason (append-only).
CREATE TABLE bri.customer_service_history (
 tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
 changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 status text NOT NULL CHECK (status IN ('active','suspended')),
 reason text NOT NULL,
 changed_by uuid REFERENCES bri.auth_principals(principal_id),
 changed_via text NOT NULL CHECK (changed_via IN ('platform','integration','emergency')),
 operator text CHECK (operator IS NULL OR char_length(operator) <= 200),
 request_id uuid NOT NULL,
 PRIMARY KEY (tenant_id, changed_at));
ALTER TABLE bri.customer_service_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_service_state FORCE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_service_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.customer_service_history FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.customer_service_state, bri.customer_service_history FROM PUBLIC;
-- Written only by the definer functions below; read by them (no direct access for any API role).
CREATE POLICY customer_service_state_owner ON bri.customer_service_state FOR ALL TO bri_migrator
 USING (session_user IN ('bri_customer_admin_api','bri_app','bri_migrator'))
 WITH CHECK (session_user='bri_customer_admin_api');
CREATE POLICY customer_service_history_read ON bri.customer_service_history FOR SELECT TO bri_migrator
 USING (session_user='bri_customer_admin_api');
CREATE POLICY customer_service_history_append ON bri.customer_service_history FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_customer_admin_api');

-- Is the customer suspended? Used by policies of the API role and by the actors. Reveals only this one fact.
CREATE FUNCTION bri.customer_suspended(t text) RETURNS boolean
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS (SELECT FROM bri.customer_service_state s WHERE s.tenant_id=t AND s.status='suspended')
$$;

-- Session start: are all of the caller's own active organisations suspended? (Distinguishes "suspended" from "no
-- access" for the sign-in message; reveals nothing about any other account.)
CREATE FUNCTION bri.own_organisations_suspended() RETURNS boolean
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 WITH mine AS (
  SELECT m.tenant_id FROM bri.auth_identity_links i
  JOIN bri.auth_tenant_memberships m USING(principal_id)
  WHERE session_user='bri_app' AND i.auth_user_id=nullif(current_setting('bri.auth_user_id',true),'')::uuid
    AND i.status='active' AND m.status='active')
 SELECT EXISTS (SELECT FROM mine) AND NOT EXISTS (SELECT FROM mine WHERE NOT bri.customer_suspended(mine.tenant_id))
$$;

-- The API role never sees a suspended customer's memberships: no session, no tenant context, no request.
CREATE POLICY membership_customer_not_suspended ON bri.auth_tenant_memberships AS RESTRICTIVE FOR SELECT TO bri_app
 USING (NOT bri.customer_suspended(tenant_id));

-- Defence in depth: every table isolated by tenant context refuses a suspended customer.
DO $$
DECLARE r record; n integer := 0;
BEGIN
 FOR r IN SELECT DISTINCT p.schemaname, p.tablename FROM pg_policies p
          WHERE p.schemaname='bri' AND p.policyname='tenant_context_isolation' AND 'bri_app' = ANY (p.roles)
 LOOP
   EXECUTE format('CREATE POLICY customer_not_suspended ON %I.%I AS RESTRICTIVE TO bri_app USING (NOT bri.customer_suspended(tenant_id)) '
                  'WITH CHECK (NOT bri.customer_suspended(tenant_id))', r.schemaname, r.tablename);
   n := n + 1;
 END LOOP;
 IF n = 0 THEN RAISE EXCEPTION 'No tenant-isolated tables found'; END IF;
END $$;

-- The customer-administration actors refuse a suspended customer (exact edits; anything unexpected stops here).
DO $$
DECLARE definition text; edited text;
  procs text[] := ARRAY['bri.customer_admin_reader(text,uuid,uuid,text)',
                        'bri.customer_admin_writer(text,uuid,uuid,text,timestamptz,uuid)',
                        'bri.customer_admin_setup_actor(text,uuid,uuid,text,timestamptz)'];
  olds text[] := ARRAY[
   '   AND EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t)' || chr(10),
   ' IF actor IS NULL OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN',
   ' IF NOT bri.customer_setup_active(t) OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN RETURN NULL; END IF;'];
  news text[] := ARRAY[
   '   AND EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) AND NOT bri.customer_suspended(t)' || chr(10),
   ' IF actor IS NULL OR bri.customer_suspended(t) OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN',
   ' IF bri.customer_suspended(t) OR NOT bri.customer_setup_active(t) OR NOT EXISTS (SELECT FROM bri.client_activation a WHERE a.tenant_id=t) THEN RETURN NULL; END IF;'];
BEGIN
 FOR i IN 1..3 LOOP
   definition := pg_get_functiondef(procs[i]::regprocedure);
   IF (length(definition) - length(replace(definition, olds[i], ''))) / length(olds[i]) <> 1 THEN
     RAISE EXCEPTION 'Unexpected definition of %', procs[i];
   END IF;
   edited := replace(definition, olds[i], news[i]);
   EXECUTE edited;  -- CREATE OR REPLACE keeps owner and ACL
 END LOOP;
END $$;

-- Platform suspension and reactivation (interim, and the emergency path after the integration is live).
CREATE FUNCTION bri.set_customer_service_state(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 suspend boolean, why text, correlation uuid) RETURNS TABLE(status text, changed_at timestamptz, sessions_ended integer)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
DECLARE actor uuid; previous text; target text; ended integer := 0; p uuid;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR t IS NULL OR suspend IS NULL OR correlation IS NULL THEN
   RAISE EXCEPTION 'Customer service change denied' USING ERRCODE='42501';
 END IF;
 why := btrim(coalesce(why, ''));
 IF char_length(why) < 3 OR char_length(why) > 500 OR why ~ '[\x00-\x08\x0b-\x1f\x7f]' THEN
   RAISE EXCEPTION 'Give a reason of 3 to 500 characters.' USING ERRCODE='22023';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT bri.customer_platform_authority(t,actor) THEN
   RAISE EXCEPTION 'Customer service change denied' USING ERRCODE='42501';
 END IF;
 -- A customer managed in BRS is suspended and reactivated there; BRI only has the emergency revision.
 IF to_regclass('bri.commercial_links') IS NOT NULL AND EXISTS (SELECT FROM bri.commercial_links l WHERE l.tenant_id=t) THEN
   RAISE EXCEPTION 'This customer is managed in the BRS Control Centre. Use an emergency change only in an incident.' USING ERRCODE='55000';
 END IF;
 target := CASE WHEN suspend THEN 'suspended' ELSE 'active' END;
 SELECT s.status INTO previous FROM bri.customer_service_state s WHERE s.tenant_id=t FOR UPDATE;
 IF coalesce(previous,'active') = target THEN
   RAISE EXCEPTION '%', CASE WHEN suspend THEN 'This customer is already suspended.' ELSE 'This customer is not suspended.' END
     USING ERRCODE='55000';
 END IF;
 INSERT INTO bri.customer_service_state AS s(tenant_id,status,reason,changed_by,changed_via)
 VALUES (t,target,why,actor,'platform')
 ON CONFLICT (tenant_id) DO UPDATE SET status=excluded.status, reason=excluded.reason, changed_by=excluded.changed_by,
   changed_via=excluded.changed_via, changed_at=clock_timestamp();
 INSERT INTO bri.customer_service_history(tenant_id,status,reason,changed_by,changed_via,request_id)
 VALUES (t,target,why,actor,'platform',correlation);
 IF suspend THEN
   -- End the sessions of people whose only active organisation this is. Others keep their other organisations;
   -- this one disappears from their next request.
   FOR p IN SELECT m.principal_id FROM bri.auth_tenant_memberships m
            WHERE m.tenant_id=t AND m.status='active'
              AND NOT EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=m.principal_id AND g.status='active')
              AND NOT EXISTS (SELECT FROM bri.auth_tenant_memberships o WHERE o.principal_id=m.principal_id AND o.status='active'
                              AND o.tenant_id<>t AND NOT bri.customer_suspended(o.tenant_id))
   LOOP
     PERFORM bri.invalidate_security_sessions(p, actor, 'membership', correlation, t);  -- organisation access withdrawn
     ended := ended + 1;
   END LOOP;
 END IF;
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,NULL,CASE WHEN suspend THEN 'platform.customer.suspended' ELSE 'platform.customer.reactivated' END,'success',correlation);
 RETURN QUERY SELECT s.status, s.changed_at, ended FROM bri.customer_service_state s WHERE s.tenant_id=t;
END $$;

-- Platform view: status, when, why and how, plus the recent history (platform administrators; no customer data).
CREATE FUNCTION bri.read_customer_service_state(uid uuid, sid uuid, issuer text, t text)
 RETURNS TABLE(status text, reason text, changed_at timestamptz, changed_via text, history jsonb)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF NOT bri.platform_insight_session(uid,sid,issuer) OR NOT EXISTS (SELECT FROM bri.tenants x WHERE x.tenant_id=t) THEN
   RAISE EXCEPTION 'Customer service state unavailable' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT coalesce(s.status,'active'), s.reason, s.changed_at, s.changed_via,
   coalesce((SELECT jsonb_agg(jsonb_build_object('status',h.status,'reason',h.reason,'at',h.changed_at,'via',h.changed_via)
                              ORDER BY h.changed_at DESC)
             FROM (SELECT * FROM bri.customer_service_history h WHERE h.tenant_id=t ORDER BY h.changed_at DESC LIMIT 20) h), '[]'::jsonb)
   FROM (SELECT 1) one LEFT JOIN bri.customer_service_state s ON s.tenant_id=t;
END $$;

-- Directory: the lifecycle status of every customer (platform administrators).
CREATE FUNCTION bri.read_customer_service_states(uid uuid, sid uuid, issuer text)
 RETURNS TABLE(tenant_id text, status text, changed_at timestamptz)
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
#variable_conflict use_column
BEGIN
 IF NOT bri.platform_insight_session(uid,sid,issuer) THEN
   RAISE EXCEPTION 'Customer service state unavailable' USING ERRCODE='42501';
 END IF;
 RETURN QUERY SELECT x.tenant_id, coalesce(s.status,'active'), s.changed_at
   FROM bri.tenants x LEFT JOIN bri.customer_service_state s USING(tenant_id) ORDER BY x.tenant_id;
END $$;

-- ---------------------------------------------------------------- grants
REVOKE ALL ON FUNCTION bri.commercial_audit_events(), bri.customer_suspended(text), bri.own_organisations_suspended(),
  bri.set_customer_service_state(text,uuid,uuid,text,timestamptz,boolean,text,uuid),
  bri.read_customer_service_state(uuid,uuid,text,text), bri.read_customer_service_states(uuid,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bri.commercial_audit_events() TO bri_app, bri_customer_admin_api;
GRANT EXECUTE ON FUNCTION bri.customer_suspended(text) TO bri_app, bri_customer_admin_api;
GRANT EXECUTE ON FUNCTION bri.own_organisations_suspended() TO bri_app;
GRANT EXECUTE ON FUNCTION bri.set_customer_service_state(text,uuid,uuid,text,timestamptz,boolean,text,uuid),
  bri.read_customer_service_state(uuid,uuid,text,text), bri.read_customer_service_states(uuid,uuid,text) TO bri_customer_admin_api;

-- ================================================================ 2. BRS commercial integration (contract v1)
-- The integration login bri_integration_api (created by the authorised commissioning step, INT-1/DB-7) executes only
-- the integration functions below. Every operation first verifies the BRS request signature in this database
-- (Ed25519, RFC 8032), the key's scope, the operator's permission and MFA freshness, the timestamp and the nonce, and
-- derives every parameter from the signed request it verified. Identifiers outside the signature are ignored.
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='bri_integration_api') THEN
   RAISE EXCEPTION 'The integration login bri_integration_api must exist before 0014';
 END IF;
END $$;

-- ---------------------------------------------------------------- 2.1 Ed25519 verification (internal)
CREATE FUNCTION bri.ed25519_le(b bytea) RETURNS numeric LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE r numeric := 0;
BEGIN
 FOR i IN REVERSE length(b)-1..0 LOOP r := r * 256 + get_byte(b, i); END LOOP;
 RETURN r;
END $$;
CREATE FUNCTION bri.ed25519_pow(b numeric, e numeric, m numeric) RETURNS numeric LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE r numeric := 1; x numeric := mod(b, m);
BEGIN
 WHILE e > 0 LOOP
   IF mod(e, 2) = 1 THEN r := mod(r * x, m); END IF;
   x := mod(x * x, m); e := div(e, 2);
 END LOOP;
 RETURN r;
END $$;
CREATE FUNCTION bri.ed25519_decode(b bytea) RETURNS numeric[] LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE p numeric := 2::numeric^255 - 19; d numeric; y numeric; sign int; u numeric; v numeric; x numeric; vx2 numeric;
BEGIN
 IF length(b) <> 32 THEN RETURN NULL; END IF;
 sign := CASE WHEN get_byte(b, 31) >= 128 THEN 1 ELSE 0 END;
 y := bri.ed25519_le(b) - sign * 2::numeric^255;
 IF y >= p THEN RETURN NULL; END IF;
 d := mod(p - mod(121665 * bri.ed25519_pow(121666, p - 2, p), p), p);
 u := mod(y * y - 1, p); v := mod(d * y * y + 1, p);
 x := mod(u * bri.ed25519_pow(v, 3, p) * bri.ed25519_pow(u * bri.ed25519_pow(v, 7, p), div(p - 5, 8), p), p);
 vx2 := mod(v * x * x, p);
 IF vx2 = u THEN NULL;
 ELSIF vx2 = mod(p - u, p) THEN x := mod(x * bri.ed25519_pow(2, div(p - 1, 4), p), p);
 ELSE RETURN NULL; END IF;
 IF x = 0 AND sign = 1 THEN RETURN NULL; END IF;
 IF mod(x, 2) <> sign THEN x := p - x; END IF;
 RETURN ARRAY[x, y, 1, mod(x * y, p)];
END $$;
CREATE FUNCTION bri.ed25519_add(a numeric[], b numeric[]) RETURNS numeric[] LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE p numeric := 2::numeric^255 - 19;
 d2 numeric := 16295367250680780974490674513165176452449235426866156013048779062215315747161;
 aa numeric; bb numeric; cc numeric; dd numeric; e numeric; f numeric; g numeric; h numeric;
BEGIN
 aa := mod((a[2] - a[1]) * (b[2] - b[1]), p); bb := mod((a[2] + a[1]) * (b[2] + b[1]), p);
 cc := mod(a[4] * d2 * b[4], p); dd := mod(2 * a[3] * b[3], p);
 e := bb - aa; f := dd - cc; g := dd + cc; h := bb + aa;
 RETURN ARRAY[mod(e * f, p), mod(g * h, p), mod(f * g, p), mod(e * h, p)];
END $$;
CREATE FUNCTION bri.ed25519_mul(s numeric, pt numeric[]) RETURNS numeric[] LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE q numeric[] := ARRAY[0, 1, 1, 0]::numeric[]; a numeric[] := pt;
BEGIN
 WHILE s > 0 LOOP
   IF mod(s, 2) = 1 THEN q := bri.ed25519_add(q, a); END IF;
   a := bri.ed25519_add(a, a); s := div(s, 2);
 END LOOP;
 RETURN q;
END $$;
-- Pure Ed25519 verification (RFC 8032 5.1.7, cofactorless; S >= L rejected).
CREATE FUNCTION bri.ed25519_verify(public_key bytea, message bytea, signature bytea) RETURNS boolean
 LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE p numeric := 2::numeric^255 - 19; l numeric := 2::numeric^252 + 27742317777372353535851937790883648493;
 a numeric[]; r numeric[]; s numeric; k numeric; base numeric[]; lhs numeric[]; rhs numeric[];
BEGIN
 IF length(public_key) <> 32 OR length(signature) <> 64 THEN RETURN false; END IF;
 a := bri.ed25519_decode(public_key); r := bri.ed25519_decode(substring(signature FROM 1 FOR 32));
 IF a IS NULL OR r IS NULL THEN RETURN false; END IF;
 s := bri.ed25519_le(substring(signature FROM 33 FOR 32));
 IF s >= l THEN RETURN false; END IF;
 k := mod(bri.ed25519_le(sha512(substring(signature FROM 1 FOR 32) || public_key || message)), l);
 base := ARRAY[15112221349535400772501151409588531511454012693041857206046113283949847762202,
               46316835694926478169428394003475163141307993866256225615783033603165251855960, 1, 0]::numeric[];
 base[4] := mod(base[1] * base[2], p);
 lhs := bri.ed25519_mul(s, base);
 rhs := bri.ed25519_add(r, bri.ed25519_mul(k, a));
 RETURN mod(lhs[1] * rhs[3] - rhs[1] * lhs[3], p) = 0 AND mod(lhs[2] * rhs[3] - rhs[2] * lhs[3], p) = 0;
END $$;
CREATE FUNCTION bri.b64url_decode(s text) RETURNS bytea LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN s ~ '^[A-Za-z0-9_-]*$' THEN decode(translate(s,'-_','+/') || repeat('=', (4 - length(s) % 4) % 4), 'base64') END
$$;
-- RFC 3986 percent-encoding of one query component (unreserved characters stay).
CREATE FUNCTION bri.integration_pct(s text) RETURNS text LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE b bytea := convert_to(s, 'UTF8'); out text := ''; c int;
BEGIN
 FOR i IN 0..length(b)-1 LOOP
   c := get_byte(b, i);
   IF (c BETWEEN 48 AND 57) OR (c BETWEEN 65 AND 90) OR (c BETWEEN 97 AND 122) OR c IN (45,46,95,126) THEN out := out || chr(c);
   ELSE out := out || '%' || upper(lpad(to_hex(c), 2, '0')); END IF;
 END LOOP;
 RETURN out;
END $$;

-- ---------------------------------------------------------------- 2.2 integration state
-- BRS public keys, registered only by the authorised commissioning step (bri.register_integration_key, migrator).
CREATE TABLE bri.integration_keys (
 key_id text PRIMARY KEY CHECK (key_id ~ '^[a-z0-9][a-z0-9-]{2,62}$'),
 public_key bytea NOT NULL CHECK (length(public_key) = 32),
 operations text[] NOT NULL CHECK (cardinality(operations) > 0),
 valid_from timestamptz NOT NULL,
 valid_until timestamptz NOT NULL CHECK (valid_until > valid_from),
 revoked_at timestamptz,
 registered_at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE bri.integration_nonces (
 key_id text NOT NULL REFERENCES bri.integration_keys(key_id),
 nonce text NOT NULL,
 seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (key_id, nonce));
-- One verified request per attempt; read by the operation functions within the same transaction only.
CREATE TABLE bri.integration_requests (
 request_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 key_id text NOT NULL REFERENCES bri.integration_keys(key_id),
 operation text NOT NULL,
 method text NOT NULL,
 path text NOT NULL,
 tenant_id text,
 administrator_id uuid,
 idempotency_key uuid,
 request_digest text NOT NULL,
 operator_sub text NOT NULL CHECK (char_length(operator_sub) BETWEEN 1 AND 100),
 operator_name text NOT NULL CHECK (char_length(operator_name) BETWEEN 1 AND 120),
 operator_permissions text[] NOT NULL,
 operator_aal text NOT NULL CHECK (operator_aal IN ('aal2','service')),
 body jsonb,
 query jsonb NOT NULL DEFAULT '[]',
 txid bigint NOT NULL DEFAULT txid_current(),
 verified_at timestamptz NOT NULL DEFAULT clock_timestamp());
-- Idempotency records hold only redacted responses (contract 1.1 §6).
CREATE TABLE bri.integration_idempotency (
 key_id text NOT NULL REFERENCES bri.integration_keys(key_id),
 idempotency_key uuid NOT NULL,
 request_digest text NOT NULL,
 status integer NOT NULL,
 response jsonb NOT NULL CHECK (position('"temporary_password": "' IN response::text) = 0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (key_id, idempotency_key));
-- One immutable link per tenant: the BRS environment reference and customer.
CREATE TABLE bri.commercial_links (
 tenant_id text PRIMARY KEY REFERENCES bri.tenants(tenant_id),
 brs_environment_ref text NOT NULL UNIQUE CHECK (brs_environment_ref ~ '^BRS-ENV-[0-9]{5,}$'),
 brs_customer_id uuid NOT NULL,
 linked_via text NOT NULL CHECK (linked_via IN ('provision','link')),
 linked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 request_id uuid NOT NULL);
-- Entitlement revisions per linked tenant (append-only). Revision 0 records the state at linking or provisioning.
CREATE TABLE bri.entitlement_revisions (
 tenant_id text NOT NULL REFERENCES bri.commercial_links(tenant_id),
 revision integer NOT NULL CHECK (revision >= 0),
 source text NOT NULL CHECK (source IN ('initial','brs','emergency')),
 modules jsonb NOT NULL,
 service_status text NOT NULL CHECK (service_status IN ('active','suspended')),
 reason text,
 acknowledged_emergency integer,
 operator text NOT NULL,
 applied_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 request_id uuid NOT NULL,
 PRIMARY KEY (tenant_id, revision));
-- The service principal that acts for BRS in BRI's audit history (no identity link: it can never sign in).
CREATE TABLE bri.integration_service_principal (
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 principal_id uuid NOT NULL UNIQUE REFERENCES bri.auth_principals(principal_id));
-- Seeded once during installation through a temporary, narrow policy that is dropped immediately (as 0006 did).
CREATE POLICY integration_service_principal_seed ON bri.auth_principals FOR INSERT TO bri_migrator
 WITH CHECK (session_user='bri_migrator' AND status='active' AND deletion_requested_at IS NULL);
CREATE POLICY integration_service_principal_seed_read ON bri.auth_principals FOR SELECT TO bri_migrator
 USING (session_user='bri_migrator');
DO $$
DECLARE p uuid;
BEGIN
 INSERT INTO bri.auth_principals(status) VALUES ('active') RETURNING principal_id INTO p;
 INSERT INTO bri.integration_service_principal(principal_id) VALUES (p);
END $$;
DROP POLICY integration_service_principal_seed ON bri.auth_principals;
DROP POLICY integration_service_principal_seed_read ON bri.auth_principals;

DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['integration_keys','integration_nonces','integration_requests','integration_idempotency',
                          'commercial_links','entitlement_revisions','integration_service_principal'] LOOP
   EXECUTE format('ALTER TABLE bri.%I ENABLE ROW LEVEL SECURITY', t);
   EXECUTE format('ALTER TABLE bri.%I FORCE ROW LEVEL SECURITY', t);
   EXECUTE format('REVOKE ALL ON bri.%I FROM PUBLIC', t);
 END LOOP;
END $$;
-- Owner policies: effective only inside the integration login's calls (and platform reads where stated).
CREATE POLICY integration_keys_read ON bri.integration_keys FOR SELECT TO bri_migrator
 USING (session_user IN ('bri_integration_api','bri_migrator'));
CREATE POLICY integration_keys_register ON bri.integration_keys FOR INSERT TO bri_migrator WITH CHECK (session_user='bri_migrator');
CREATE POLICY integration_keys_revoke ON bri.integration_keys FOR UPDATE TO bri_migrator
 USING (session_user='bri_migrator' AND revoked_at IS NULL) WITH CHECK (session_user='bri_migrator');
CREATE POLICY integration_nonces_use ON bri.integration_nonces FOR ALL TO bri_migrator
 USING (session_user='bri_integration_api') WITH CHECK (session_user='bri_integration_api');
CREATE POLICY integration_requests_use ON bri.integration_requests FOR ALL TO bri_migrator
 USING (session_user='bri_integration_api') WITH CHECK (session_user='bri_integration_api');
CREATE POLICY integration_idempotency_use ON bri.integration_idempotency FOR ALL TO bri_migrator
 USING (session_user='bri_integration_api') WITH CHECK (session_user='bri_integration_api');
CREATE POLICY commercial_links_read ON bri.commercial_links FOR SELECT TO bri_migrator
 USING (session_user IN ('bri_integration_api','bri_customer_admin_api'));
CREATE POLICY commercial_links_insert ON bri.commercial_links FOR INSERT TO bri_migrator WITH CHECK (session_user='bri_integration_api');
CREATE POLICY entitlement_revisions_read ON bri.entitlement_revisions FOR SELECT TO bri_migrator
 USING (session_user IN ('bri_integration_api','bri_customer_admin_api'));
CREATE POLICY entitlement_revisions_append ON bri.entitlement_revisions FOR INSERT TO bri_migrator
 WITH CHECK (session_user IN ('bri_integration_api','bri_customer_admin_api'));
CREATE POLICY integration_service_principal_read ON bri.integration_service_principal FOR SELECT TO bri_migrator
 USING (session_user IN ('bri_integration_api','bri_customer_admin_api','bri_migrator'));

-- Integration twins of the owner write policies on the operational tables the integration changes: exact copies with
-- the login name replaced, so the integration path has exactly the access the platform path has, and only inside the
-- definer functions the integration login may execute. The readback proves every twin is an exact copy.
CREATE FUNCTION bri.integration_twin_tables() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
 SELECT ARRAY['tenants','org_nodes','tenant_admin_policies','app_roles','role_permissions','customer_modules',
              'customer_setup_mode','client_activation','customer_service_state','customer_service_history']
$$;
DO $$
DECLARE r record; n integer := 0; q text; c text;
BEGIN
 FOR r IN SELECT p.* FROM pg_policies p
          WHERE p.schemaname='bri' AND p.tablename = ANY (bri.integration_twin_tables()) AND p.permissive='PERMISSIVE'
            AND p.roles = ARRAY['bri_migrator']::name[]
            AND (position('bri_customer_admin_api' IN coalesce(p.qual,'')) > 0 OR position('bri_customer_admin_api' IN coalesce(p.with_check,'')) > 0)
 LOOP
   q := replace(r.qual, 'bri_customer_admin_api', 'bri_integration_api');
   c := replace(r.with_check, 'bri_customer_admin_api', 'bri_integration_api');
   EXECUTE format('CREATE POLICY %I ON bri.%I FOR %s TO bri_migrator%s%s', left(r.policyname, 50) || '_integration', r.tablename, r.cmd,
                  CASE WHEN q IS NOT NULL THEN ' USING (' || q || ')' ELSE '' END,
                  CASE WHEN c IS NOT NULL THEN ' WITH CHECK (' || c || ')' ELSE '' END);
   n := n + 1;
 END LOOP;
 IF n = 0 THEN RAISE EXCEPTION 'No owner policies to twin'; END IF;
END $$;

-- ---------------------------------------------------------------- 2.3 key registration (commissioning, INT-1)
CREATE FUNCTION bri.register_integration_key(id text, public_key_b64url text, ops text[], valid_days integer)
 RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user <> 'bri_migrator' OR valid_days NOT BETWEEN 1 AND 800
 OR NOT ops <@ bri.integration_operations() THEN
   RAISE EXCEPTION 'Integration key registration denied' USING ERRCODE='42501';
 END IF;
 INSERT INTO bri.integration_keys(key_id,public_key,operations,valid_from,valid_until)
 VALUES (id, bri.b64url_decode(public_key_b64url), ops, clock_timestamp(), clock_timestamp() + make_interval(days => valid_days));
END $$;
CREATE FUNCTION bri.revoke_integration_key(id text) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user <> 'bri_migrator' THEN RAISE EXCEPTION 'Integration key revocation denied' USING ERRCODE='42501'; END IF;
 UPDATE bri.integration_keys SET revoked_at=clock_timestamp() WHERE key_id=id AND revoked_at IS NULL;
 IF NOT FOUND THEN RAISE EXCEPTION 'Unknown or already revoked integration key' USING ERRCODE='P0002'; END IF;
END $$;

-- ---------------------------------------------------------------- 2.4 operations and request verification
CREATE FUNCTION bri.integration_operations() RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
 SELECT ARRAY['capabilities','environments.lookup','environments.read','environments.provision','environments.link',
              'entitlements.sync','onboarding.administrators','onboarding.credentials','onboarding.activation',
              'onboarding.recovery','actions.setup_mode']
$$;
-- method, path pattern, operation, permission, mutation
CREATE FUNCTION bri.integration_route(m text, path text, OUT operation text, OUT permission text, OUT tenant text, OUT administrator uuid)
 LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE parts text[]; t text := '(tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9])';
BEGIN
 IF m = 'GET' AND path = '/integration/v1/capabilities' THEN operation := 'capabilities'; permission := 'bri.customers.read';
 ELSIF m = 'GET' AND path = '/integration/v1/environments' THEN operation := 'environments.lookup'; permission := 'bri.customers.read';
 ELSIF m = 'POST' AND path = '/integration/v1/environments' THEN operation := 'environments.provision'; permission := 'bri.customers.provision';
 ELSIF m = 'POST' AND path = '/integration/v1/environments/link' THEN operation := 'environments.link'; permission := 'bri.customers.provision';
 ELSE
   parts := regexp_match(path, '^/integration/v1/environments/' || t || '(/.*)?$');
   IF parts IS NULL THEN RETURN; END IF;
   tenant := parts[1];
   IF m = 'GET' AND parts[2] IS NULL THEN operation := 'environments.read'; permission := 'bri.customers.read';
   ELSIF m = 'PUT' AND parts[2] = '/entitlements' THEN operation := 'entitlements.sync'; permission := 'bri.entitlements.manage';
   ELSIF m = 'POST' AND parts[2] = '/administrators' THEN operation := 'onboarding.administrators'; permission := 'bri.onboarding.manage';
   ELSIF m = 'POST' AND parts[2] ~ '^/administrators/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/credentials$' THEN
     operation := 'onboarding.credentials'; permission := 'bri.onboarding.manage'; administrator := substring(parts[2] FROM 17 FOR 36)::uuid;
   ELSIF m = 'POST' AND parts[2] = '/activation' THEN operation := 'onboarding.activation'; permission := 'bri.onboarding.manage';
   ELSIF m = 'POST' AND parts[2] = '/recovery-administrators' THEN operation := 'onboarding.recovery'; permission := 'bri.onboarding.manage';
   ELSIF m = 'PUT' AND parts[2] = '/actions/setup_mode' THEN operation := 'actions.setup_mode'; permission := 'bri.setup_mode.manage';
   ELSE tenant := NULL; END IF;
 END IF;
END $$;

-- Verify one signed request (contract 1.1 §3-§4). Errors are 'integration:<code>' with SQLSTATE 28000 (authentication),
-- 42501 (authorisation) or 22023 (malformed). Returns the verified request id and its operation.
CREATE FUNCTION bri.integration_verify(key text, ts text, nonce text, idem text, m text, path text, query jsonb,
 operator text, body bytea, signature text, OUT request_id uuid, OUT operation text, OUT tenant text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE k bri.integration_keys; at timestamptz; canonical text; op jsonb; mfa timestamptz; route record; q text;
  mutation boolean := m IN ('POST','PUT'); parsed jsonb; digest text; sig bytea; perms text[];
BEGIN
 IF session_user <> 'bri_integration_api' THEN RAISE EXCEPTION 'integration:operation_not_permitted' USING ERRCODE='42501'; END IF;
 IF key IS NULL OR ts IS NULL OR nonce IS NULL OR m IS NULL OR path IS NULL OR operator IS NULL OR signature IS NULL
 OR m NOT IN ('GET','POST','PUT') OR ts !~ '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$' OR nonce !~ '^[A-Za-z0-9_-]{22,64}$'
 OR (mutation AND (idem IS NULL OR idem !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'))
 OR (NOT mutation AND idem IS NOT NULL) OR jsonb_typeof(coalesce(query,'[]')) <> 'array'
 OR (NOT mutation AND length(coalesce(body,''::bytea)) > 0) OR length(coalesce(body,''::bytea)) > 16384 THEN
   RAISE EXCEPTION 'integration:bad_request' USING ERRCODE='22023';
 END IF;
 SELECT * INTO k FROM bri.integration_keys WHERE key_id=key;
 IF NOT FOUND THEN RAISE EXCEPTION 'integration:unknown_key' USING ERRCODE='28000'; END IF;
 IF k.revoked_at IS NOT NULL OR clock_timestamp() NOT BETWEEN k.valid_from AND k.valid_until THEN
   RAISE EXCEPTION 'integration:key_not_valid' USING ERRCODE='28000';
 END IF;
 at := ts::timestamptz;
 IF abs(extract(epoch FROM clock_timestamp() - at)) > 300 THEN RAISE EXCEPTION 'integration:timestamp_out_of_range' USING ERRCODE='28000'; END IF;
 SELECT string_agg(x.pair, '&' ORDER BY x.pair) INTO q FROM (
   SELECT bri.integration_pct(e->>0) || '=' || bri.integration_pct(e->>1) AS pair FROM jsonb_array_elements(coalesce(query,'[]')) e) x;
 canonical := concat_ws(chr(10), 'BRI-INTEGRATION-V1', m, path, coalesce(q,''), ts, nonce, coalesce(idem,''), key,
   encode(sha256(convert_to(operator,'UTF8')),'hex'), encode(sha256(coalesce(body,''::bytea)),'hex'));
 sig := bri.b64url_decode(signature);
 IF sig IS NULL OR length(sig) <> 64 OR NOT bri.ed25519_verify(k.public_key, convert_to(canonical,'UTF8'), sig) THEN
   RAISE EXCEPTION 'integration:invalid_signature' USING ERRCODE='28000';
 END IF;
 -- Replay: one use per nonce and key (nonces older than 24 hours are dropped).
 DELETE FROM bri.integration_nonces n WHERE n.seen_at < clock_timestamp() - interval '24 hours';
 BEGIN
   INSERT INTO bri.integration_nonces(key_id,nonce) VALUES (key, nonce);
 EXCEPTION WHEN unique_violation THEN
   RAISE EXCEPTION 'integration:nonce_reused' USING ERRCODE='28000';
 END;
 -- Operator assertion (signed above).
 BEGIN
   op := convert_from(bri.b64url_decode(operator),'UTF8')::jsonb;
 EXCEPTION WHEN OTHERS THEN RAISE EXCEPTION 'integration:operator_invalid' USING ERRCODE='42501';
 END;
 IF op IS NULL OR jsonb_typeof(op) <> 'object' OR jsonb_typeof(op->'permissions') <> 'array'
 OR coalesce(op->>'sub','') = '' OR char_length(op->>'sub') > 100 OR coalesce(op->>'name','') = '' OR char_length(op->>'name') > 120
 OR op->>'aal' NOT IN ('aal2','service') THEN
   RAISE EXCEPTION 'integration:operator_invalid' USING ERRCODE='42501';
 END IF;
 perms := ARRAY(SELECT jsonb_array_elements_text(op->'permissions'));
 SELECT * INTO route FROM bri.integration_route(m, path);
 IF route.operation IS NULL THEN RAISE EXCEPTION 'integration:not_found' USING ERRCODE='P0002'; END IF;
 IF op->>'aal' = 'service' THEN
   IF mutation OR op->>'sub' <> 'service:brs-reconciliation' OR perms <> ARRAY['bri.customers.read'] THEN
     RAISE EXCEPTION 'integration:operator_invalid' USING ERRCODE='42501';
   END IF;
 ELSE
   BEGIN
     mfa := (op->>'mfa_at')::timestamptz;
   EXCEPTION WHEN OTHERS THEN RAISE EXCEPTION 'integration:operator_invalid' USING ERRCODE='42501';
   END;
   IF mfa IS NULL OR mfa > clock_timestamp() + interval '300 seconds' THEN RAISE EXCEPTION 'integration:operator_invalid' USING ERRCODE='42501'; END IF;
   IF mutation AND mfa < clock_timestamp() - interval '60 minutes' THEN RAISE EXCEPTION 'integration:operator_mfa_stale' USING ERRCODE='42501'; END IF;
   IF NOT mutation AND mfa < clock_timestamp() - interval '12 hours' THEN RAISE EXCEPTION 'integration:operator_mfa_stale' USING ERRCODE='42501'; END IF;
 END IF;
 IF NOT route.permission = ANY (perms) THEN RAISE EXCEPTION 'integration:operator_not_permitted' USING ERRCODE='42501'; END IF;
 IF NOT route.operation = ANY (k.operations) THEN RAISE EXCEPTION 'integration:operation_not_permitted' USING ERRCODE='42501'; END IF;
 IF mutation THEN
   BEGIN
     parsed := convert_from(body,'UTF8')::jsonb;
   EXCEPTION WHEN OTHERS THEN RAISE EXCEPTION 'integration:bad_request' USING ERRCODE='22023';
   END;
   IF jsonb_typeof(parsed) <> 'object' THEN RAISE EXCEPTION 'integration:bad_request' USING ERRCODE='22023'; END IF;
 END IF;
 digest := encode(sha256(convert_to(concat_ws(chr(10), m, path, coalesce(q,''), encode(sha256(coalesce(body,''::bytea)),'hex')),'UTF8')),'hex');
 INSERT INTO bri.integration_requests AS r(key_id,operation,method,path,tenant_id,administrator_id,idempotency_key,request_digest,
   operator_sub,operator_name,operator_permissions,operator_aal,body,query)
 VALUES (key, route.operation, m, path, route.tenant, route.administrator, idem::uuid, digest, op->>'sub', op->>'name', perms,
   op->>'aal', parsed, coalesce(query,'[]'))
 RETURNING r.request_id, r.operation, r.tenant_id INTO request_id, operation, tenant;
END $$;

-- The verified request of this transaction (operation functions accept only that).
CREATE FUNCTION bri.integration_request(rid uuid, expected text) RETURNS bri.integration_requests
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.integration_requests;
BEGIN
 SELECT * INTO r FROM bri.integration_requests x WHERE x.request_id=rid AND x.txid=txid_current() AND x.operation=expected;
 IF NOT FOUND OR session_user <> 'bri_integration_api' THEN RAISE EXCEPTION 'integration:operation_not_permitted' USING ERRCODE='42501'; END IF;
 RETURN r;
END $$;

-- Idempotency: a stored (redacted) response for this key, or NULL. A different request under the same key conflicts.
CREATE FUNCTION bri.integration_replay(rid uuid, OUT status integer, OUT response jsonb)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.integration_requests; i bri.integration_idempotency;
BEGIN
 SELECT * INTO r FROM bri.integration_requests x WHERE x.request_id=rid AND x.txid=txid_current();
 IF NOT FOUND OR session_user <> 'bri_integration_api' THEN RAISE EXCEPTION 'integration:operation_not_permitted' USING ERRCODE='42501'; END IF;
 IF r.idempotency_key IS NULL THEN RETURN; END IF;
 DELETE FROM bri.integration_idempotency d WHERE d.created_at < clock_timestamp() - interval '7 days';
 SELECT * INTO i FROM bri.integration_idempotency x WHERE x.key_id=r.key_id AND x.idempotency_key=r.idempotency_key;
 IF NOT FOUND THEN RETURN; END IF;
 IF i.request_digest <> r.request_digest THEN RAISE EXCEPTION 'integration:idempotency_conflict' USING ERRCODE='23505'; END IF;
 status := i.status; response := i.response;
END $$;
-- Redact every temporary_password before storing (the live response is the only place it ever exists).
CREATE FUNCTION bri.integration_redact(j jsonb) RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE jsonb_typeof(j)
   WHEN 'object' THEN (SELECT coalesce(jsonb_object_agg(k, CASE WHEN k='temporary_password' AND v <> 'null'::jsonb THEN 'null'::jsonb ELSE bri.integration_redact(v) END)
                              || CASE WHEN j ? 'temporary_password' AND j->'temporary_password' <> 'null'::jsonb
                                      THEN '{"temporary_password_redacted":true}'::jsonb ELSE '{}'::jsonb END, '{}'::jsonb)
                       FROM jsonb_each(j) e(k, v))
   WHEN 'array' THEN (SELECT coalesce(jsonb_agg(bri.integration_redact(v) ORDER BY n), '[]'::jsonb) FROM jsonb_array_elements(j) WITH ORDINALITY a(v, n))
   ELSE j END
$$;
CREATE FUNCTION bri.integration_remember(rid uuid, st integer, response jsonb) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.integration_requests;
BEGIN
 SELECT * INTO r FROM bri.integration_requests x WHERE x.request_id=rid AND x.txid=txid_current();
 IF NOT FOUND OR session_user <> 'bri_integration_api' THEN RAISE EXCEPTION 'integration:operation_not_permitted' USING ERRCODE='42501'; END IF;
 IF r.idempotency_key IS NULL THEN RETURN; END IF;
 INSERT INTO bri.integration_idempotency(key_id,idempotency_key,request_digest,status,response)
 VALUES (r.key_id, r.idempotency_key, r.request_digest, st, bri.integration_redact(response))
 ON CONFLICT DO NOTHING;
END $$;

-- ---------------------------------------------------------------- 2.5 grants (part 2a)
GRANT USAGE ON SCHEMA bri TO bri_integration_api;
REVOKE ALL ON FUNCTION bri.ed25519_le(bytea), bri.ed25519_pow(numeric,numeric,numeric), bri.ed25519_decode(bytea),
  bri.ed25519_add(numeric[],numeric[]), bri.ed25519_mul(numeric,numeric[]), bri.ed25519_verify(bytea,bytea,bytea),
  bri.b64url_decode(text), bri.integration_pct(text), bri.integration_twin_tables(), bri.integration_operations(),
  bri.integration_route(text,text), bri.register_integration_key(text,text,text[],integer), bri.revoke_integration_key(text),
  bri.integration_verify(text,text,text,text,text,text,jsonb,text,bytea,text), bri.integration_request(uuid,text),
  bri.integration_replay(uuid), bri.integration_redact(jsonb), bri.integration_remember(uuid,integer,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bri.integration_verify(text,text,text,text,text,text,jsonb,text,bytea,text),
  bri.integration_replay(uuid), bri.integration_remember(uuid,integer,jsonb) TO bri_integration_api;

-- ---------------------------------------------------------------- 2.6 operations (part 2b): environments and entitlements
-- Errors: RAISE 'integration:<code>' with an optional JSON HINT for details.
CREATE FUNCTION bri.integration_actor() RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT principal_id FROM bri.integration_service_principal
$$;

-- The environment as BRS may see it (contract §7.2). Administrators are listed by account only; their names and
-- addresses are added by the BRI API from the identity provider.
CREATE FUNCTION bri.integration_environment(t text) RETURNS jsonb
 LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE l bri.commercial_links; x bri.tenants; e bri.entitlement_revisions; s bri.customer_service_state; a bri.client_activation;
  m bri.customer_setup_mode; emergency integer; admins jsonb; status text;
BEGIN
 SELECT * INTO l FROM bri.commercial_links WHERE tenant_id=t;
 IF NOT FOUND THEN RAISE EXCEPTION 'integration:environment_not_linked' USING ERRCODE='P0002'; END IF;
 SELECT * INTO x FROM bri.tenants WHERE tenant_id=t;
 SELECT * INTO e FROM bri.entitlement_revisions r WHERE r.tenant_id=t ORDER BY r.revision DESC LIMIT 1;
 SELECT max(r.revision) INTO emergency FROM bri.entitlement_revisions r WHERE r.tenant_id=t AND r.source='emergency'
   AND NOT EXISTS (SELECT FROM bri.entitlement_revisions k WHERE k.tenant_id=t AND k.acknowledged_emergency=r.revision);
 SELECT * INTO s FROM bri.customer_service_state WHERE tenant_id=t;
 SELECT * INTO a FROM bri.client_activation WHERE tenant_id=t;
 SELECT * INTO m FROM bri.customer_setup_mode WHERE tenant_id=t;
 status := CASE WHEN m.tenant_id IS NULL THEN CASE WHEN clock_timestamp() >= x.created_at + interval '90 days' THEN 'unavailable' ELSE 'not_used' END
                WHEN m.ended_at IS NOT NULL THEN 'ended_early' WHEN clock_timestamp() >= m.expires_at THEN 'expired' ELSE 'active' END;
 SELECT coalesce(jsonb_agg(jsonb_build_object('administrator_id', mm.principal_id, 'account_id', i.auth_user_id,
          'membership_status', mm.status, 'eligible', EXISTS (SELECT FROM bri.governance_eligible g WHERE g.tenant_id=t AND g.principal_id=mm.principal_id),
          'prepared_at', mm.created_at) ORDER BY mm.created_at), '[]'::jsonb)
   INTO admins
   FROM bri.auth_tenant_memberships mm JOIN bri.auth_identity_links i USING(principal_id)
  WHERE mm.tenant_id=t AND mm.membership_type='admin' AND i.provider_type='native';
 RETURN jsonb_build_object(
  'tenant_id', t, 'brs_environment_ref', l.brs_environment_ref, 'brs_customer_id', l.brs_customer_id,
  'name', x.display_name, 'created_at', x.created_at, 'linked_at', l.linked_at,
  'service_status', coalesce(s.status,'active'), 'service_changed_at', s.changed_at,
  'entitlements', jsonb_build_object('revision', e.revision, 'source', CASE WHEN e.source='initial' THEN 'brs' ELSE e.source END,
     'applied_at', e.applied_at, 'modules', e.modules, 'service_status', e.service_status,
     'reconciliation_required', emergency IS NOT NULL, 'emergency_revision', emergency),
  'activation', jsonb_build_object('activated', a.tenant_id IS NOT NULL, 'activated_at', a.activated_at,
     'eligible_administrators', bri.customer_eligible_admins(t), 'minimum_eligible_administrators', 2),
  'administrators', admins,
  'setup_mode', jsonb_build_object('status', status, 'enabled_at', m.enabled_at, 'expires_at', m.expires_at, 'ended_at', m.ended_at,
     'available_until', x.created_at + interval '90 days'));
END $$;

CREATE FUNCTION bri.integration_read(rid uuid) RETURNS jsonb
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.integration_requests; ref text; t text;
BEGIN
 SELECT * INTO r FROM bri.integration_requests x WHERE x.request_id=rid AND x.txid=txid_current()
   AND x.operation IN ('environments.read','environments.lookup');
 IF NOT FOUND OR session_user <> 'bri_integration_api' THEN RAISE EXCEPTION 'integration:operation_not_permitted' USING ERRCODE='42501'; END IF;
 IF r.operation = 'environments.read' THEN
   t := r.tenant_id;
   IF NOT EXISTS (SELECT FROM bri.tenants x WHERE x.tenant_id=t) THEN RAISE EXCEPTION 'integration:environment_not_found' USING ERRCODE='P0002'; END IF;
 ELSE
   IF jsonb_array_length(r.query) <> 1 OR r.query->0->>0 <> 'brs_environment_ref' THEN RAISE EXCEPTION 'integration:validation_failed' USING ERRCODE='22023'; END IF;
   ref := r.query->0->>1;
   SELECT l.tenant_id INTO t FROM bri.commercial_links l WHERE l.brs_environment_ref=ref;
   IF t IS NULL THEN RAISE EXCEPTION 'integration:environment_not_found' USING ERRCODE='P0002'; END IF;
 END IF;
 RETURN bri.integration_environment(t);
END $$;

-- Link an existing tenant once (contract §7.2). Nothing in the tenant changes; revision 0 records its current state.
CREATE FUNCTION bri.integration_link(rid uuid) RETURNS jsonb
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.integration_requests := bri.integration_request(rid, 'environments.link'); ref text; customer uuid; t text;
BEGIN
 ref := r.body->>'brs_environment_ref'; t := r.body->>'tenant_id';
 IF (SELECT count(*) FROM jsonb_object_keys(r.body)) <> 3 OR ref IS NULL OR ref !~ '^BRS-ENV-[0-9]{5,}$' OR t IS NULL
 OR coalesce(r.body->>'brs_customer_id','') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
   RAISE EXCEPTION 'integration:validation_failed' USING ERRCODE='22023';
 END IF;
 customer := (r.body->>'brs_customer_id')::uuid;
 IF NOT EXISTS (SELECT FROM bri.tenants x WHERE x.tenant_id=t) THEN RAISE EXCEPTION 'integration:environment_not_found' USING ERRCODE='P0002'; END IF;
 IF EXISTS (SELECT FROM bri.commercial_links l WHERE l.tenant_id=t OR l.brs_environment_ref=ref) THEN
   RAISE EXCEPTION 'integration:environment_conflict' USING ERRCODE='23505';
 END IF;
 INSERT INTO bri.commercial_links(tenant_id,brs_environment_ref,brs_customer_id,linked_via,request_id) VALUES (t,ref,customer,'link',rid);
 INSERT INTO bri.entitlement_revisions(tenant_id,revision,source,modules,service_status,operator,request_id)
 VALUES (t, 0, 'initial',
   jsonb_build_object('knowledge', coalesce((SELECT enabled FROM bri.customer_modules WHERE tenant_id=t AND module='knowledge'), false),
                      'ai', coalesce((SELECT enabled FROM bri.customer_modules WHERE tenant_id=t AND module='ai'), false)),
   coalesce((SELECT status FROM bri.customer_service_state WHERE tenant_id=t), 'active'), r.operator_name, rid);
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t, bri.integration_actor(), NULL, 'platform.customer.linked', 'success', rid);
 RETURN bri.integration_environment(t);
END $$;

-- Provision a new environment (contract §7.2), exactly as the platform customer creation does, attributed to BRS.
-- Idempotent on the BRS reference: the same reference, customer and name return the existing environment.
CREATE FUNCTION bri.integration_provision(rid uuid, OUT status integer, OUT environment jsonb)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.integration_requests := bri.integration_request(rid, 'environments.provision'); ref text; customer uuid;
  name text; sector text; t text; l bri.commercial_links; actor uuid := bri.integration_actor();
  unsafe text := '[[:cntrl:]\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ufff9-\ufffb\U000e0000-\U000e007f]';
BEGIN
 ref := r.body->>'brs_environment_ref'; name := btrim(r.body->>'name'); sector := btrim(r.body->>'organisation_type');
 IF (SELECT count(*) FROM jsonb_object_keys(r.body)) <> 4 OR ref IS NULL OR ref !~ '^BRS-ENV-[0-9]{5,}$'
 OR coalesce(r.body->>'brs_customer_id','') !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
 OR name IS NULL OR length(name) NOT BETWEEN 2 AND 120 OR name ~ unsafe
 OR sector IS NULL OR length(sector) NOT BETWEEN 2 AND 60 OR sector ~ unsafe THEN
   RAISE EXCEPTION 'integration:validation_failed' USING ERRCODE='22023';
 END IF;
 customer := (r.body->>'brs_customer_id')::uuid;
 t := 'tenant-' || lower(ref);
 PERFORM bri.lock_user_provisioning_governance();
 SELECT * INTO l FROM bri.commercial_links x WHERE x.brs_environment_ref=ref;
 IF FOUND THEN
   IF l.brs_customer_id <> customer OR (SELECT display_name FROM bri.tenants x WHERE x.tenant_id=l.tenant_id) <> name THEN
     RAISE EXCEPTION 'integration:environment_conflict' USING ERRCODE='23505';
   END IF;
   status := 200; environment := bri.integration_environment(l.tenant_id); RETURN;
 END IF;
 IF EXISTS (SELECT FROM bri.tenants x WHERE x.tenant_id=t) THEN RAISE EXCEPTION 'integration:environment_conflict' USING ERRCODE='23505'; END IF;
 PERFORM set_config('bri.correlation_id', rid::text, true);
 INSERT INTO bri.tenants(tenant_id,display_name,sector) VALUES (t,name,sector);
 INSERT INTO bri.org_nodes(tenant_id,node_id,node_type,display_name,parent_node_id) VALUES (t,'root','root',name,NULL);
 INSERT INTO bri.tenant_admin_policies(tenant_id,min_emergency_admins) VALUES (t,2);
 INSERT INTO bri.app_roles(tenant_id,role_id,display_name) VALUES (t,'platform-customer-administration','Platform customer administration');
 INSERT INTO bri.role_permissions(tenant_id,role_id,permission) VALUES (t,'platform-customer-administration','platform:client_admin:manage');
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,actor,'platform.tenant.created','success',rid);
 INSERT INTO bri.commercial_links(tenant_id,brs_environment_ref,brs_customer_id,linked_via,request_id) VALUES (t,ref,customer,'provision',rid);
 INSERT INTO bri.entitlement_revisions(tenant_id,revision,source,modules,service_status,operator,request_id)
 VALUES (t,0,'initial','{"knowledge":false,"ai":false}','active',r.operator_name,rid);
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,NULL,'platform.customer.provisioned','success',rid);
 status := 201; environment := bri.integration_environment(t);
END $$;

-- Apply modules and service status for a revision; shared by BRS revisions and the platform emergency revision.
CREATE FUNCTION bri.apply_entitlement_state(t text, modules jsonb, svc text, why text, via text, platform_actor uuid,
 operator text, rid uuid) RETURNS integer
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid := coalesce(platform_actor, bri.integration_actor()); mod text; want boolean; had boolean;
  previous text; ended integer := 0; p uuid;
BEGIN
 IF session_user NOT IN ('bri_integration_api','bri_customer_admin_api') THEN RAISE EXCEPTION 'integration:operation_not_permitted' USING ERRCODE='42501'; END IF;
 FOREACH mod IN ARRAY ARRAY['knowledge','ai'] LOOP
   want := (modules->>mod)::boolean;
   SELECT m.enabled INTO had FROM bri.customer_modules m WHERE m.tenant_id=t AND m.module=mod FOR UPDATE;
   IF coalesce(had,false) IS DISTINCT FROM want THEN
     INSERT INTO bri.customer_modules AS m(tenant_id,module,enabled,changed_by) VALUES (t,mod,want,actor)
     ON CONFLICT (tenant_id,module) DO UPDATE SET enabled=excluded.enabled, changed_by=excluded.changed_by, changed_at=clock_timestamp();
     INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
     VALUES (t,actor,NULL,CASE WHEN want THEN 'platform.customer.module_enabled' ELSE 'platform.customer.module_disabled' END,'success',rid);
   END IF;
 END LOOP;
 SELECT s.status INTO previous FROM bri.customer_service_state s WHERE s.tenant_id=t FOR UPDATE;
 IF coalesce(previous,'active') <> svc THEN
   INSERT INTO bri.customer_service_state AS s(tenant_id,status,reason,changed_by,changed_via)
   VALUES (t,svc,why,platform_actor,via)
   ON CONFLICT (tenant_id) DO UPDATE SET status=excluded.status, reason=excluded.reason, changed_by=excluded.changed_by,
     changed_via=excluded.changed_via, changed_at=clock_timestamp();
   INSERT INTO bri.customer_service_history(tenant_id,status,reason,changed_by,changed_via,operator,request_id)
   VALUES (t,svc,why,platform_actor,via,operator,rid);
   IF svc = 'suspended' THEN
     FOR p IN SELECT m.principal_id FROM bri.auth_tenant_memberships m
              WHERE m.tenant_id=t AND m.status='active'
                AND NOT EXISTS (SELECT FROM bri.platform_superadmins g WHERE g.principal_id=m.principal_id AND g.status='active')
                AND NOT EXISTS (SELECT FROM bri.auth_tenant_memberships o WHERE o.principal_id=m.principal_id AND o.status='active'
                                AND o.tenant_id<>t AND NOT bri.customer_suspended(o.tenant_id))
     LOOP
       PERFORM bri.invalidate_security_sessions(p, actor, 'membership', rid, t);  -- organisation access withdrawn
       ended := ended + 1;
     END LOOP;
   END IF;
   INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
   VALUES (t,actor,NULL,CASE WHEN svc='suspended' THEN 'platform.customer.suspended' ELSE 'platform.customer.reactivated' END,'success',rid);
 END IF;
 RETURN ended;
END $$;

-- BRS entitlement revision (contract §7.3, §7.4).
CREATE FUNCTION bri.integration_entitlements(rid uuid) RETURNS jsonb
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.integration_requests := bri.integration_request(rid, 'entitlements.sync'); t text := r.tenant_id;
  cur bri.entitlement_revisions; rev integer; modules jsonb; svc text; why text; emergency integer; ack integer; ended integer;
BEGIN
 IF NOT EXISTS (SELECT FROM bri.commercial_links l WHERE l.tenant_id=t) THEN
   IF EXISTS (SELECT FROM bri.tenants x WHERE x.tenant_id=t) THEN RAISE EXCEPTION 'integration:environment_not_linked' USING ERRCODE='P0002'; END IF;
   RAISE EXCEPTION 'integration:environment_not_found' USING ERRCODE='P0002';
 END IF;
 modules := r.body->'modules'; svc := r.body->>'service_status'; why := nullif(btrim(coalesce(r.body->>'reason','')),'');
 IF jsonb_typeof(r.body->'revision') <> 'number' OR jsonb_typeof(modules) <> 'object'
 OR (SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(modules) k) <> ARRAY['ai','knowledge']
 OR jsonb_typeof(modules->'knowledge') <> 'boolean' OR jsonb_typeof(modules->'ai') <> 'boolean'
 OR svc IS NULL OR svc NOT IN ('active','suspended')
 OR EXISTS (SELECT FROM jsonb_object_keys(r.body) k WHERE k NOT IN ('revision','modules','service_status','reason','acknowledge_emergency_revision'))
 OR (why IS NOT NULL AND (char_length(why) NOT BETWEEN 3 AND 500 OR why ~ '[\x00-\x08\x0b-\x1f\x7f]'))
 OR (r.body ? 'acknowledge_emergency_revision' AND jsonb_typeof(r.body->'acknowledge_emergency_revision') <> 'number') THEN
   RAISE EXCEPTION 'integration:validation_failed' USING ERRCODE='22023';
 END IF;
 rev := (r.body->>'revision')::integer;
 IF rev < 1 THEN RAISE EXCEPTION 'integration:validation_failed' USING ERRCODE='22023'; END IF;
 ack := (r.body->>'acknowledge_emergency_revision')::integer;
 PERFORM pg_advisory_xact_lock(hashtextextended('bri.entitlements:' || t, 0));
 SELECT * INTO cur FROM bri.entitlement_revisions x WHERE x.tenant_id=t ORDER BY x.revision DESC LIMIT 1;
 IF rev = cur.revision AND cur.modules = modules AND cur.service_status = svc THEN
   RETURN jsonb_build_object('revision', rev, 'changed', false, 'applied_at', cur.applied_at, 'modules', cur.modules,
                             'service_status', cur.service_status, 'sessions_ended', 0);
 END IF;
 IF rev <= cur.revision THEN
   RAISE EXCEPTION 'integration:stale_revision' USING ERRCODE='55000',
     HINT = jsonb_build_object('applied_revision', cur.revision,
                               'reason', CASE WHEN rev = cur.revision THEN 'revision_content_differs' ELSE 'older_revision' END)::text;
 END IF;
 SELECT max(x.revision) INTO emergency FROM bri.entitlement_revisions x WHERE x.tenant_id=t AND x.source='emergency'
   AND NOT EXISTS (SELECT FROM bri.entitlement_revisions k WHERE k.tenant_id=t AND k.acknowledged_emergency=x.revision);
 IF emergency IS NOT NULL AND ack IS DISTINCT FROM emergency THEN
   RAISE EXCEPTION 'integration:reconciliation_required' USING ERRCODE='55000', HINT = jsonb_build_object('emergency_revision', emergency)::text;
 END IF;
 IF ack IS NOT NULL AND emergency IS NULL THEN RAISE EXCEPTION 'integration:validation_failed' USING ERRCODE='22023'; END IF;
 IF svc <> cur.service_status THEN
   IF NOT 'bri.lifecycle.manage' = ANY (r.operator_permissions) THEN
     RAISE EXCEPTION 'integration:operator_not_permitted' USING ERRCODE='42501';
   END IF;
   IF why IS NULL THEN RAISE EXCEPTION 'integration:validation_failed' USING ERRCODE='22023', HINT='{"fields":{"reason":"required to change service_status"}}'; END IF;
 END IF;
 ended := bri.apply_entitlement_state(t, modules, svc, coalesce(why, 'Entitlement revision ' || rev), 'integration', NULL, r.operator_name, rid);
 INSERT INTO bri.entitlement_revisions(tenant_id,revision,source,modules,service_status,reason,acknowledged_emergency,operator,request_id)
 VALUES (t,rev,'brs',modules,svc,why,ack,r.operator_name,rid);
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,bri.integration_actor(),NULL,'platform.customer.entitlements_applied','success',rid);
 RETURN jsonb_build_object('revision', rev, 'changed', true, 'applied_at', clock_timestamp(), 'modules', modules,
                           'service_status', svc, 'sessions_ended', ended);
END $$;

-- Emergency revision by a BRI platform administrator on a linked customer (contract §7.4): authenticator within
-- 60 minutes, a reason, the next revision number, marked for reconciliation in BRS.
CREATE FUNCTION bri.apply_emergency_revision(t text, uid uuid, sid uuid, issuer text, totp timestamptz,
 modules jsonb, svc text, why text, correlation uuid) RETURNS integer
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actor uuid; cur bri.entitlement_revisions;
BEGIN
 IF session_user <> 'bri_customer_admin_api' OR correlation IS NULL OR svc NOT IN ('active','suspended')
 OR jsonb_typeof(modules) <> 'object' OR (SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(modules) k) <> ARRAY['ai','knowledge']
 OR jsonb_typeof(modules->'knowledge') <> 'boolean' OR jsonb_typeof(modules->'ai') <> 'boolean' THEN
   RAISE EXCEPTION 'Emergency revision denied' USING ERRCODE='42501';
 END IF;
 why := btrim(coalesce(why,''));
 IF char_length(why) NOT BETWEEN 3 AND 500 OR why ~ '[\x00-\x08\x0b-\x1f\x7f]' THEN
   RAISE EXCEPTION 'Give a reason of 3 to 500 characters.' USING ERRCODE='22023';
 END IF;
 PERFORM set_config('bri.auth_user_id',uid::text,true), set_config('bri.correlation_id',correlation::text,true);
 actor := bri.customer_lifecycle_actor(uid, sid, issuer, totp);
 IF NOT EXISTS (SELECT FROM bri.commercial_links l WHERE l.tenant_id=t) THEN
   RAISE EXCEPTION 'Emergency revisions apply to customers managed in BRS only' USING ERRCODE='55000';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('bri.entitlements:' || t, 0));
 SELECT * INTO cur FROM bri.entitlement_revisions x WHERE x.tenant_id=t ORDER BY x.revision DESC LIMIT 1;
 PERFORM bri.apply_entitlement_state(t, modules, svc, why, 'emergency', actor, NULL, correlation);
 INSERT INTO bri.entitlement_revisions(tenant_id,revision,source,modules,service_status,reason,operator,request_id)
 VALUES (t,cur.revision+1,'emergency',modules,svc,why,'BRI platform administrator',correlation);
 INSERT INTO bri.security_audit_events(tenant_id,actor_principal_id,subject_principal_id,event_type,outcome,request_id)
 VALUES (t,actor,NULL,'platform.customer.emergency_revision','success',correlation);
 RETURN cur.revision+1;
END $$;

REVOKE ALL ON FUNCTION bri.integration_actor(), bri.integration_environment(text), bri.integration_read(uuid), bri.integration_link(uuid),
  bri.integration_provision(uuid), bri.apply_entitlement_state(text,jsonb,text,text,text,uuid,text,uuid),
  bri.integration_entitlements(uuid), bri.apply_emergency_revision(text,uuid,uuid,text,timestamptz,jsonb,text,text,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bri.integration_read(uuid), bri.integration_link(uuid), bri.integration_provision(uuid),
  bri.integration_entitlements(uuid) TO bri_integration_api;
GRANT EXECUTE ON FUNCTION bri.apply_emergency_revision(text,uuid,uuid,text,timestamptz,jsonb,text,text,uuid) TO bri_customer_admin_api;
