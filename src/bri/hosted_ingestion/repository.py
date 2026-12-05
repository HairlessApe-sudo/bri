"""Restricted hosted SQL commands; never call private fixture RPCs directly."""
from psycopg import sql
from bri.api.database import DatabaseUnavailable

_ROLES = {
    'bri_csv_intake': {'csv_submit':9,'csv_mark_ready':6,'csv_status':6,'csv_submit_metadata_v1':10,'classification_selection':7,'csv_review_queue':8,'csv_review_detail':7,'csv_review_metadata_detail_v1':7,'csv_review_metadata_v1':9},
    'bri_xlsx_submitter': {'xlsx_submit':10,'xlsx_mark_ready':7,'xlsx_status':6,'classification_selection':7,'xlsx_submit_metadata_v1':11},
    'bri_classification_catalogue': {'classification_admin_list':7,'classification_catalogue_seed':5,'classification_catalogue_create':9},
    'bri_csv_reader': {'csv_read_published':5},
    'bri_csv_worker': {'next_job':1,'csv_claim':2,'csv_complete':7,'csv_fail':5},
    'bri_xlsx_worker': {'next_job':1,'xlsx_claim':2,'xlsx_complete':10,'xlsx_fail':4},
    'bri_xlsx_reviewer': {'classification_selection':7,'xlsx_review_queue':7,'xlsx_review_detail':6,'xlsx_review_metadata_detail_v1':6,'xlsx_review_metadata_v1':10},
}
ROLE_CHECK = """SELECT EXISTS (
 SELECT FROM pg_catalog.pg_roles r WHERE r.rolname=current_user AND r.rolname=session_user
 AND r.rolname=%s AND r.rolcanlogin AND NOT (r.rolsuper OR r.rolinherit OR r.rolbypassrls
 OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication)
 AND NOT EXISTS (SELECT FROM pg_catalog.pg_shdepend d
   WHERE d.refclassid='pg_catalog.pg_authid'::regclass AND d.refobjid=r.oid AND d.deptype='o')
 AND NOT EXISTS (SELECT FROM pg_catalog.pg_auth_members m
   WHERE (m.member=r.oid OR m.roleid=r.oid) AND NOT coalesce((
     m.roleid=r.oid AND m.member=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname='postgres')
     AND m.grantor=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname='supabase_admin')
     AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option),false))
)"""


def check_role(db, role):
    if db.execute(ROLE_CHECK, (role,)).fetchone() != (True,):
        raise DatabaseUnavailable('Restricted hosted database role required')
    if role != 'bri_app' and db.execute("""SELECT EXISTS (
        SELECT FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='bri' AND p.proname ~ '^(csv|xlsx|km|classification_catalogue)_'
          AND has_function_privilege(current_user,p.oid,'EXECUTE'))""").fetchone() != (False,):
        raise DatabaseUnavailable('Private fixture execution must remain unavailable')


class Commands:
    def __init__(self, scope, role):
        if role not in _ROLES:
            raise ValueError('Unsupported hosted command role')
        self.scope, self.role = scope, role

    def call(self, operation, args, *, tenant=None, uid=None, read_only=False, many=False):
        if operation not in _ROLES[self.role] or len(args) != _ROLES[self.role][operation]:
            raise ValueError('Unsupported hosted operation')
        if many and (self.role!='bri_csv_reader' or operation!='csv_read_published' or not read_only):
            raise ValueError('Unsupported hosted row projection')
        # Only fixed catalogue identifiers; payload values are always parameters.
        query = sql.SQL('SELECT * FROM bri.{}({})').format(
            sql.Identifier('hosted_' + operation), sql.SQL(',').join(sql.Placeholder() for _ in args))
        with self.scope() as db, db.transaction():
            db.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED, READ ONLY' if read_only else
                       'SET TRANSACTION ISOLATION LEVEL READ COMMITTED, READ WRITE')
            check_role(db, self.role)
            db.execute("SET LOCAL statement_timeout='5000ms'" if read_only else "SET LOCAL statement_timeout='10000ms'")
            db.execute("SET LOCAL lock_timeout='3000ms'")
            if tenant is not None or uid is not None:
                if not tenant or not uid:
                    raise ValueError('Complete verified identity required')
                db.execute("SELECT set_config('bri.tenant_id',%s,true),set_config('bri.auth_user_id',%s,true)", (tenant, uid))
            cursor=db.execute(query,args)
            row=cursor.fetchmany(1001) if many else cursor.fetchone()
        # Exit transaction before returning any result: commit can still fail.
        if many and len(row)>1000:
            raise DatabaseUnavailable('Hosted CSV read exceeds row budget')
        return row
