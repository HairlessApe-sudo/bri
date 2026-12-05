-- PROPOSAL ONLY: outside db/migrations and automatic discovery. No hosted apply.
-- Requires approved 0001..0040 + compatible supplemental ledger; excludes 0041.
-- Operator must separately create/qualify four NOINHERIT, NOBYPASSRLS logins.
-- No fixture routine EXECUTE is granted. Existing private routine ACLs unchanged.
-- Apply as bri_migrator in runner-owned transaction; do not self-record ledger.
CREATE TABLE bri.hosted_worker_tenants (
    worker_role name NOT NULL CHECK (worker_role IN ('bri_csv_worker','bri_xlsx_worker')),
    tenant_id text NOT NULL REFERENCES bri.tenants(tenant_id),
    PRIMARY KEY (worker_role,tenant_id)
);
ALTER TABLE bri.hosted_worker_tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE bri.hosted_worker_tenants FORCE ROW LEVEL SECURITY;
REVOKE ALL ON bri.hosted_worker_tenants FROM PUBLIC,bri_app,
    bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker;
CREATE POLICY hosted_worker_map_read ON bri.hosted_worker_tenants FOR SELECT TO bri_migrator USING (true);
CREATE POLICY hosted_worker_map_lock ON bri.hosted_worker_tenants FOR UPDATE TO bri_migrator
    USING (true) WITH CHECK (session_user='bri_migrator');
CREATE POLICY hosted_worker_map_write ON bri.hosted_worker_tenants TO bri_migrator
    USING (session_user='bri_migrator') WITH CHECK (session_user='bri_migrator');

