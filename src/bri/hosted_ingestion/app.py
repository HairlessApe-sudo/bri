"""Hosted-native ingestion assembly, separate from all private fixture factories.

No readers, owner tooling, worker dispatch or original-object endpoints.
Factory is default-off. Runtime environment assembly is in runtime.py.
"""
from contextlib import contextmanager
import re
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from bri.access.policy import Resource, is_authorized
from bri.api.authentication import AuthenticationRejected, AuthenticationUnavailable, SupabaseTokenVerifier
from bri.api.csv_intake import _Authority, _NODE, _MEDIA, _body, _header, _uuid
from bri.api.database import Database, DatabaseUnavailable
from bri.ingestion.csv_intake import MAX_CSV_BYTES
from bri.ingestion.xlsx_strict import MAX_INPUT_BYTES
from bri.api import knowledge_metadata as metadata_api
from bri.api.knowledge_administration import CSV_UPLOAD, XLSX_UPLOAD, UploadAdmission, plausible_csv, plausible_xlsx
from .repository import Commands, check_role

_STATES = {'creating','ready','processing','proposed','failed','approved','rejected'}
_PATHS = ('/v1/sources/csv','/v1/intake/xlsx')
_XLSX_MEDIA = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def create_app(*, enabled=False, identity_scope=None, csv_scope=None, xlsx_scope=None,
               verifier=None, volume=None, xlsx_review_scope=None, catalogue_scope=None,
               governed_csv_reads=False, csv_reader_scope=None):
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None,redirect_slashes=False)
    if enabled is not True:
        return app
    if (any(x is None for x in (identity_scope,csv_scope,xlsx_scope,verifier,volume))
            or type(verifier) is not SupabaseTokenVerifier):
        raise ValueError('Complete native hosted configuration required')
    if governed_csv_reads is True and csv_reader_scope is None:
        raise ValueError('Dedicated CSV reader credentials required')
    csv = Commands(csv_scope,'bri_csv_intake')
    xlsx = Commands(xlsx_scope,'bri_xlsx_submitter')
    xlsx_review=Commands(xlsx_review_scope,'bri_xlsx_reviewer') if xlsx_review_scope is not None else None

    class IdentityDatabase(Database):
        @contextmanager
        def _connect(self):
            with identity_scope() as db, db.transaction():
                db.execute('SET TRANSACTION READ ONLY')
                check_role(db,'bri_app')
                yield db

    registry = IdentityDatabase('','')

    def resolve(identity,node,action):
        principal = registry.resolve_authenticated_principal(identity.auth_user_id,identity.issuer,identity.auth_user_id)
        if (principal is None or principal.platform_superadmin or len(principal.tenant_ids)!=1
                or identity.assurance_level!='aal2' or 'totp' not in identity.assurance_methods):
            raise HTTPException(403,'Current authorized BRI session required')
        tenant = next(iter(principal.tenant_ids))
        role = dict(principal.role_bindings).get(tenant)
        granted = (is_authorized(principal,action,Resource(tenant,node)) if node is not None else
                   any(g.tenant_id==tenant and g.action==action and g.scope_id for g in principal.grants))
        if (role not in ({'user','superuser'} if action=='source:submit' else {'user','superuser','admin'}) or not granted
                or not registry.auth_session_is_active(identity.auth_user_id,identity.session_id)):
            raise HTTPException(403,'Current authorized BRI session required')
        return _Authority(tenant,UUID(principal.subject_id),UUID(identity.session_id),identity.issuer,
                          identity.auth_user_id,principal)

    async def authorize(request,node=None,action='source:submit'):
        values=request.headers.getlist('authorization')
        if len(values)!=1 or not re.fullmatch(r'Bearer [^\s]{1,16384}',values[0]):
            raise HTTPException(401,'Verified bearer identity required')
        try:
            identity=await verifier.verify(values[0][7:])
        except AuthenticationRejected:
            raise HTTPException(401,'Authentication rejected') from None
        except AuthenticationUnavailable:
            raise HTTPException(503,'Authentication unavailable') from None
        return await run_in_threadpool(resolve,identity,node,action)

    @app.middleware('http')
    async def boundary(request,call_next):
        cid=uuid4()
        request.state.correlation=cid
        try:
            raw=request.scope.get('raw_path',b'')
            path=request.scope['path']
            read_surface=governed_csv_reads is True and (path in ('/v1/knowledge','/v1/knowledge/search')
                or re.fullmatch(r'/v1/(?:knowledge|sources)/csv:'+metadata_api.UUID_RE,path) is not None)
            if read_surface:
                from bri.api.csv_intake import _reader_request
                _reader_request(request)
            csv_review=path=='/v1/knowledge/proposals/csv' or path.startswith('/v1/knowledge/proposals/csv/')
            meta_review=re.fullmatch(metadata_api.BASE+r'/(csv|xlsx)/review/'+metadata_api.UUID_RE+r'(/decision)?',path)
            xlsx_governance=path=='/v1/knowledge/proposals/xlsx' or path.startswith('/v1/knowledge/proposals/xlsx/')
            if xlsx_governance:
                from bri.api.xlsx_governance import _guard as xlsx_guard
                request.state.xlsx_params=xlsx_guard(request,reader=False)
            if csv_review:
                from bri.api.csv_review_workspace import _guard as review_guard
                review_guard(request)
            known = (read_surface or csv_review or xlsx_governance or meta_review is not None or any(path==base or (path.startswith(base+'/') and request.method=='GET') for base in _PATHS)
                     or path in (CSV_UPLOAD,XLSX_UPLOAD)
                     or path.startswith(metadata_api.BASE+'/catalogue/selection/')
                     or path==metadata_api.BASE+'/catalogue/admin' or path in (metadata_api.BASE+'/catalogue/admin/seed',metadata_api.BASE+'/catalogue/admin/create'))
            if not known or request.method not in ('GET','POST') or raw!=path.encode('ascii'):
                raise HTTPException(404,'Not Found')
            if (request.scope['query_string'] and not (read_surface or csv_review or xlsx_governance)) or any(
                h in {'cookie','tenant','tenant-id','actor','actor-id','principal','principal-id','role',
                      'session-id','auth-user-id','issuer','content-disposition','content-range','range','trailer'}
                or (h.startswith('x-') and h not in {'x-node-id','x-request-id','x-forwarded-for','x-forwarded-proto','x-forwarded-host'}
                    and not (h=='x-bri-metadata' and path in (CSV_UPLOAD,XLSX_UPLOAD)))
                for h in request.headers):
                raise HTTPException(400,'Authority is server-controlled')
            if 'content-encoding' in request.headers:
                raise HTTPException(415,'Unsupported content encoding')
            transfers=request.headers.getlist('transfer-encoding')
            if transfers and (transfers!=['chunked'] or 'content-length' in request.headers):
                raise HTTPException(400,'Invalid request framing')
            response=await call_next(request)
        except HTTPException as exc:
            response=JSONResponse({'detail':exc.detail},status_code=exc.status_code)
        except psycopg.errors.InsufficientPrivilege:
            response=JSONResponse({'detail':'Intake job not found' if request.method=='GET' else 'Intake denied'},
                                  status_code=404 if request.method=='GET' else 403)
        except (psycopg.errors.UniqueViolation,psycopg.errors.ObjectNotInPrerequisiteState):
            response=JSONResponse({'detail':'Intake conflict'},status_code=409)
        except psycopg.errors.InvalidParameterValue:
            response=JSONResponse({'detail':'Invalid intake request'},status_code=422)
        except Exception:
            response=JSONResponse({'detail':'Intake unavailable'},status_code=503)
        response.headers.update({'Cache-Control':'private, no-store','X-Request-ID':str(cid)})
        return response

    def state(value):
        if not isinstance(value,str) or value not in _STATES:
            raise DatabaseUnavailable('Invalid hosted receipt')
        return value

    def xlsx_receipt(row,job=None):
        if not row or len(row)!=1 or type(row[0]) is not dict:
            raise DatabaseUnavailable('Invalid hosted receipt')
        data=row[0]
        if not {'job_id','state'}<=set(data):
            raise DatabaseUnavailable('Invalid hosted receipt')
        identifier=UUID(data['job_id'])
        if not identifier.int or (job is not None and identifier!=job):
            raise DatabaseUnavailable('Invalid hosted receipt')
        return identifier,state(data['state']),data

    def submit(authority,node,key,body,digest,cid,fmt,metadata=None):
        identity={'tenant':authority.tenant,'uid':authority.uid}
        if fmt=='csv':
            args=(*authority.args,node,key,digest,len(body),cid)
            row=csv.call('csv_submit',args,**identity) if metadata is None else csv.call('csv_submit_metadata_v1',(*args,metadata),**identity)
            if metadata is not None:
                data=row[0] if row else None
                metadata_api._exact_keys(data,('job_id','state','object_key'))
                row=(metadata_api.uuid_exact(data['job_id']),data['state'],metadata_api.uuid_exact(data['object_key']))
            if not row or len(row)!=3 or not isinstance(row[0],UUID) or not isinstance(row[2],UUID):
                raise DatabaseUnavailable('Invalid hosted reservation')
            job,current,object_key=row
            current=state(current)
            if current=='creating':
                volume.csv.install(authority.tenant,str(object_key),body)
                ready=csv.call('csv_mark_ready',(*authority.args,job,cid),**identity)
                current=state(ready[0] if ready else None)
        else:
            args=(authority.tenant,authority.actor,UUID(authority.uid),authority.sid,authority.issuer)
            params=(*args,node,key,len(body),digest,cid)
            row=xlsx.call('xlsx_submit',params,**identity) if metadata is None else xlsx.call('xlsx_submit_metadata_v1',(*params,metadata),**identity)
            job,current,data=xlsx_receipt(row)
            if current=='creating':
                artifact=UUID(data['artifact_key'])
                if not artifact.int:
                    raise DatabaseUnavailable('Invalid hosted reservation')
                volume.xlsx.install(authority.tenant,job,str(artifact),body)
                _,current,_=xlsx_receipt(xlsx.call('xlsx_mark_ready',(*args,job,cid),**identity),job)
        if current=='creating':
            raise DatabaseUnavailable('Hosted readiness unacknowledged')
        return {'id':str(job),'state':current}

    async def upload(request,fmt,classified=False):
        media=_header(request,'content-type',status=415).strip()
        if not (_MEDIA.fullmatch(media) if fmt=='csv' else media.lower()==_XLSX_MEDIA):
            raise HTTPException(415,'Unsupported intake type')
        node=_header(request,'x-node-id')
        if not _NODE.fullmatch(node):
            raise HTTPException(422,'Invalid intake scope')
        key=_uuid(_header(request,'idempotency-key'))
        metadata=metadata_api.upload_metadata(request) if classified else None
        authority=await authorize(request,node)
        body,digest=await metadata_api.upload_body(request,MAX_CSV_BYTES if fmt=='csv' else MAX_INPUT_BYTES)
        if not body:
            raise HTTPException(422,'Empty intake')
        if classified and not (plausible_csv(body) if fmt=='csv' else plausible_xlsx(body)):
            raise HTTPException(415,'Unsupported intake type')
        return await run_in_threadpool(submit,authority,node,key,body,digest,request.state.correlation,fmt,metadata)

    admission={'csv':UploadAdmission(CSV_UPLOAD),'xlsx':UploadAdmission(XLSX_UPLOAD)}

    async def classified_upload(request,fmt):
        slot=admission[fmt].slot
        if not slot.acquire(blocking=False):
            raise HTTPException(503,'Intake unavailable')
        try:
            return await upload(request,fmt,classified=True)
        finally:
            slot.release()

    @app.post(CSV_UPLOAD,status_code=202)
    async def classified_csv(request: Request):
        return await classified_upload(request,'csv')

    @app.post(XLSX_UPLOAD,status_code=202)
    async def classified_xlsx(request: Request):
        return await classified_upload(request,'xlsx')

    @app.get(metadata_api.BASE+'/catalogue/selection/{operation}/{node}')
    async def catalogue(request: Request,operation: str,node: str):
        if operation not in {'csv_submit','xlsx_submit','csv_review','xlsx_review'} or not _NODE.fullmatch(node):
            raise HTTPException(404,'Not Found')
        await _body(request,0)
        authority=await authorize(request,node,'knowledge:review' if operation.endswith('review') else 'source:submit')
        commands=csv if operation.startswith('csv') else xlsx_review if operation=='xlsx_review' else xlsx
        if commands is None:
            raise HTTPException(503,'Hosted review is not configured')
        row=await run_in_threadpool(commands.call,'classification_selection',(*metadata_api.identity_args(authority),node,operation),
                                    tenant=authority.tenant,uid=authority.uid,read_only=True)
        data=row[0] if row else None
        metadata_api._require(type(data) is list)
        for entry in data:
            metadata_api._exact_keys(entry,('category_id','category_label','classification_id','label','description','retired'))
            metadata_api._class_id(entry['category_id']); metadata_api._class_id(entry['classification_id'])
            metadata_api._text(entry['category_label'],160); metadata_api._text(entry['label'],160)
            if entry['description'] is not None:
                metadata_api._text(entry['description'],2048,empty=True)
            metadata_api._require(entry['retired'] is False)
        return metadata_api._bounded(data)

    @app.post(_PATHS[0],status_code=202)
    async def upload_csv(request: Request):
        return await upload(request,'csv')

    @app.post(_PATHS[1],status_code=202)
    async def upload_xlsx(request: Request):
        return await upload(request,'xlsx')

    async def status(request,job_id,fmt):
        job=_uuid(job_id)
        await _body(request,0)
        authority=await authorize(request)
        identity={'tenant':authority.tenant,'uid':authority.uid}
        if fmt=='csv':
            row=await run_in_threadpool(csv.call,'csv_status',(*authority.args,job,request.state.correlation),**identity)
            current=state(row[0] if row else None)
        else:
            args=(authority.tenant,authority.actor,UUID(authority.uid),authority.sid,authority.issuer,job)
            row=await run_in_threadpool(xlsx.call,'xlsx_status',args,**identity)
            _,current,_=xlsx_receipt(row,job)
        return {'id':str(job),'state':current}

    @app.get(_PATHS[0]+'/{job_id}')
    async def status_csv(request: Request,job_id: str):
        return await status(request,job_id,'csv')

    @app.get(_PATHS[1]+'/{job_id}')
    async def status_xlsx(request: Request,job_id: str):
        return await status(request,job_id,'xlsx')

    from .metadata import mount_csv_review,mount_xlsx_review,mount_catalogue_admin
    mount_csv_review(app,authorize,csv)
    if xlsx_review is not None:
        mount_xlsx_review(app,authorize,xlsx_review)
    if catalogue_scope is not None:
        mount_catalogue_admin(app,authorize,Commands(catalogue_scope,'bri_classification_catalogue'))
    if governed_csv_reads is True:
        from .reads import mount_csv_reads
        mount_csv_reads(app,authorize,Commands(csv_reader_scope,'bri_csv_reader'))
    return app
