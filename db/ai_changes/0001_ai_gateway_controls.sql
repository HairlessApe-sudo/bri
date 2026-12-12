-- AI Gateway controls: customer AI mode, platform emergency switch, durable spend ledger.
-- Separate extension (not in db/migrations, not auto-discovered). Apply as bri_migrator in one
-- transaction, after the baseline; independent of the customer-administration extension.
-- No secret values are stored here: Custom AI keeps only an opaque credential reference.
DO $$ BEGIN
 IF session_user <> 'bri_migrator' OR current_user <> 'bri_migrator' THEN
   RAISE EXCEPTION 'Migration login required' USING ERRCODE='42501';
 END IF;
END $$;

-- Platform-wide controls (one row). Inference starts disabled; limits start at zero (fail closed).
CREATE TABLE bri.ai_platform_controls (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  inference_enabled boolean NOT NULL DEFAULT false,
  per_question_eur numeric(10,4) NOT NULL DEFAULT 0 CHECK (per_question_eur >= 0),
  daily_eur numeric(12,4) NOT NULL DEFAULT 0 CHECK (daily_eur >= 0),
  monthly_eur numeric(12,4) NOT NULL DEFAULT 0 CHECK (monthly_eur >= 0),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
INSERT INTO bri.ai_platform_controls DEFAULT VALUES;

-- Per-customer AI operating mode. No row = disabled.
CREATE TABLE bri.ai_customer_settings (
  tenant_id text PRIMARY KEY REFERENCES bri.tenants(tenant_id),
  mode text NOT NULL DEFAULT 'disabled' CHECK (mode IN ('bri_ai', 'custom_ai', 'disabled')),
  per_question_eur numeric(10,4) CHECK (per_question_eur >= 0),
  daily_eur numeric(12,4) NOT NULL DEFAULT 0 CHECK (daily_eur >= 0),
  monthly_eur numeric(12,4) NOT NULL DEFAULT 0 CHECK (monthly_eur >= 0),
  -- Custom AI: opaque reference to a customer-managed secret held outside this database.
  custom_credential_ref text CHECK (custom_credential_ref IS NULL OR custom_credential_ref ~ '^[a-z0-9][a-z0-9_.:/-]{2,127}$'),
  custom_endpoint_host text CHECK (custom_endpoint_host IS NULL OR custom_endpoint_host ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'),
  version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Durable spend ledger and restricted audit of the effective provider configuration.
CREATE TABLE bri.ai_spend (
  reservation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
  principal_id text NOT NULL CHECK (length(principal_id) BETWEEN 1 AND 128),
  mode text NOT NULL CHECK (mode IN ('bri_ai', 'custom_ai')),
  provider text NOT NULL CHECK (length(provider) BETWEEN 1 AND 128),
  model text NOT NULL CHECK (length(model) BETWEEN 1 AND 128),
  config_version text NOT NULL CHECK (length(config_version) BETWEEN 1 AND 64),
  reserved_eur numeric(12,6) NOT NULL CHECK (reserved_eur > 0),
  charged_eur numeric(12,6) CHECK (charged_eur >= 0),
  outcome text NOT NULL DEFAULT 'reserved' CHECK (outcome IN ('reserved', 'settled', 'not_sent', 'unknown')),
  prompt_tokens integer CHECK (prompt_tokens >= 0),
  completion_tokens integer CHECK (completion_tokens >= 0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  settled_at timestamptz,
  CHECK ((outcome = 'reserved') = (charged_eur IS NULL AND settled_at IS NULL))
);
CREATE INDEX ai_spend_tenant_time ON bri.ai_spend (tenant_id, created_at);
CREATE INDEX ai_spend_time ON bri.ai_spend (created_at);

ALTER TABLE bri.ai_platform_controls ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.ai_platform_controls FORCE ROW LEVEL SECURITY;
ALTER TABLE bri.ai_customer_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.ai_customer_settings FORCE ROW LEVEL SECURITY;
ALTER TABLE bri.ai_spend ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.ai_spend FORCE ROW LEVEL SECURITY;
CREATE POLICY ai_platform_controls_owner ON bri.ai_platform_controls TO bri_migrator USING (true) WITH CHECK (true);
CREATE POLICY ai_customer_settings_owner ON bri.ai_customer_settings TO bri_migrator USING (true) WITH CHECK (true);
CREATE POLICY ai_spend_owner ON bri.ai_spend TO bri_migrator USING (true) WITH CHECK (true);
REVOKE ALL ON bri.ai_platform_controls, bri.ai_customer_settings, bri.ai_spend FROM PUBLIC;

-- Effective mode for one customer (what the interface may show). Never reveals secrets.
CREATE FUNCTION bri.ai_customer_mode(t text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE
   WHEN NOT (SELECT inference_enabled FROM bri.ai_platform_controls) THEN 'unavailable'
   ELSE coalesce((SELECT mode FROM bri.ai_customer_settings s WHERE s.tenant_id = t), 'disabled') END
$$;

-- Atomic reservation of the maximum authorized cost, before any data leaves BRI.
-- Serialises on the platform row so concurrent requests from any process cannot overspend.
CREATE FUNCTION bri.ai_reserve(t text, principal text, requested_mode text, provider_name text, model_name text,
                               cfg_version text, amount numeric)
RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p bri.ai_platform_controls; c bri.ai_customer_settings; day_start timestamptz; month_start timestamptz;
        tenant_day numeric; tenant_month numeric; platform_day numeric; platform_month numeric; id uuid;
BEGIN
 IF amount IS NULL OR amount <= 0 THEN RAISE EXCEPTION 'ai_invalid_amount' USING ERRCODE='22023'; END IF;
 SELECT * INTO p FROM bri.ai_platform_controls FOR UPDATE;
 IF NOT p.inference_enabled THEN RAISE EXCEPTION 'ai_unavailable' USING ERRCODE='P0001'; END IF;
 SELECT * INTO c FROM bri.ai_customer_settings s WHERE s.tenant_id = t;
 IF c.tenant_id IS NULL OR c.mode = 'disabled' THEN RAISE EXCEPTION 'ai_disabled' USING ERRCODE='P0001'; END IF;
 -- Never substitute one mode for another (no silent fallback from Custom AI to BRI AI).
 IF c.mode <> requested_mode THEN RAISE EXCEPTION 'ai_mode_mismatch' USING ERRCODE='P0001'; END IF;
 IF amount > p.per_question_eur OR amount > coalesce(c.per_question_eur, p.per_question_eur) THEN
   RAISE EXCEPTION 'ai_cost_limit' USING ERRCODE='P0001';
 END IF;
 day_start := date_trunc('day', clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
 month_start := date_trunc('month', clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
 -- Open reservations count at their full amount until settled.
 SELECT coalesce(sum(coalesce(charged_eur, reserved_eur)) FILTER (WHERE tenant_id = t AND created_at >= day_start), 0),
        coalesce(sum(coalesce(charged_eur, reserved_eur)) FILTER (WHERE tenant_id = t), 0),
        coalesce(sum(coalesce(charged_eur, reserved_eur)) FILTER (WHERE created_at >= day_start), 0),
        coalesce(sum(coalesce(charged_eur, reserved_eur)), 0)
   INTO tenant_day, tenant_month, platform_day, platform_month
   FROM bri.ai_spend WHERE created_at >= month_start;
 IF tenant_day + amount > c.daily_eur OR platform_day + amount > p.daily_eur THEN
   RAISE EXCEPTION 'ai_daily_budget' USING ERRCODE='P0001';
 END IF;
 IF tenant_month + amount > c.monthly_eur OR platform_month + amount > p.monthly_eur THEN
   RAISE EXCEPTION 'ai_monthly_budget' USING ERRCODE='P0001';
 END IF;
 INSERT INTO bri.ai_spend(tenant_id, principal_id, mode, provider, model, config_version, reserved_eur)
 VALUES (t, principal, requested_mode, provider_name, model_name, cfg_version, amount) RETURNING reservation_id INTO id;
 RETURN id;
END $$;

-- Reconcile once. 'not_sent' releases (nothing left BRI); 'unknown' keeps the full reservation;
-- 'settled' records the provider-reported charge.
CREATE FUNCTION bri.ai_settle(id uuid, result text, charged numeric, prompt_tok integer, completion_tok integer)
RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r bri.ai_spend;
BEGIN
 SELECT * INTO r FROM bri.ai_spend WHERE reservation_id = id FOR UPDATE;
 IF r.reservation_id IS NULL OR r.outcome <> 'reserved' THEN
   RAISE EXCEPTION 'ai_reservation_not_open' USING ERRCODE='P0001';
 END IF;
 IF result = 'not_sent' THEN
   UPDATE bri.ai_spend SET outcome='not_sent', charged_eur=0, settled_at=clock_timestamp() WHERE reservation_id=id;
 ELSIF result = 'unknown' THEN
   UPDATE bri.ai_spend SET outcome='unknown', charged_eur=r.reserved_eur, settled_at=clock_timestamp() WHERE reservation_id=id;
 ELSIF result = 'settled' AND charged >= 0 AND prompt_tok >= 0 AND completion_tok >= 0 THEN
   UPDATE bri.ai_spend SET outcome='settled', charged_eur=charged, prompt_tokens=prompt_tok,
     completion_tokens=completion_tok, settled_at=clock_timestamp() WHERE reservation_id=id;
 ELSE
   RAISE EXCEPTION 'ai_invalid_settlement' USING ERRCODE='22023';
 END IF;
END $$;

REVOKE ALL ON FUNCTION bri.ai_customer_mode(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION bri.ai_reserve(text,text,text,text,text,text,numeric) FROM PUBLIC;
REVOKE ALL ON FUNCTION bri.ai_settle(uuid,text,numeric,integer,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bri.ai_customer_mode(text) TO bri_app;
GRANT EXECUTE ON FUNCTION bri.ai_reserve(text,text,text,text,text,text,numeric) TO bri_app;
GRANT EXECUTE ON FUNCTION bri.ai_settle(uuid,text,numeric,integer,integer) TO bri_app;
