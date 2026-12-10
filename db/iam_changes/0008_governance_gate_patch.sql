-- Governance gate patch (0008). Byte-identical copy in
-- db/iam_changes/0008_governance_gate_patch.sql, which the ingestion rollout
-- (scripts/demo05/operations/execution.py) appends inside the transaction of
-- every later migration, so a migration that re-creates an "eligible count >=
-- minimum" gate can never commit with it. Idempotent; no-op before 0008.
-- Replaces the gate with true everywhere in schema bri except activation and
-- raising the minimum. CREATE OR REPLACE keeps owner, ACL and search_path.
DO $gate$
DECLARE f record; definition text; patched text;
 gate constant text := '\(\s*SELECT\s+count\(\*\)\s+FROM\s+bri\.governance_eligible(\s+\w+)?\s+WHERE\s+(\w+\.)?tenant_id\s*=\s*(\$1|t|\w+\.tenant_id)\s*\)\s*>=\s*\w+\.min_emergency_admins';
BEGIN
 IF to_regprocedure('bri.suspend_customer_administrator(text,uuid,uuid,uuid,text,timestamptz,uuid)') IS NULL THEN RETURN; END IF;
 FOR f IN SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
          WHERE n.nspname='bri' AND p.prokind='f'
            AND p.proname NOT IN ('guard_client_activation','guard_client_minimum_change')
            AND p.prosrc ~ gate LOOP
   definition := pg_get_functiondef(f.oid);
   patched := regexp_replace(definition, gate, 'true', 'g');
   IF patched = definition OR patched ~ gate THEN RAISE EXCEPTION 'governance gate patch failed for %', f.oid::regprocedure; END IF;
   EXECUTE patched;
 END LOOP;
 IF EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname='bri' AND p.proname NOT IN ('guard_client_activation','guard_client_minimum_change')
              AND (p.prosrc ~ gate OR (p.proname NOT IN ('guard_client_admin_loss','read_platform_customers','suspend_customer_administrator',
                                                       'prepare_recovery_customer_administrator') AND (p.prosrc ~* 'governance_eligible' AND p.prosrc ~* 'min_emergency_admins')))) THEN
   RAISE EXCEPTION 'unrecognised administrator-count gate: review before committing this migration';
 END IF;
END $gate$;
