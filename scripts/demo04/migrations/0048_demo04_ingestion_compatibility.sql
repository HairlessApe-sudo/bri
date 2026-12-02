-- PROPOSAL ONLY: not in db/migrations and not authorized for hosted execution.
-- Apply first, atomically with its runner-owned checksum ledger INSERT, only
-- after exact baseline backup/restore and Owner approval. Never self-ledger.
LOCK TABLE bri.schema_migrations IN EXCLUSIVE MODE;
DO $preflight$
BEGIN
    IF bri.am7_prefix_matches(true) IS DISTINCT FROM true OR
       (SELECT encode(sha256(convert_to(string_agg(version||':'||checksum,E'\n'
           ORDER BY version COLLATE "C"),'UTF8')),'hex') FROM bri.schema_migrations)
       IS DISTINCT FROM '4b97b7c46977cbf8e0d72ffbe77c5b7381a7dcda0675e35af965577866b82133' THEN
        RAISE EXCEPTION 'DEMO04 requires the exact accepted 0001-0029 plus 0044-0047 baseline';
    END IF;
END $preflight$;

-- Preserve exact installed identity checksums, and permit only an ordered,
-- pinned ingestion prefix so a per-file rollback can be safely resumed.
-- The successor's own checksum is enforced by the external accepted runner;
-- embedding its own hash in this function would be self-referential.
CREATE OR REPLACE FUNCTION bri.am7_prefix_matches(installed boolean) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
WITH expected(version,checksum,lane) AS (VALUES
        ('0001_tenant_foundation','63c6db848986b4dfd1a4c91c6005667b929a9b1d39ad648ea734cb55d3e81a1b',false),
        ('0002_immediate_parent_fk','f57d9b41a21665394e9c79add79ecbdc32d74d4eb556840cb86a149b33e638ca',false),
        ('0003_migration_checksums','43aa87955860e26ad5f47674a8d360137634544bcad79822f66b63bcb9388fe7',false),
        ('0004_knowledge_lifecycle','875b974c592039773d33ce342675a8885aec5e55a29d4ea9ebeda5f53f161faa',false),
        ('0005_source_version_provenance_fk','9111e78f0b0f923ab1aaa7520187894962cf552863a3a56ed183dea5f6b748e9',false),
        ('0006_auth_identity_and_sessions','e2f114c04c1cb6efb6e77081841872504576fd0b641f0478872d6ff79e523ee8',false),
        ('0007_durable_configuration','d207df319a3be708a32ca356ff9431f08175bc1daa066d551caf065b93f6b3a1',false),
        ('0008_security_lifecycle','114e690ba4fb77103ca996cf73eab47c21b7cc4a9c60e120505f92fbb0176246',false),
        ('0009_client_governance','833dc8c1bd01d5d0907493a84fc56e31d0f4d2445b1f14a58a6f5c133bded51c',false),
        ('0010_privileged_approvals','384ae7d2e02b93d486267a2bdb39e97e3234a73a99650d974bc6042916a559d0',false),
        ('0011_provider_security_events','6fa08c3e01c497c015430c895dd1d49d68b754fa238fe7fe8af8eea37f837e07',false),
        ('0012_controlled_reenrollment','73e7449700d256676c45a80a6535d925913413029b7773d98f01fa201d0cbd36',false),
        ('0013_logout_barrier','25fc4fb80d1c51ba0b9bb41e7e2a21984f7731a28a1b38fa149058dbd1e3d763',false),
        ('0014_approval_reconciliation','ea60d24f68f4fa0865bf401013b511b84dd570150462567d75b63289694a875e',false),
        ('0015_boundary_audit','027f89b22e891a9c475cdb6455c0c4de5896c454cc9c4b05e748093981e50def',false),
        ('0016_session_deadline','1545d5317b3182b4c029706d90bec7d60be5f1c4f0ed08c35d7bf8b24d67b1a1',false),
        ('0017_user_directory','06a12daac3fc7e8a59e80c9d6cd9e7bfb550715c0fe7e1184d0b50b8502563f7',false),
        ('0018_user_provisioning','91501d7375eea731e08df75eea3757f546ce41bec90db23b36a01c92fbe8d419',false),
        ('0019_user_lifecycle','20ffe1eff0edb45904f029677a2fc60379d3763a8af1c5c5a757434fb3ec30aa',false),
        ('0020_knowledge_read_authorization','6bf80d2784d6b958726d5b532133cc9981fe15c7bb98186beb86e2e65c999a8a',false),
        ('0021_user_permission_delegation','eab01f0a6cd0a94f464ae48959cda08467b0bc127ac22f7a234a5ac75b65eaf8',false),
        ('0022_user_account_deactivation','b32ac8b4e915ae9c3473afd3e7342b1214158329ff9085a49f0098bcb6b61106',false),
        ('0023_deactivation_active_root_guard','c0084938812485e2c6ca7ffcac266e5a1994f5de6c457d797a9543e69eb76d2e',false),
        ('0024_account_history','4c0689d0285805f9f582f056d6afc93cfccb655e910900be594426d0454fdc5a',false),
        ('0025_account_current_grants','9aa24cd835badc72e28fe4e06d31d47ac01f38f7126503a0d57b5c607db78359',false),
        ('0026_mfa_reset_administration','f0908efec8582f67edee66604cc7297f53e9c0f8fa1acc91d583880d895f4fb3',false),
        ('0027_staged_account_write_acl','b173711402ac8fee0f45652b4d908f74e16bfad5072a324e61d2f2eaea752f1a',false),
        ('0028_atomic_mfa_reset_administration','bbec6f8637df74603368ed8e033f7003b4fbf9070614e55dadc3c1360ca682da',false),
        ('0029_directory_overview','7b7bee8b70a9979dc37aed224131fad94efc856b512e4f8deb19658c0c124b0a',false),
        ('0044_account_bootstrap','dbd19b717307bd9d178c9293d63dc651c8abd872bcad8cb2b975af14b663ca7a',false),
        ('0045_am7_admin_lifecycle','70a883c537b474bc1ab03ecca55311dcbf0ce15d071107c6f7ed5325c902df6a',false),
        ('0046_account_mfa_reset','9cd3303c6c90a8895c71fabbf611aadbad82cae1cc3a9d2cda530b2d77e3645a',false),
        ('0047_platform_workspace_status','275abadfabe166edc004b6ad0acb85a3715ebac1bbde390eee5f375c87c4e1de',false),
        ('0030_governed_csv_intake','085b9b3bd292de106f3be0ee342272f9fff926f849363b3e6cd80afcc85af9bc',true),
        ('0031_csv_review_workspace','3dfc77849771325283cc0c1d1cc993bfea076febdca3c3418b796d33a05eabf2',true),
        ('0032_csv_reporting_reader','7dc35c068f8ff5f94ba6b6e76b3ed0266f1e209b5bd8a8e2ec08a0630ff58322',true),
        ('0033_protected_xlsx_lifecycle','58f8ede393f62e50a326836815d20827b17b3c26b2edf25248176ce6a10a65b3',true),
        ('0034_protected_xlsx_governance','45ca06aa2dfb6e97b9c2eee6b0922551c61125636a85fbcee65cb6b6a68a47d9',true),
        ('0035_protected_unified_knowledge_search','02e2a08406fa67b05b90373457021d5d858a5420d349b7728a65a4c1773164b4',true),
        ('0036_protected_knowledge_search_scopes','f844922b60fcef9edbd32dd3c04da1759b202e5a2f0f9f731b0d83ce3fe2e3ef',true),
        ('0037_knowledge_classification_catalogue','67ab8dcf7b0de2fc9af23bb8f4470191c907aebbdd801bb5f6d50b3e5031564d',true),
        ('0038_knowledge_metadata_validation','b954ba1bc18cbc7debf476bafc6a8d0a6d93fbbfab543fd853892e24220b3047',true),
        ('0039_knowledge_metadata_corrections','24f8ce0034e9f22b45fa98dfc54ecdab65b30ea2e693675fab51d5dff362e4f1',true),
        ('0040_knowledge_metadata_revision_consistency','8e0e9825038efaafddb5fa4408fb991cc8f8b572b23280f4251a7c69d5eb37d1',true)
), actual AS (
    SELECT version,checksum FROM bri.schema_migrations
), applied_lane AS (
    SELECT a.version FROM actual a JOIN expected e USING(version) WHERE e.lane
)
SELECT CASE WHEN installed THEN
    (SELECT count(*) FROM actual)=34+(SELECT count(*) FROM applied_lane)
    AND (SELECT count(*) FROM actual a JOIN expected e USING(version)
         WHERE NOT e.lane AND a.checksum=e.checksum)=33
    AND (SELECT count(*) FROM actual WHERE version='0048_demo04_ingestion_compatibility'
         AND checksum COLLATE "C" ~ '^[0-9a-f]{64}$')=1
    AND NOT EXISTS (SELECT FROM actual a LEFT JOIN expected e USING(version)
        WHERE a.version<>'0048_demo04_ingestion_compatibility'
          AND (e.version IS NULL OR a.checksum IS DISTINCT FROM e.checksum))
    AND ARRAY(SELECT version FROM applied_lane ORDER BY version COLLATE "C") =
        ARRAY(SELECT version FROM expected WHERE lane ORDER BY version COLLATE "C"
              LIMIT (SELECT count(*) FROM applied_lane))
ELSE
    (SELECT count(*) FROM actual)=29
    AND (SELECT count(*) FROM actual a JOIN expected e USING(version)
         WHERE e.version COLLATE "C"<'0030' AND a.checksum=e.checksum)=29
END
$$;
-- CREATE OR REPLACE preserves the accepted function ACL; no grant, role,
-- seed, permission or hosted-processing enablement is introduced here.