CREATE FUNCTION bri.hosted_worker_job(fmt text, job uuid) RETURNS boolean
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE t text;
BEGIN
    IF fmt='csv' AND session_user='bri_csv_worker' THEN
        SELECT tenant_id INTO t FROM bri.csv_jobs WHERE job_id=job;
    ELSIF fmt='xlsx' AND session_user='bri_xlsx_worker' THEN
        SELECT tenant_id INTO t FROM bri.xlsx_jobs WHERE job_id=job;
    ELSE RETURN false;
    END IF;
    -- Lock exact enrollment until transaction commits. Tenant never comes from HTTP.
    PERFORM 1 FROM bri.hosted_worker_tenants m
       WHERE m.worker_role=session_user AND m.tenant_id=t FOR SHARE;
    RETURN FOUND;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_worker_job(text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

CREATE FUNCTION bri.hosted_next_job(fmt text) RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,pg_temp AS $$
DECLARE job uuid;
BEGIN
    PERFORM bri.hosted_role(CASE fmt WHEN 'csv' THEN 'bri_csv_worker' WHEN 'xlsx' THEN 'bri_xlsx_worker' ELSE '' END);
    IF fmt='csv' AND session_user='bri_csv_worker' THEN
        SELECT j.job_id INTO job FROM bri.csv_jobs j JOIN bri.hosted_worker_tenants m
          ON m.tenant_id=j.tenant_id AND m.worker_role=session_user
          WHERE j.state='ready' OR (j.state='processing' AND j.lease_until<=clock_timestamp())
          ORDER BY j.created_at,j.job_id LIMIT 1;
    ELSIF fmt='xlsx' AND session_user='bri_xlsx_worker' THEN
        SELECT j.job_id INTO job FROM bri.xlsx_jobs j JOIN bri.hosted_worker_tenants m
          ON m.tenant_id=j.tenant_id AND m.worker_role=session_user
          WHERE j.state='ready' OR (j.state='processing' AND j.lease_until<=clock_timestamp())
          ORDER BY j.created_at,j.job_id LIMIT 1;
    ELSE RAISE EXCEPTION 'Hosted worker denied' USING ERRCODE='42501';
    END IF;
    RETURN job;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_next_job(text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_next_job(text) TO bri_csv_worker,bri_xlsx_worker;

CREATE FUNCTION bri.hosted_csv_submit(t text, actor uuid, sid uuid, issuer text, node text, request_key uuid, original_sha256 text, byte_count integer, correlation uuid) RETURNS TABLE(job_id uuid,state text,object_key uuid)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    IF session_user <> 'bri_csv_intake' THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN QUERY SELECT * FROM bri.csv_submit($1,$2,$3,$4,$5,$6,$7,$8,$9);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_submit(text,uuid,uuid,text,text,uuid,text,integer,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_submit(text,uuid,uuid,text,text,uuid,text,integer,uuid) TO bri_csv_intake;

CREATE FUNCTION bri.hosted_csv_mark_ready(t text, actor uuid, sid uuid, issuer text, job uuid, correlation uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    IF session_user <> 'bri_csv_intake' THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.csv_mark_ready($1,$2,$3,$4,$5,$6);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_mark_ready(text,uuid,uuid,text,uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_mark_ready(text,uuid,uuid,text,uuid,uuid) TO bri_csv_intake;

CREATE FUNCTION bri.hosted_csv_status(t text, actor uuid, sid uuid, issuer text, job uuid, correlation uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    IF session_user <> 'bri_csv_intake' THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.csv_status($1,$2,$3,$4,$5,$6);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_status(text,uuid,uuid,text,uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_status(text,uuid,uuid,text,uuid,uuid) TO bri_csv_intake;

CREATE FUNCTION bri.hosted_csv_claim(job uuid, correlation uuid) RETURNS TABLE(job_id uuid,tenant_id text,object_key uuid,original_sha256 text,byte_count integer,attempt integer)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_worker');
    IF session_user <> 'bri_csv_worker' OR NOT bri.hosted_worker_job('csv',job) THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN QUERY SELECT c.job_id,c.tenant_id,c.object_key,c.original_sha256,c.byte_count,c.attempt FROM bri.csv_claim($1,$2) c;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_claim(uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_claim(uuid,uuid) TO bri_csv_worker;

CREATE FUNCTION bri.hosted_csv_complete(job uuid, attempt integer, extracted_text text, extracted_sha256 text, first_line integer, last_line integer, correlation uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_worker');
    IF session_user <> 'bri_csv_worker' OR NOT bri.hosted_worker_job('csv',job) THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.csv_complete($1,$2,$3,$4,$5,$6,$7);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_complete(uuid,integer,text,text,integer,integer,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_complete(uuid,integer,text,text,integer,integer,uuid) TO bri_csv_worker;

CREATE FUNCTION bri.hosted_csv_fail(job uuid, attempt integer, reason text, transient boolean, correlation uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_worker');
    IF session_user <> 'bri_csv_worker' OR NOT bri.hosted_worker_job('csv',job) THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.csv_fail($1,$2,$3,$4,$5);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_fail(uuid,integer,text,boolean,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_fail(uuid,integer,text,boolean,uuid) TO bri_csv_worker;

CREATE FUNCTION bri.hosted_xlsx_submit(t text, actor uuid, sub uuid, sid uuid, issuer text, node text, request_key uuid, byte_count integer, original_sha256 text, correlation uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_submitter');
    IF session_user <> 'bri_xlsx_submitter' THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.hosted_native_xlsx_submit($1,$2,$3,$4,$5,$6,$7,$8,$9,$10);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_submit(text,uuid,uuid,uuid,text,text,uuid,integer,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_submit(text,uuid,uuid,uuid,text,text,uuid,integer,text,uuid) TO bri_xlsx_submitter;

CREATE FUNCTION bri.hosted_xlsx_mark_ready(t text, actor uuid, sub uuid, sid uuid, issuer text, job uuid, correlation uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_submitter');
    IF session_user <> 'bri_xlsx_submitter' THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.hosted_native_xlsx_mark_ready($1,$2,$3,$4,$5,$6,$7);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_mark_ready(text,uuid,uuid,uuid,text,uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_mark_ready(text,uuid,uuid,uuid,text,uuid,uuid) TO bri_xlsx_submitter;

CREATE FUNCTION bri.hosted_xlsx_status(t text, actor uuid, sub uuid, sid uuid, issuer text, job uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_submitter');
    IF session_user <> 'bri_xlsx_submitter' THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.hosted_native_xlsx_status($1,$2,$3,$4,$5,$6);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_status(text,uuid,uuid,uuid,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_status(text,uuid,uuid,uuid,text,uuid) TO bri_xlsx_submitter;

CREATE FUNCTION bri.hosted_xlsx_claim(job uuid, correlation uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_worker');
    IF session_user <> 'bri_xlsx_worker' OR NOT bri.hosted_worker_job('xlsx',job) THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.hosted_native_xlsx_claim($1,$2);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_claim(uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_claim(uuid,uuid) TO bri_xlsx_worker;

CREATE FUNCTION bri.hosted_xlsx_complete(job uuid, attempt integer, canonical_text text, canonical_sha256 text, extractor_version integer, canonicalization_version integer, sheet_id text, sheet_title text, cell_range text, correlation uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_worker');
    IF session_user <> 'bri_xlsx_worker' OR NOT bri.hosted_worker_job('xlsx',job) THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.hosted_native_xlsx_complete($1,$2,$3,$4,$5,$6,$7,$8,$9,$10);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_complete(uuid,integer,text,text,integer,integer,text,text,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_complete(uuid,integer,text,text,integer,integer,text,text,text,uuid) TO bri_xlsx_worker;

CREATE FUNCTION bri.hosted_xlsx_fail(job uuid, attempt integer, reason text, correlation uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_worker');
    IF session_user <> 'bri_xlsx_worker' OR NOT bri.hosted_worker_job('xlsx',job) THEN
        RAISE EXCEPTION 'Hosted ingestion denied' USING ERRCODE='42501';
    END IF;
    RETURN bri.hosted_native_xlsx_fail($1,$2,$3,$4);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_fail(uuid,integer,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_fail(uuid,integer,text,uuid) TO bri_xlsx_worker;

-- HOSTED METADATA/REVIEW COMPLETION: originals and socket guards remain unchanged.
CREATE FUNCTION bri.hosted_role(expected text) RETURNS void
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    -- Inside SECURITY DEFINER, qualify the actual login (session_user), not
    -- the owner executing this helper. Missing provider-role identities deny.
    IF current_user<>'bri_migrator' OR session_user<>expected
       OR coalesce(current_setting('role',true),'') NOT IN ('none',session_user::text)
       OR current_setting('transaction_isolation')<>'read committed'
       OR NOT EXISTS (
          SELECT FROM pg_catalog.pg_roles r WHERE r.rolname=session_user AND r.rolname=expected
          AND r.rolname IN ('bri_csv_intake','bri_csv_worker','bri_xlsx_submitter','bri_xlsx_worker',
                           'bri_xlsx_reviewer','bri_csv_reader','bri_classification_catalogue')
          AND r.rolcanlogin AND NOT (r.rolsuper OR r.rolinherit OR r.rolbypassrls OR r.rolcreaterole
                                    OR r.rolcreatedb OR r.rolreplication)
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_shdepend d
             WHERE d.refclassid='pg_catalog.pg_authid'::regclass AND d.refobjid=r.oid AND d.deptype='o')
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_auth_members m WHERE (m.member=r.oid OR m.roleid=r.oid)
             AND NOT coalesce((m.roleid=r.oid
                AND m.member=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname='postgres')
                AND m.grantor=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname='supabase_admin')
                AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option),false))
       ) OR EXISTS (
          SELECT FROM pg_catalog.pg_proc f JOIN pg_catalog.pg_namespace n ON n.oid=f.pronamespace
          WHERE n.nspname='bri' AND f.proname ~ '^(csv|xlsx|km|classification_catalogue)_'
             AND pg_catalog.has_function_privilege(expected,f.oid,'EXECUTE')
       ) THEN
        RAISE EXCEPTION 'Hosted role denied' USING ERRCODE='42501';
    END IF;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_role(text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Read-only catalogue context: no runtime table rights or catalogue maintenance.
CREATE POLICY hosted_classification_read ON bri.knowledge_classifications FOR SELECT TO bri_migrator
    USING (session_user IN ('bri_csv_intake','bri_xlsx_submitter','bri_xlsx_reviewer')
       AND tenant_id=nullif(current_setting('bri.tenant_id',true),''));
CREATE POLICY hosted_category_read ON bri.knowledge_classification_categories FOR SELECT TO bri_migrator
    USING (session_user IN ('bri_csv_intake','bri_xlsx_submitter','bri_xlsx_reviewer')
       AND tenant_id=nullif(current_setting('bri.tenant_id',true),''));

-- Native compound reservation from 0038, only the transport-role guard differs.
CREATE FUNCTION bri.hosted_csv_submit_metadata_v1(t text,actor uuid,sid uuid,issuer text,node text,request_key uuid,
    original_sha256 text,byte_count integer,correlation uuid,metadata jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE existed boolean; receipt record;
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    PERFORM bri.csv_lock_actor(actor);
    SELECT EXISTS (SELECT FROM bri.csv_jobs x WHERE (x.tenant_id,x.actor_id,x.request_key)=(t,actor,$6)) INTO existed;
    SELECT * INTO STRICT receipt FROM bri.csv_submit(t,actor,sid,issuer,node,request_key,original_sha256,byte_count,correlation);
    PERFORM bri.km_bind_initial(t,'csv',receipt.job_id,node,existed,metadata);
    IF bri.csv_has_authority(t,actor,nullif(current_setting('bri.auth_user_id',true),'')::uuid,sid,issuer,node,'source:submit') IS NOT TRUE THEN
        RAISE EXCEPTION 'Metadata reservation lost authority' USING ERRCODE='42501';
    END IF;
    RETURN to_jsonb(receipt);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_submit_metadata_v1(text,uuid,uuid,text,text,uuid,text,integer,uuid,jsonb) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_submit_metadata_v1(text,uuid,uuid,text,text,uuid,text,integer,uuid,jsonb) TO bri_csv_intake;

CREATE FUNCTION bri.hosted_classification_selection(t text, actor uuid, sub uuid, sid uuid, issuer text,
                                                 node text, operation text)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role(session_user::text);
    IF NOT ((session_user='bri_csv_intake' AND operation IN ('csv_submit','csv_review'))
         OR (session_user='bri_xlsx_submitter' AND operation='xlsx_submit')
         OR (session_user='bri_xlsx_reviewer' AND operation='xlsx_review'))
       OR t IS DISTINCT FROM nullif(current_setting('bri.tenant_id',true),'')
       OR sub IS DISTINCT FROM nullif(current_setting('bri.auth_user_id',true),'')::uuid THEN
        RAISE EXCEPTION 'Classification catalogue denied' USING ERRCODE='42501';
    END IF;
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'Classification catalogue requires read committed' USING ERRCODE='25001';
    END IF;
    IF (CASE operation
        WHEN 'admin' THEN node IS NULL AND bri.classification_catalogue_manager(t,actor,sub,sid,issuer)
        WHEN 'csv_submit' THEN bri.csv_has_authority(t,actor,sub,sid,issuer,node,'source:submit')
        WHEN 'xlsx_submit' THEN bri.xlsx_has_authority(t,actor,sub,sid,issuer,node)
        WHEN 'csv_review' THEN bri.csv_has_authority(t,actor,sub,sid,issuer,node,'knowledge:review')
        WHEN 'xlsx_review' THEN bri.xlsx_governance_authorized(t,actor,sub,sid,issuer,node,'knowledge:review')
        ELSE false END) IS NOT TRUE THEN
        RAISE EXCEPTION 'Classification catalogue denied' USING ERRCODE='42501';
    END IF;
    RETURN (SELECT coalesce(jsonb_agg(jsonb_build_object(
                'category_id',c.category_id,'category_label',c.label,'classification_id',k.classification_id,
                'label',k.label,'description',k.description,'retired',k.retired_at IS NOT NULL)
                ORDER BY c.category_id COLLATE "C",k.classification_id COLLATE "C"),
                '[]'::jsonb)
            FROM bri.knowledge_classifications k JOIN bri.knowledge_classification_categories c USING (tenant_id,category_id)
            WHERE k.tenant_id=t AND (operation='admin' OR k.retired_at IS NULL));
END $$;
REVOKE ALL ON FUNCTION bri.hosted_classification_selection(text,uuid,uuid,uuid,text,text,text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_classification_selection(text,uuid,uuid,uuid,text,text,text) TO bri_csv_intake,bri_xlsx_submitter,bri_xlsx_reviewer;
-- Hosted CSV review preserves 0031/0038 locks, visibility, metadata receipts and native audit.
CREATE POLICY hosted_csv_review_history ON bri.csv_audit_events FOR SELECT TO bri_migrator
    USING (session_user='bri_csv_intake'
       AND tenant_id=nullif(current_setting('bri.csv_review_tenant',true),'')
       AND job_id::text=current_setting('bri.csv_review_job',true)
       AND event IN ('submitted','ready','claimed','lease_expired','retry','failed','proposed','approved','rejected'));

-- Source: db/migrations/0031_csv_review_workspace.sql :: csv_review_queue (private original unchanged).
CREATE FUNCTION bri.hosted_csv_review_queue(t text,actor uuid,sub uuid,sid uuid,issuer text,
                                     status text,after_id uuid,page_size integer)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE result jsonb;
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    IF session_user <> 'bri_csv_intake' THEN
        RAISE EXCEPTION 'CSV review denied' USING ERRCODE = '42501';
    END IF;
    IF status IS NULL OR status NOT IN ('proposed','approved','rejected','failed')
       OR page_size IS NULL OR page_size NOT BETWEEN 1 AND 50 THEN
        RAISE EXCEPTION 'invalid CSV review page' USING ERRCODE = '22023';
    END IF;

    -- Both the anchor and the page resolve against the same visible relation.
    -- An absent/hidden/wrong-status anchor produces an empty page, not a scan
    -- from the beginning or a position derived from an inaccessible row.
    WITH visible AS NOT MATERIALIZED (
        SELECT j.job_id,j.proposal_id,j.state,j.scope_node_id,j.created_at
        FROM bri.csv_jobs j
        WHERE j.tenant_id=t AND j.state=status
          AND j.state IN ('proposed','approved','rejected','failed')
          AND actor NOT IN (j.actor_id,j.creator_id)
          AND bri.csv_has_authority(t,actor,sub,sid,$5,j.scope_node_id,'knowledge:review')
    ), anchor AS (
        SELECT v.created_at,v.job_id FROM visible v WHERE v.job_id=after_id
    ), page AS (
        SELECT v.* FROM visible v
        WHERE after_id IS NULL OR (v.created_at,v.job_id) > (SELECT a.created_at,a.job_id FROM anchor a)
        ORDER BY v.created_at,v.job_id LIMIT page_size + 1
    ), numbered AS (
        SELECT p.*,row_number() OVER (ORDER BY p.created_at,p.job_id) AS ordinal FROM page p
    )
    -- Bound display labels only; visibility above uses the full scope key.
    SELECT jsonb_build_object(
        'items',coalesce(jsonb_agg(jsonb_build_object('id',n.proposal_id,'state',n.state,
                   'node_id',CASE WHEN char_length(n.scope_node_id) > 256
                                  THEN left(n.scope_node_id,255) || '…' ELSE n.scope_node_id END,
                   'created_at',n.created_at) ORDER BY n.ordinal)
                   FILTER (WHERE n.ordinal <= page_size),'[]'::jsonb),
        'next_cursor',CASE WHEN count(*) > page_size THEN
            max(n.job_id::text) FILTER (WHERE n.ordinal = page_size) END)
    INTO result FROM numbered n;
    RETURN result;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_review_queue(text,uuid,uuid,uuid,text,text,uuid,integer) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_review_queue(text,uuid,uuid,uuid,text,text,uuid,integer) TO bri_csv_intake;

-- Source: db/migrations/0031_csv_review_workspace.sql :: csv_review_detail (private original unchanged).
CREATE FUNCTION bri.hosted_csv_review_detail(t text,actor uuid,sub uuid,sid uuid,issuer text,
                                      item_id uuid,evidence_offset integer)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    j bri.csv_jobs;
    provenance jsonb;
    evidence_page text;
    next_offset integer;
    history jsonb;
    previous_tenant text;
    previous_job text;
    chunk_size constant integer := 4096;
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    IF session_user <> 'bri_csv_intake' THEN
        RAISE EXCEPTION 'CSV review denied' USING ERRCODE = '42501';
    END IF;
    IF evidence_offset IS NULL OR evidence_offset NOT BETWEEN 0 AND 20000000 THEN
        RAISE EXCEPTION 'invalid CSV review evidence offset' USING ERRCODE = '22023';
    END IF;

    SELECT x.* INTO j FROM bri.csv_jobs x
    WHERE (x.tenant_id,x.job_id)=(t,item_id) AND x.state IN ('proposed','approved','rejected','failed')
      AND actor NOT IN (x.actor_id,x.creator_id)
      AND bri.csv_has_authority(t,actor,sub,sid,$5,x.scope_node_id,'knowledge:review');
    IF NOT FOUND THEN RETURN NULL; END IF;

    -- A failed intake is not a proposal. For reviewable lineage require the
    -- exact governed parent chain, including the A12 job's generated IDs.
    IF j.state <> 'failed' THEN
        SELECT jsonb_build_object('source_id',s.source_id,'source_version_id',v.source_version_id,
                   'source_version',v.version_label,'extraction_id',x.extraction_id,
                   'original_sha256',e.original_sha256,'content_sha256',x.content_sha256,
                   'csv_first_line',e.first_line,'csv_last_line',e.last_line),
               substring(x.content FROM evidence_offset + 1 FOR chunk_size + 1)
        INTO provenance,evidence_page
        FROM bri.knowledge_proposals p
        JOIN bri.source_extractions x ON (x.tenant_id,x.extraction_id,x.scope_node_id) =
                                         (p.tenant_id,p.extraction_id,p.scope_node_id) AND x.csv_governed
        JOIN bri.source_records s ON (s.tenant_id,s.source_id,s.scope_node_id) =
                                      (x.tenant_id,x.source_id,x.scope_node_id) AND s.csv_governed
        JOIN bri.source_versions v ON (v.tenant_id,v.source_id,v.source_version_id,v.content_sha256) =
                                       (x.tenant_id,x.source_id,x.source_version_id,x.content_sha256) AND v.csv_governed
        JOIN bri.csv_source_evidence e ON (e.tenant_id,e.source_id,e.source_version_id) =
                                           (v.tenant_id,v.source_id,v.source_version_id)
        WHERE (p.tenant_id,p.proposal_id,p.scope_node_id,p.csv_creator_id) =
              (j.tenant_id,j.proposal_id,j.scope_node_id,j.creator_id) AND p.csv_governed
          AND (x.extraction_id,s.source_id,v.source_version_id,e.original_sha256) =
              (j.proposal_id,j.proposal_id,j.proposal_id,j.original_sha256);
        IF char_length(evidence_page) > chunk_size THEN
            evidence_page := left(evidence_page,chunk_size);
            next_offset := evidence_offset + chunk_size;
        END IF;
    END IF;

    -- Bind the keys from the authorized row only, never from caller settings.
    -- Restore the caller's settings on success; an error rolls them back.
    previous_tenant := current_setting('bri.csv_review_tenant',true);
    previous_job := current_setting('bri.csv_review_job',true);
    PERFORM set_config('bri.csv_review_tenant',j.tenant_id,true),
            set_config('bri.csv_review_job',j.job_id::text,true);
    SELECT coalesce(jsonb_agg(jsonb_build_object('event',a.event,'occurred_at',a.occurred_at,
               'reason',CASE WHEN a.event IN ('failed','retry','lease_expired') THEN a.reason END)
               ORDER BY a.occurred_at,a.event_id),'[]'::jsonb)
    INTO history FROM (
        SELECT h.event,h.occurred_at,h.reason,h.event_id FROM bri.csv_audit_events h
        WHERE (h.tenant_id,h.job_id)=(j.tenant_id,j.job_id)
          AND h.event IN ('submitted','ready','claimed','lease_expired','retry',
                          'failed','proposed','approved','rejected')
        ORDER BY h.occurred_at,h.event_id LIMIT 32
    ) a;
    PERFORM set_config('bri.csv_review_tenant',coalesce(previous_tenant,''),true),
            set_config('bri.csv_review_job',coalesce(previous_job,''),true);

    RETURN jsonb_build_object('id',j.proposal_id,'state',j.state,
        'node_id',CASE WHEN char_length(j.scope_node_id) > 256
                       THEN left(j.scope_node_id,255) || '…' ELSE j.scope_node_id END,
        'created_at',j.created_at,'provenance',provenance,'evidence',evidence_page,
        'next_evidence_offset',next_offset,'history',history);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_review_detail(text,uuid,uuid,uuid,text,uuid,integer) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_review_detail(text,uuid,uuid,uuid,text,uuid,integer) TO bri_csv_intake;

-- Source: db/migrations/0031_csv_review_workspace.sql :: csv_review_decide (private original unchanged).
CREATE FUNCTION bri.hosted_csv_review_decide(t text,actor uuid,sid uuid,issuer text,
                                      item_id uuid,decision text,correlation uuid)
RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.csv_jobs;
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    IF session_user <> 'bri_csv_intake' OR correlation IS NULL THEN
        RAISE EXCEPTION 'CSV review workspace denied' USING ERRCODE = '42501';
    END IF;

    -- Take the A12 governance fence and session guard before checking visibility.
    PERFORM bri.csv_lock_actor(actor);
    -- Qualify the row before LockRows so a hidden job is not a lock target.
    SELECT x.* INTO j FROM bri.csv_jobs x
    WHERE (x.tenant_id,x.job_id)=(t,item_id) AND x.state IN ('proposed','approved','rejected','failed')
      AND actor NOT IN (x.actor_id,x.creator_id)
      AND bri.csv_has_authority(t,actor,nullif(current_setting('bri.auth_user_id',true),'')::uuid,
                                sid,hosted_csv_review_decide.issuer,x.scope_node_id,'knowledge:review')
    FOR UPDATE;
    -- Recheck the locked row and live authority after a possible wait.
    IF NOT FOUND OR j.state NOT IN ('proposed','approved','rejected','failed')
       OR actor IN (j.actor_id,j.creator_id)
       OR NOT bri.csv_has_authority(t,actor,nullif(current_setting('bri.auth_user_id',true),'')::uuid,
                                    sid,issuer,j.scope_node_id,'knowledge:review') THEN
        RETURN NULL;
    END IF;

    -- A12 takes the same locks again in this transaction, on its own locked
    -- rows. It alone decides, including terminal conflicts and the audit write.
    RETURN bri.csv_review(t,actor,sid,issuer,j.proposal_id,decision,correlation);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_review_decide(text,uuid,uuid,text,uuid,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: db/migrations/0038_knowledge_metadata_validation.sql :: km_decide_initial (private original unchanged).
CREATE FUNCTION bri.hosted_km_decide_initial(t text,actor uuid,sub uuid,sid uuid,issuer text,job uuid,decision text,
    request_id uuid,correlation uuid,fmt text,metadata jsonb) RETURNS jsonb
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE j bri.csv_jobs; d bri.knowledge_metadata_initial_decisions; p uuid; record_id uuid;
DECLARE native_result text; revised bigint; node text; replacement uuid; m bri.km_input;
BEGIN
    IF request_id IS NULL OR correlation IS NULL OR NOT coalesce(
            (fmt='csv' AND decision IN ('approved','rejected')) OR (fmt='xlsx' AND decision IN ('approve','reject')),false) THEN
        RAISE EXCEPTION 'Invalid metadata decision' USING ERRCODE='22023';
    END IF;
    IF fmt='csv' THEN
        -- Same fence and row ordering as the workspace/native review path.
        PERFORM bri.csv_lock_actor(actor);
        SELECT x.* INTO j FROM bri.csv_jobs x WHERE (x.tenant_id,x.job_id)=(t,job)
          AND x.state IN ('proposed','approved','rejected','failed') AND actor NOT IN (x.actor_id,x.creator_id)
          AND bri.csv_has_authority(t,actor,sub,sid,hosted_km_decide_initial.issuer,x.scope_node_id,'knowledge:review') FOR UPDATE;
        IF NOT FOUND OR j.state NOT IN ('proposed','approved','rejected','failed') OR actor IN (j.actor_id,j.creator_id)
            OR NOT bri.csv_has_authority(t,actor,sub,sid,issuer,j.scope_node_id,'knowledge:review') THEN RETURN NULL; END IF;
        node := j.scope_node_id;
    ELSE
        IF NOT EXISTS (SELECT FROM bri.xlsx_review_visible(t,actor,sub,sid,issuer) v WHERE v.job_id=job) THEN RETURN NULL; END IF;
        PERFORM bri.xlsx_lock_actor(actor,sub,sid);
        SELECT x.scope_node_id INTO node FROM bri.xlsx_jobs x WHERE (x.tenant_id,x.job_id)=(t,job)
          AND EXISTS (SELECT FROM bri.xlsx_review_visible(t,actor,sub,sid,hosted_km_decide_initial.issuer) v WHERE v.job_id=x.job_id)
          FOR UPDATE;
        IF NOT FOUND OR NOT EXISTS (SELECT FROM bri.xlsx_review_visible(t,actor,sub,sid,issuer) v WHERE v.job_id=job) THEN RETURN NULL; END IF;
    END IF;
    SELECT x.* INTO d FROM bri.knowledge_metadata_initial_decisions x WHERE (x.tenant_id,x.format,x.job_id)=(t,fmt,job);
    IF FOUND THEN
        IF (d.actor_id,d.request_id,d.decision,d.replacement_payload_id IS NOT NULL)
            IS DISTINCT FROM (actor,request_id,decision,metadata IS NOT NULL) THEN
            RAISE EXCEPTION 'Metadata decision conflict' USING ERRCODE='23505';
        END IF;
        IF metadata IS NOT NULL THEN
            BEGIN
                m := bri.km_parse(metadata);
            EXCEPTION WHEN invalid_parameter_value THEN
                RAISE EXCEPTION 'Metadata decision conflict' USING ERRCODE='23505';
            END;
            IF bri.km_input_for(t,d.replacement_payload_id) IS DISTINCT FROM m THEN
                RAISE EXCEPTION 'Metadata decision conflict' USING ERRCODE='23505';
            END IF;
        END IF;
        RETURN bri.km_initial_receipt(d);
    END IF;
    IF decision IN ('approve','approved') THEN
        SELECT i.payload_id INTO p FROM bri.knowledge_metadata_initial i WHERE (i.tenant_id,i.format,i.job_id)=(t,fmt,job);
        IF FOUND THEN revised := 1; END IF;
    END IF;
    IF metadata IS NOT NULL THEN
        IF revised IS NULL THEN
            RAISE EXCEPTION 'Replacement requires approval of a classified proposal' USING ERRCODE='22023';
        END IF;
        replacement := bri.km_store(t,node,bri.km_parse(metadata));
        p := replacement;
    END IF;
    INSERT INTO bri.knowledge_metadata_initial_decisions
        (tenant_id,format,job_id,actor_id,request_id,correlation,decision,metadata_revision,replacement_payload_id)
        VALUES (t,fmt,job,actor,request_id,correlation,decision,revised,replacement) RETURNING * INTO d;
    IF fmt='csv' THEN
        native_result := bri.hosted_csv_review_decide(t,actor,sid,issuer,job,decision,correlation);
        record_id := job;
    ELSE
        native_result := bri.hosted_xlsx_review_decide(t,actor,sub,sid,issuer,job,decision,request_id,correlation);
        IF revised IS NOT NULL THEN
            SELECT k.record_id INTO STRICT record_id FROM bri.xlsx_validated_knowledge k WHERE (k.tenant_id,k.job_id)=(t,job);
        END IF;
    END IF;
    IF native_result IS DISTINCT FROM decision THEN
        RAISE EXCEPTION 'Metadata decision lost authority' USING ERRCODE='42501';
    END IF;
    IF revised IS NOT NULL THEN PERFORM bri.km_revision(t,fmt,job,record_id,revised,p); END IF;
    IF (CASE WHEN fmt='csv' THEN bri.csv_has_authority(t,actor,sub,sid,issuer,j.scope_node_id,'knowledge:review')
             ELSE EXISTS (SELECT FROM bri.xlsx_review_visible(t,actor,sub,sid,issuer) v WHERE v.job_id=job) END) IS NOT TRUE THEN
        RAISE EXCEPTION 'Metadata decision lost authority' USING ERRCODE='42501';
    END IF;
    RETURN bri.km_initial_receipt(d);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_km_decide_initial(text,uuid,uuid,uuid,text,uuid,text,uuid,uuid,text,jsonb) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: db/migrations/0038_knowledge_metadata_validation.sql :: csv_review_metadata_v1 (private original unchanged).
CREATE FUNCTION bri.hosted_csv_review_metadata_v1(t text,actor uuid,sid uuid,issuer text,job uuid,decision text,request_id uuid,
    correlation uuid,metadata jsonb DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    RETURN bri.hosted_km_decide_initial(t,actor,nullif(current_setting('bri.auth_user_id',true),'')::uuid,sid,issuer,job,
        decision,request_id,correlation,'csv',metadata);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_review_metadata_v1(text,uuid,uuid,text,uuid,text,uuid,uuid,jsonb) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_review_metadata_v1(text,uuid,uuid,text,uuid,text,uuid,uuid,jsonb) TO bri_csv_intake;

-- Source: db/migrations/0038_knowledge_metadata_validation.sql :: csv_review_metadata_detail_v1 (private original unchanged).
CREATE FUNCTION bri.hosted_csv_review_metadata_detail_v1(t text,actor uuid,sub uuid,sid uuid,issuer text,
    job uuid,evidence_offset integer) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_intake');
    RETURN bri.km_initial_detail(t,'csv',job,bri.hosted_csv_review_detail(t,actor,sub,sid,issuer,job,evidence_offset));
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_review_metadata_detail_v1(text,uuid,uuid,uuid,text,uuid,integer) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_review_metadata_detail_v1(text,uuid,uuid,uuid,text,uuid,integer) TO bri_csv_intake;
-- Hosted-only counterparts of native XLSX transport entrypoints. Original socket
-- guards remain untouched. Outer worker wrappers still enforce exact enrollment.
CREATE POLICY hosted_xlsx_bound_issuer ON bri.provider_event_source FOR SELECT TO bri_migrator
    USING (session_user IN ('bri_xlsx_submitter','bri_xlsx_worker','bri_xlsx_reviewer'));

-- Source: 0033 :: xlsx_submit; transport-role check only.
CREATE FUNCTION bri.hosted_native_xlsx_submit(t text, actor uuid, sub uuid, sid uuid, issuer text, node text,
                                request_key uuid, byte_count integer, original_sha256 text, correlation uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.xlsx_jobs; creator uuid;
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_submitter');
    PERFORM bri.xlsx_lock_actor(actor,sub,sid);
    IF NOT bri.xlsx_has_authority(t,actor,sub,sid,issuer,node) THEN
        RAISE EXCEPTION 'XLSX intake denied' USING ERRCODE = '42501';
    END IF;
    IF request_key IS NULL OR correlation IS NULL OR NOT coalesce(original_sha256 ~ '^[0-9a-f]{64}$',false)
       OR NOT coalesce(byte_count BETWEEN 1 AND 5000000,false) THEN
        RAISE EXCEPTION 'invalid XLSX submission metadata' USING ERRCODE = '22023';
    END IF;
    SELECT * INTO j FROM bri.xlsx_jobs x WHERE (x.tenant_id,x.actor_id,x.request_key)=(t,actor,$7);
    IF FOUND THEN
        IF (j.scope_node_id,j.byte_count,j.original_sha256) <> (node,byte_count,original_sha256) THEN
            RAISE EXCEPTION 'XLSX request key conflict' USING ERRCODE = '23505';
        END IF;
    ELSE
        SELECT c.creator_id INTO creator FROM bri.xlsx_worker_creators c WHERE c.tenant_id=t;
        IF creator IS NOT DISTINCT FROM actor OR NOT bri.xlsx_creator_active(t,creator,issuer) THEN
            RAISE EXCEPTION 'XLSX creator binding unavailable' USING ERRCODE = '42501';
        END IF;
        INSERT INTO bri.xlsx_jobs (tenant_id,scope_node_id,actor_id,creator_id,auth_user_id,session_id,issuer,
                                   request_key,byte_count,original_sha256)
            VALUES (t,node,actor,creator,sub,sid,issuer,$7,$8,$9) RETURNING * INTO j;
        PERFORM bri.xlsx_audit(j,'submitted',correlation,actor);
    END IF;
    RETURN bri.xlsx_receipt(j,true);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_native_xlsx_submit(text,uuid,uuid,uuid,text,text,uuid,integer,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: 0033 :: xlsx_mark_ready; transport-role check only.
CREATE FUNCTION bri.hosted_native_xlsx_mark_ready(t text, actor uuid, sub uuid, sid uuid, issuer text, job uuid, correlation uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.xlsx_jobs;
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_submitter');
    IF correlation IS NULL THEN RAISE EXCEPTION 'invalid XLSX correlation' USING ERRCODE = '22023'; END IF;
    PERFORM bri.xlsx_lock_actor(actor,sub,sid);
    j := bri.xlsx_user_job(t,actor,sub,sid,issuer,job);
    SELECT * INTO STRICT j FROM bri.xlsx_jobs x WHERE (x.tenant_id,x.job_id)=(t,job) FOR UPDATE;
    IF j.state='creating' THEN
        UPDATE bri.xlsx_jobs x SET state='ready',available_at=clock_timestamp()
            WHERE (x.tenant_id,x.job_id)=(t,job) RETURNING * INTO j;
        PERFORM bri.xlsx_audit(j,'ready',correlation,actor);
    END IF;
    RETURN bri.xlsx_receipt(j,false);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_native_xlsx_mark_ready(text,uuid,uuid,uuid,text,uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: 0033 :: xlsx_status; transport-role check only.
CREATE FUNCTION bri.hosted_native_xlsx_status(t text, actor uuid, sub uuid, sid uuid, issuer text, job uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_submitter');
    RETURN bri.xlsx_receipt(bri.xlsx_user_job(t,actor,sub,sid,issuer,job),false);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_native_xlsx_status(text,uuid,uuid,uuid,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: 0033 :: xlsx_worker_job; transport-role check only.
CREATE FUNCTION bri.hosted_native_xlsx_worker_job(job uuid, correlation uuid) RETURNS bri.xlsx_jobs
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.xlsx_jobs;
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_worker');
    IF correlation IS NULL THEN RAISE EXCEPTION 'invalid XLSX correlation' USING ERRCODE = '22023'; END IF;
    SELECT * INTO j FROM bri.xlsx_jobs x WHERE x.job_id=job;
    IF NOT FOUND OR j.state NOT IN ('ready','processing') THEN RETURN NULL; END IF;
    PERFORM bri.xlsx_lock_actor(j.actor_id,j.auth_user_id,j.session_id);
    SELECT * INTO STRICT j FROM bri.xlsx_jobs x WHERE (x.tenant_id,x.job_id)=(j.tenant_id,job) FOR UPDATE;
    RETURN j;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_native_xlsx_worker_job(uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: 0033 :: xlsx_claim; transport-role check only.
CREATE FUNCTION bri.hosted_native_xlsx_claim(job uuid, correlation uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.xlsx_jobs; retry_at timestamptz;
BEGIN
    j := bri.hosted_native_xlsx_worker_job(job,correlation);
    IF j.job_id IS NULL OR j.state NOT IN ('ready','processing') OR j.available_at>clock_timestamp()
       OR j.lease_until>clock_timestamp() THEN RETURN NULL; END IF;
    IF NOT bri.xlsx_worker_authorized(j) THEN
        PERFORM bri.xlsx_end_attempt(j,'authority_lost',correlation);
        RETURN NULL;
    END IF;
    IF j.state='processing' THEN
        PERFORM bri.xlsx_audit(j,'lease_expired',correlation,NULL,'lease_expired');
        IF j.attempt=3 THEN
            PERFORM bri.xlsx_end_attempt(j,'lease_expired',correlation);
            RETURN NULL;
        END IF;
        retry_at := j.lease_until + CASE j.attempt WHEN 1 THEN interval '5 seconds' ELSE interval '15 seconds' END;
        PERFORM bri.xlsx_end_attempt(j,'lease_expired',correlation,retry_at);
        IF retry_at>clock_timestamp() THEN RETURN NULL; END IF;
    END IF;
    UPDATE bri.xlsx_jobs x SET state='processing',attempt=x.attempt+1,lease_until=clock_timestamp()+interval '60 seconds',reason=NULL
        WHERE (x.tenant_id,x.job_id)=(j.tenant_id,job) RETURNING * INTO j;
    PERFORM bri.xlsx_audit(j,'claimed',correlation);
    RETURN jsonb_build_object('job_id',j.job_id,'tenant_id',j.tenant_id,'artifact_key',j.artifact_key,
                              'byte_count',j.byte_count,'original_sha256',j.original_sha256,'attempt',j.attempt);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_native_xlsx_claim(uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: 0033 :: xlsx_complete; transport-role check only.
CREATE FUNCTION bri.hosted_native_xlsx_complete(job uuid, attempt integer, canonical_text text, canonical_sha256 text,
                                   extractor_version integer, canonicalization_version integer, sheet_id text,
                                   sheet_title text, cell_range text, correlation uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.xlsx_jobs; document jsonb;
BEGIN
    j := bri.hosted_native_xlsx_worker_job(job,correlation);
    IF j.job_id IS NULL OR j.state<>'processing' OR j.attempt IS DISTINCT FROM attempt
       OR j.lease_until<=clock_timestamp() THEN RETURN 'stale'; END IF;
    IF NOT bri.xlsx_worker_authorized(j) THEN RETURN bri.xlsx_end_attempt(j,'authority_lost',correlation); END IF;
    IF NOT coalesce(octet_length(canonical_text) BETWEEN 1 AND 2097152,false)
       OR NOT coalesce(canonical_sha256 ~ '^[0-9a-f]{64}$',false)
       OR encode(sha256(convert_to(canonical_text,'UTF8')),'hex') <> canonical_sha256
       OR extractor_version IS DISTINCT FROM 1 OR canonicalization_version IS DISTINCT FROM 1
       OR NOT coalesce(sheet_id ~ '^[1-9][0-9]{0,9}$',false)
       OR NOT coalesce(length(sheet_title) BETWEEN 1 AND 31,false)
       OR NOT coalesce(cell_range ~ '^A1(:[A-Z]{1,2}[1-9][0-9]{0,4})?$',false) THEN
        RAISE EXCEPTION 'invalid XLSX extraction metadata' USING ERRCODE = '22023';
    END IF;
    -- Strict canonicalization is performed by the bounded extractor; verify
    -- the digest and that the recorded locator agrees with the canonical frame.
    BEGIN
        document := canonical_text::jsonb;
    EXCEPTION WHEN data_exception THEN
        RAISE EXCEPTION 'invalid XLSX extraction metadata' USING ERRCODE = '22023';
    END;
    IF document->'version' IS DISTINCT FROM to_jsonb(canonicalization_version)
       OR document->'worksheet' IS DISTINCT FROM jsonb_build_object('identity',sheet_id,'title',sheet_title,'range',cell_range)
       OR jsonb_typeof(document->'rows') IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'invalid XLSX extraction metadata' USING ERRCODE = '22023';
    END IF;
    IF j.lease_until<=clock_timestamp() THEN RETURN 'stale'; END IF;
    IF NOT bri.xlsx_worker_authorized(j) THEN RETURN bri.xlsx_end_attempt(j,'authority_lost',correlation); END IF;
    INSERT INTO bri.xlsx_sources (tenant_id,job_id,scope_node_id,creator_id)
        VALUES (j.tenant_id,job,j.scope_node_id,j.creator_id);
    INSERT INTO bri.xlsx_source_versions (tenant_id,job_id,original_sha256,canonical_sha256,sheet_id,sheet_title,cell_range)
        VALUES (j.tenant_id,job,j.original_sha256,$4,$7,$8,$9);
    INSERT INTO bri.xlsx_extractions (tenant_id,job_id,canonical_text,canonical_sha256,extractor_version,canonicalization_version)
        VALUES (j.tenant_id,job,$3,$4,$5,$6);
    INSERT INTO bri.xlsx_pending_proposals (tenant_id,job_id) VALUES (j.tenant_id,job);
    UPDATE bri.xlsx_jobs x SET state='proposed',lease_until=NULL,reason=NULL
        WHERE (x.tenant_id,x.job_id)=(j.tenant_id,job) RETURNING * INTO j;
    PERFORM bri.xlsx_audit(j,'proposed',correlation,j.creator_id);
    RETURN j.state;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_native_xlsx_complete(uuid,integer,text,text,integer,integer,text,text,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: 0033 :: xlsx_fail; transport-role check only.
CREATE FUNCTION bri.hosted_native_xlsx_fail(job uuid, attempt integer, reason text, correlation uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.xlsx_jobs; retry_at timestamptz;
BEGIN
    j := bri.hosted_native_xlsx_worker_job(job,correlation);
    IF j.job_id IS NULL OR j.state<>'processing' OR j.attempt IS DISTINCT FROM attempt
       OR j.lease_until<=clock_timestamp() THEN RETURN 'stale'; END IF;
    IF NOT bri.xlsx_worker_authorized(j) THEN RETURN bri.xlsx_end_attempt(j,'authority_lost',correlation); END IF;
    reason := CASE WHEN reason IN ('unsupported_workbook','resource_limit','integrity_failure','processing_failed',
                                   'infrastructure_unavailable') THEN reason ELSE 'processing_failed' END;
    IF reason='infrastructure_unavailable' AND attempt<3 THEN
        retry_at := clock_timestamp() + CASE attempt WHEN 1 THEN interval '5 seconds' ELSE interval '15 seconds' END;
    END IF;
    RETURN bri.xlsx_end_attempt(j,reason,correlation,retry_at);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_native_xlsx_fail(uuid,integer,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: db/migrations/0038_knowledge_metadata_validation.sql :: xlsx_submit_metadata_v1; native validation/publication separation retained.
CREATE FUNCTION bri.hosted_xlsx_submit_metadata_v1(t text,actor uuid,sub uuid,sid uuid,issuer text,node text,request_key uuid,
    byte_count integer,original_sha256 text,correlation uuid,metadata jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE existed boolean; receipt jsonb;
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_submitter');
    PERFORM bri.xlsx_lock_actor(actor,sub,sid);
    SELECT EXISTS (SELECT FROM bri.xlsx_jobs x WHERE (x.tenant_id,x.actor_id,x.request_key)=(t,actor,$7)) INTO existed;
    receipt := bri.hosted_native_xlsx_submit(t,actor,sub,sid,issuer,node,request_key,byte_count,original_sha256,correlation);
    PERFORM bri.km_bind_initial(t,'xlsx',(receipt->>'job_id')::uuid,node,existed,metadata);
    IF bri.xlsx_has_authority(t,actor,sub,sid,issuer,node) IS NOT TRUE THEN
        RAISE EXCEPTION 'Metadata reservation lost authority' USING ERRCODE='42501';
    END IF;
    RETURN receipt;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_submit_metadata_v1(text,uuid,uuid,uuid,text,text,uuid,integer,text,uuid,jsonb) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_submit_metadata_v1(text,uuid,uuid,uuid,text,text,uuid,integer,text,uuid,jsonb) TO bri_xlsx_submitter;

-- Source: db/migrations/0034_protected_xlsx_governance.sql :: xlsx_review_queue; native validation/publication separation retained.
CREATE FUNCTION bri.hosted_xlsx_review_queue(t text, actor uuid, sub uuid, sid uuid, issuer text,
                                     after_id uuid, page_size integer) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_reviewer');
    IF page_size IS NULL OR page_size NOT BETWEEN 1 AND 21 THEN
        RAISE EXCEPTION 'Invalid XLSX review page' USING ERRCODE='22023';
    END IF;
    RETURN (WITH visible AS NOT MATERIALIZED (SELECT * FROM bri.xlsx_review_visible(t,actor,sub,sid,issuer)),
        page AS (SELECT v.* FROM visible v WHERE after_id IS NULL OR (v.job_id>after_id AND
                 EXISTS (SELECT FROM visible a WHERE a.job_id=after_id)) ORDER BY v.job_id LIMIT page_size)
        SELECT coalesce(jsonb_agg(to_jsonb(page) ORDER BY page.job_id),'[]'::jsonb) FROM page);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_review_queue(text,uuid,uuid,uuid,text,uuid,integer) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_review_queue(text,uuid,uuid,uuid,text,uuid,integer) TO bri_xlsx_reviewer;

-- Source: db/migrations/0034_protected_xlsx_governance.sql :: xlsx_review_detail; native validation/publication separation retained.
CREATE FUNCTION bri.hosted_xlsx_review_detail(t text, actor uuid, sub uuid, sid uuid, issuer text, job uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE visible record;
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_reviewer');
    SELECT v.* INTO visible FROM bri.xlsx_review_visible(t,actor,sub,sid,issuer) v WHERE v.job_id=job;
    IF NOT FOUND THEN RETURN NULL; END IF;
    RETURN to_jsonb(visible) || bri.xlsx_worksheet_frame(t,job);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_review_detail(text,uuid,uuid,uuid,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_review_detail(text,uuid,uuid,uuid,text,uuid) TO bri_xlsx_reviewer;

-- Source: db/migrations/0034_protected_xlsx_governance.sql :: xlsx_review_decide; native validation/publication separation retained.
CREATE FUNCTION bri.hosted_xlsx_review_decide(t text, actor uuid, sub uuid, sid uuid, issuer text,
                                      job uuid, action text, request_id uuid, correlation uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE j bri.xlsx_jobs; prior bri.xlsx_review_decisions;
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_reviewer');
    IF action IS NULL OR action NOT IN ('approve','reject') OR request_id IS NULL OR correlation IS NULL THEN
        RAISE EXCEPTION 'Invalid XLSX decision' USING ERRCODE='22023';
    END IF;
    -- No locks (not even the shared mutation fence) for a hidden request.
    IF NOT EXISTS (SELECT FROM bri.xlsx_review_visible(t,actor,sub,sid,issuer) v WHERE v.job_id=job) THEN
        RETURN NULL;
    END IF;
    PERFORM bri.xlsx_lock_actor(actor,sub,sid);
    SELECT x.* INTO j FROM bri.xlsx_jobs x WHERE (x.tenant_id,x.job_id)=(t,job)
      AND EXISTS (SELECT FROM bri.xlsx_review_visible(t,actor,sub,sid,hosted_xlsx_review_decide.issuer) v WHERE v.job_id=x.job_id)
      FOR UPDATE;
    IF NOT FOUND OR NOT EXISTS (SELECT FROM bri.xlsx_review_visible(t,actor,sub,sid,issuer) v WHERE v.job_id=job) THEN
        RETURN NULL;
    END IF;
    SELECT d.* INTO prior FROM bri.xlsx_review_decisions d WHERE (d.tenant_id,d.job_id)=(t,job);
    IF FOUND THEN
        IF (prior.actor_id,prior.request_id,prior.decision) IS DISTINCT FROM (actor,request_id,action) THEN
            RAISE EXCEPTION 'XLSX decision conflict' USING ERRCODE='23505';
        END IF;
    ELSE
        INSERT INTO bri.xlsx_review_decisions (tenant_id,job_id,actor_id,request_id,decision)
        VALUES (t,job,actor,request_id,action);
        IF action='approve' THEN
            INSERT INTO bri.xlsx_validated_knowledge (tenant_id,job_id) VALUES (t,job);
        END IF;
        INSERT INTO bri.xlsx_governance_audit_events (tenant_id,job_id,actor_id,correlation,event)
        VALUES (t,job,actor,correlation,action);
    END IF;
    RETURN action;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_review_decide(text,uuid,uuid,uuid,text,uuid,text,uuid,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: db/migrations/0038_knowledge_metadata_validation.sql :: xlsx_review_metadata_v1; native validation/publication separation retained.
CREATE FUNCTION bri.hosted_xlsx_review_metadata_v1(t text,actor uuid,sub uuid,sid uuid,issuer text,job uuid,action text,request_id uuid,
    correlation uuid,metadata jsonb DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_reviewer');
    RETURN bri.hosted_km_decide_initial(t,actor,sub,sid,issuer,job,action,request_id,correlation,'xlsx',metadata);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_review_metadata_v1(text,uuid,uuid,uuid,text,uuid,text,uuid,uuid,jsonb) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_review_metadata_v1(text,uuid,uuid,uuid,text,uuid,text,uuid,uuid,jsonb) TO bri_xlsx_reviewer;

-- Source: db/migrations/0038_knowledge_metadata_validation.sql :: xlsx_review_metadata_detail_v1; native validation/publication separation retained.
CREATE FUNCTION bri.hosted_xlsx_review_metadata_detail_v1(t text,actor uuid,sub uuid,sid uuid,issuer text,job uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_xlsx_reviewer');
    RETURN bri.km_initial_detail(t,'xlsx',job,bri.hosted_xlsx_review_detail(t,actor,sub,sid,issuer,job));
END $$;
REVOKE ALL ON FUNCTION bri.hosted_xlsx_review_metadata_detail_v1(text,uuid,uuid,uuid,text,uuid) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_xlsx_review_metadata_detail_v1(text,uuid,uuid,uuid,text,uuid) TO bri_xlsx_reviewer;
-- Explicit hosted catalogue bootstrap only. No implicit seed and no runtime
-- category/class table rights, role assignment, rename/retire or deletion.
CREATE POLICY hosted_catalogue_category_read ON bri.knowledge_classification_categories FOR SELECT TO bri_migrator
    USING (session_user='bri_classification_catalogue' AND tenant_id=nullif(current_setting('bri.tenant_id',true),''));
CREATE POLICY hosted_catalogue_category_insert ON bri.knowledge_classification_categories FOR INSERT TO bri_migrator
    WITH CHECK (session_user='bri_classification_catalogue' AND tenant_id=nullif(current_setting('bri.tenant_id',true),''));
CREATE POLICY hosted_catalogue_class_read ON bri.knowledge_classifications FOR SELECT TO bri_migrator
    USING (session_user='bri_classification_catalogue' AND tenant_id=nullif(current_setting('bri.tenant_id',true),''));
CREATE POLICY hosted_catalogue_class_insert ON bri.knowledge_classifications FOR INSERT TO bri_migrator
    WITH CHECK (session_user='bri_classification_catalogue' AND tenant_id=nullif(current_setting('bri.tenant_id',true),'') AND retired_at IS NULL);
CREATE POLICY hosted_catalogue_issuer_read ON bri.provider_event_source FOR SELECT TO bri_migrator
    USING (session_user='bri_classification_catalogue');

-- Source: 0037 :: classification_catalogue_lock_manager; native root-manager authority and locks unchanged.
CREATE FUNCTION bri.hosted_classification_catalogue_lock_manager(t text, actor uuid, sub uuid, sid uuid, issuer text)
RETURNS void LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_classification_catalogue');
    IF NOT bri.classification_catalogue_manager(t,actor,sub,sid,issuer) THEN
        RAISE EXCEPTION 'Classification catalogue denied' USING ERRCODE='42501';
    END IF;
    -- Same governance -> session guard -> session order as protected XLSX.
    -- Recheck after waiting, using a fresh READ COMMITTED snapshot.
    PERFORM bri.xlsx_lock_actor(actor,sub,sid);
    IF NOT bri.classification_catalogue_manager(t,actor,sub,sid,issuer) THEN
        RAISE EXCEPTION 'Classification catalogue denied' USING ERRCODE='42501';
    END IF;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_classification_catalogue_lock_manager(text,uuid,uuid,uuid,text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;

-- Source: 0037 :: classification_catalogue_seed; native root-manager authority and locks unchanged.
CREATE FUNCTION bri.hosted_classification_catalogue_seed(t text, actor uuid, sub uuid, sid uuid, issuer text)
RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_classification_catalogue');
    PERFORM bri.hosted_classification_catalogue_lock_manager(t,actor,sub,sid,issuer);
    INSERT INTO bri.knowledge_classification_categories(tenant_id,category_id,label)
    SELECT t,v.id,v.label FROM (VALUES
        ('governance','Governance'), ('operations','Operations'), ('technology','Technology'),
        ('strategy','Strategy'), ('finance','Finance'), ('risk','Risk'), ('experience','Experience'),
        ('organisation','Organisation'), ('general','General')
    ) v(id,label) ON CONFLICT (tenant_id,category_id) DO NOTHING;
    INSERT INTO bri.knowledge_classifications(tenant_id,category_id,classification_id,label)
    SELECT t,v.category,v.id,v.label FROM (VALUES
        ('governance','policy','Policy'), ('governance','regulation','Regulation'),
        ('governance','standard','Standard'), ('governance','decision-record','Decision record'),
        ('operations','process-description','Process description'), ('operations','procedure','Procedure'),
        ('operations','working-instruction','Working instruction'),
        ('technology','application','Application'), ('technology','infrastructure','Infrastructure'),
        ('technology','integration','Integration'), ('technology','technical-architecture','Technical architecture'),
        ('strategy','objective','Objective'), ('strategy','roadmap','Roadmap'), ('strategy','strategic-plan','Strategic plan'),
        ('finance','budget','Budget'), ('finance','contract','Contract'), ('finance','expenditure','Expenditure'),
        ('risk','risk','Risk'), ('risk','control','Control'), ('risk','assessment','Assessment'), ('risk','incident','Incident'),
        ('experience','historical-case','Historical case'), ('experience','lesson-learned','Lesson learned'),
        ('experience','evaluation','Evaluation'),
        ('organisation','responsibility','Responsibility'), ('organisation','capability','Capability'),
        ('organisation','service','Service'), ('general','reference-material','Reference material'),
        ('general','unclassified-knowledge','Unclassified knowledge')
    ) v(category,id,label) ON CONFLICT (tenant_id,classification_id) DO NOTHING;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_classification_catalogue_seed(text,uuid,uuid,uuid,text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_classification_catalogue_seed(text,uuid,uuid,uuid,text) TO bri_classification_catalogue;

-- Source: 0037 :: classification_catalogue_create; native root-manager authority and locks unchanged.
CREATE FUNCTION bri.hosted_classification_catalogue_create(t text, actor uuid, sub uuid, sid uuid, issuer text,
                                                   category text, id text, label text, description text)
RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_classification_catalogue');
    PERFORM bri.hosted_classification_catalogue_lock_manager(t,actor,sub,sid,issuer);
    INSERT INTO bri.knowledge_classifications(tenant_id,category_id,classification_id,label,description)
    VALUES (t,category,id,label,description);
END $$;
REVOKE ALL ON FUNCTION bri.hosted_classification_catalogue_create(text,uuid,uuid,uuid,text,text,text,text,text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_classification_catalogue_create(text,uuid,uuid,uuid,text,text,text,text,text) TO bri_classification_catalogue;

-- Source: 0037 :: classification_catalogue_list; native root-manager authority and locks unchanged.
CREATE FUNCTION bri.hosted_classification_admin_list(t text, actor uuid, sub uuid, sid uuid, issuer text,
                                                 node text, operation text)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_classification_catalogue');
    IF operation IS DISTINCT FROM 'admin' OR node IS NOT NULL THEN
        RAISE EXCEPTION 'Classification catalogue denied' USING ERRCODE='42501';
    END IF;
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'Classification catalogue requires read committed' USING ERRCODE='25001';
    END IF;
    IF (CASE operation
        WHEN 'admin' THEN node IS NULL AND bri.classification_catalogue_manager(t,actor,sub,sid,issuer)
        WHEN 'csv_submit' THEN bri.csv_has_authority(t,actor,sub,sid,issuer,node,'source:submit')
        WHEN 'xlsx_submit' THEN bri.xlsx_has_authority(t,actor,sub,sid,issuer,node)
        WHEN 'csv_review' THEN bri.csv_has_authority(t,actor,sub,sid,issuer,node,'knowledge:review')
        WHEN 'xlsx_review' THEN bri.xlsx_governance_authorized(t,actor,sub,sid,issuer,node,'knowledge:review')
        ELSE false END) IS NOT TRUE THEN
        RAISE EXCEPTION 'Classification catalogue denied' USING ERRCODE='42501';
    END IF;
    RETURN (SELECT coalesce(jsonb_agg(jsonb_build_object(
                'category_id',c.category_id,'category_label',c.label,'classification_id',k.classification_id,
                'label',k.label,'description',k.description,'retired',k.retired_at IS NOT NULL)
                ORDER BY c.category_id COLLATE "C",k.classification_id COLLATE "C"),
                '[]'::jsonb)
            FROM bri.knowledge_classifications k JOIN bri.knowledge_classification_categories c USING (tenant_id,category_id)
            WHERE k.tenant_id=t AND (operation='admin' OR k.retired_at IS NULL));
END $$;
REVOKE ALL ON FUNCTION bri.hosted_classification_admin_list(text,uuid,uuid,uuid,text,text,text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_classification_admin_list(text,uuid,uuid,uuid,text,text,text) TO bri_classification_catalogue;
-- A13 CSV-only protected read, not A15 reporting or A18 unified retrieval.
CREATE FUNCTION bri.hosted_csv_read_published(t text, actor uuid, sub uuid, sid uuid, issuer text)
RETURNS TABLE(proposal_id text, tenant_id text, scope_node_id text, proposed_by text, proposed_at timestamptz,
              title text, source_id text, source_version_id text, version_label text, extraction_id text,
              content text, content_sha256 text, extractor_name text, extractor_version text, source_location text,
              original_sha256 text, first_line integer, last_line integer)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM bri.hosted_role('bri_csv_reader');
    IF session_user <> 'bri_csv_reader' THEN
        RAISE EXCEPTION 'CSV published read denied' USING ERRCODE = '42501';
    END IF;
    RETURN QUERY
    SELECT p.proposal_id,p.tenant_id,p.scope_node_id,p.proposed_by,p.proposed_at,
           s.title,s.source_id,sv.source_version_id,sv.version_label,x.extraction_id,x.content,
           x.content_sha256,x.extractor_name,x.extractor_version,x.source_location,e.original_sha256,e.first_line,e.last_line
    FROM bri.csv_jobs j
    JOIN bri.knowledge_proposals p ON (p.tenant_id,p.proposal_id,p.scope_node_id,p.csv_creator_id) =
                                      (j.tenant_id,j.proposal_id,j.scope_node_id,j.creator_id)
    JOIN bri.validated_knowledge k ON (k.tenant_id,k.proposal_id)=(p.tenant_id,p.proposal_id) AND k.csv_governed
    JOIN bri.source_extractions x ON (x.tenant_id,x.extraction_id,x.scope_node_id) =
                                      (p.tenant_id,p.extraction_id,p.scope_node_id) AND x.csv_governed
    JOIN bri.source_records s ON (s.tenant_id,s.source_id,s.scope_node_id) =
                                  (x.tenant_id,x.source_id,x.scope_node_id) AND s.csv_governed
    JOIN bri.source_versions sv ON (sv.tenant_id,sv.source_id,sv.source_version_id) =
                                    (x.tenant_id,x.source_id,x.source_version_id) AND sv.csv_governed
    JOIN bri.knowledge_record_access r ON (r.tenant_id,r.source_id)=(s.tenant_id,s.source_id) AND r.readable
    JOIN bri.knowledge_version_access v ON (v.tenant_id,v.source_id,v.source_version_id) =
                                           (sv.tenant_id,sv.source_id,sv.source_version_id) AND v.readable
    LEFT JOIN bri.csv_source_evidence e ON (e.tenant_id,e.source_id,e.source_version_id) =
                                            (sv.tenant_id,sv.source_id,sv.source_version_id)
    WHERE j.tenant_id=$1 AND j.state='approved' AND s.source_id=j.proposal_id AND sv.source_version_id=j.proposal_id
      AND bri.csv_has_authority($1,$2,$3,$4,$5,j.scope_node_id,'knowledge:read')
    ORDER BY p.proposed_at,p.proposal_id;
END $$;
REVOKE ALL ON FUNCTION bri.hosted_csv_read_published(text,uuid,uuid,uuid,text) FROM PUBLIC,bri_app,bri_csv_intake,bri_csv_worker,bri_xlsx_submitter,bri_xlsx_worker,bri_xlsx_reviewer,bri_csv_reader,bri_classification_catalogue;
GRANT EXECUTE ON FUNCTION bri.hosted_csv_read_published(text,uuid,uuid,uuid,text) TO bri_csv_reader;





