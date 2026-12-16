"""HTTP routes for Release 4 (see customer_workspace.py). Every customer route acts on the caller's single,
server-resolved organisation; no organisation identifier is accepted from the client. Each area has its own
switch and stays absent (404) until its database package is installed and the switch is set to 'qualified':
  BRI_CUSTOMER_MODULES        platform module settings and their enforcement
  BRI_CUSTOMER_ADMINISTRATION users, roles, assignments, onboarding, administrative history
  BRI_ORGANISATION_EDITOR     organisation structure editing
  BRI_KNOWLEDGE_LIBRARY       knowledge library and governance (also requires the customer's 'knowledge' module)
"""
from __future__ import annotations

import re
from collections.abc import Callable
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from bri.access.policy import Principal
from bri.api import customer_workspace as cw
from bri.api.customer_administration import CustomerConflict, CustomerPreparationDenied
from bri.api.database import DatabaseUnavailable

NO_STORE = {'Cache-Control': 'no-store'}


def _reply(content, status: int = 200) -> JSONResponse:
    return JSONResponse(content=content, status_code=status, headers=NO_STORE)


def _fail(exc: Exception):
    if isinstance(exc, (cw.Denied, CustomerPreparationDenied)):
        raise HTTPException(status_code=403, detail='You do not have permission for this action.') from exc
    if isinstance(exc, cw.NotFound):
        raise HTTPException(status_code=404, detail='Not found.') from exc
    if isinstance(exc, CustomerConflict):
        raise HTTPException(status_code=409, detail='This action is not possible in the current state.') from exc
    if isinstance(exc, cw.Invalid):
        raise HTTPException(status_code=422, detail=exc.message) from exc
    raise exc


def register(app: FastAPI, *, current_principal: Callable, verify_remote_identity: Callable, database, settings,
             customer_admin_dsn: Callable[[], str]) -> None:

    def require(flag: str) -> None:
        if not cw.flag(flag):
            raise HTTPException(status_code=404, detail='Not enabled')

    def tenant_of(principal: Principal) -> str:
        if len(principal.tenant_ids) != 1 or principal.platform_superadmin:
            raise HTTPException(status_code=403, detail='A customer workspace is required.')
        return next(iter(principal.tenant_ids))

    def identity_of(request: Request):
        identity = getattr(request.state, 'authenticated_identity', None)
        if identity is None or settings.auth_mode != 'supabase':
            raise HTTPException(status_code=403, detail='A verified sign-in is required.')
        return identity

    def guarded(request: Request, principal: Principal, write: bool):
        identity = identity_of(request)
        context = database.protected_tenant_write_context if write else database.protected_tenant_context
        return context(tenant_of(principal), auth_user_id=identity.auth_user_id, session_id=identity.session_id,
                       principal_id=principal.subject_id, issuer=identity.issuer)

    def administrator(request: Request, principal: Principal) -> tuple[str, object]:
        tenant = tenant_of(principal)
        if not cw.is_customer_administrator(principal, tenant):
            raise HTTPException(status_code=403, detail='Organisation administrators only.')
        return tenant, identity_of(request)

    def request_id(request: Request) -> UUID:
        return UUID(str(request.state.request_id))

    def admin_call(fn, *args):
        try:
            return fn(*args)
        except (cw.Denied, cw.NotFound, cw.Invalid, CustomerConflict, CustomerPreparationDenied) as exc:
            _fail(exc)

    # ------------------------------------------------------------ platform: customer modules
    @app.get('/v1/platform/customers/{customer}/modules', tags=['identity'])
    async def platform_customer_modules(request: Request, customer: str, authorization: str | None = Header(default=None),
                                        x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        require('BRI_CUSTOMER_MODULES')
        if not cw.TENANT.fullmatch(customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        rows = await run_in_threadpool(admin_call, cw.read_customer_modules, settings.supabase_url, customer_admin_dsn(),
                                       identity, customer)
        return _reply({'modules': rows})

    @app.put('/v1/platform/customers/{customer}/modules/{module}', tags=['identity'])
    async def platform_set_customer_module(request: Request, customer: str, module: str, payload: cw.ModuleChange,
                                           authorization: str | None = Header(default=None),
                                           x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        require('BRI_CUSTOMER_MODULES')
        if not cw.TENANT.fullmatch(customer) or module not in cw.MODULES:
            raise HTTPException(status_code=404, detail='Not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        row = await run_in_threadpool(admin_call, cw.set_customer_module, settings.supabase_url, customer_admin_dsn(),
                                      identity, customer, module, payload.enabled, request_id(request))
        return _reply(row)

    # ------------------------------------------------------------ customer administration
    @app.get('/v1/customer-admin/people', tags=['customer administration'])
    def customer_admin_people(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(admin_call(cw.read_people, settings.supabase_url, customer_admin_dsn(), identity, tenant))

    @app.get('/v1/customer-admin/audit', tags=['customer administration'])
    def customer_admin_audit(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply({'events': admin_call(cw.read_admin_audit, settings.supabase_url, customer_admin_dsn(), identity, tenant)})

    @app.post('/v1/customer-admin/roles', status_code=201, tags=['customer administration'])
    def customer_admin_create_role(request: Request, payload: cw.RoleDefinition, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(admin_call(cw.save_role, settings.supabase_url, customer_admin_dsn(), identity, tenant, None, payload,
                                 request_id(request)), 201)

    @app.put('/v1/customer-admin/roles/{role_id}', tags=['customer administration'])
    def customer_admin_update_role(request: Request, role_id: str, payload: cw.RoleDefinition,
                                   principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(admin_call(cw.save_role, settings.supabase_url, customer_admin_dsn(), identity, tenant, role_id, payload,
                                 request_id(request)))

    @app.delete('/v1/customer-admin/roles/{role_id}', status_code=204, tags=['customer administration'])
    def customer_admin_delete_role(request: Request, role_id: str, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        if not re.fullmatch(r'cr-[a-z0-9][a-z0-9-]{1,40}', role_id):
            raise HTTPException(status_code=404, detail='Not found.')
        admin_call(cw.delete_role, settings.supabase_url, customer_admin_dsn(), identity, tenant, role_id, request_id(request))
        return Response(status_code=204, headers=NO_STORE)

    @app.post('/v1/customer-admin/assignments', tags=['customer administration'])
    def customer_admin_assign(request: Request, payload: cw.RoleAssignment, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(admin_call(cw.assign_role, settings.supabase_url, customer_admin_dsn(), identity, tenant, payload,
                                 request_id(request)))

    @app.post('/v1/customer-admin/members', status_code=201, tags=['customer administration'])
    def customer_admin_add_member(request: Request, payload: cw.MemberAccount, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        transport = getattr(request.app.state, 'provider_transport', None)
        try:
            return _reply(admin_call(cw.add_member, settings.supabase_url, customer_admin_dsn(), identity, tenant, payload,
                                     request_id(request), transport), 201)
        except Exception as exc:  # provider refusals become a plain unavailable answer; nothing is half-reported
            from bri.api.customer_onboarding import OnboardingUnavailable, ProviderRefused
            if isinstance(exc, (OnboardingUnavailable, ProviderRefused)):
                raise HTTPException(status_code=503, detail='Account creation is not available right now.') from exc
            raise

    @app.post('/v1/customer-admin/members/{principal_id}/status', tags=['customer administration'])
    def customer_admin_member_status(request: Request, principal_id: UUID, payload: cw.MemberStatus,
                                     principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(admin_call(cw.set_member_status, settings.supabase_url, customer_admin_dsn(), identity, tenant,
                                 principal_id, payload, request_id(request)))

    @app.post('/v1/customer-admin/members/{principal_id}/onboarding', tags=['customer administration'])
    def customer_admin_member_onboarding(request: Request, principal_id: UUID, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        transport = getattr(request.app.state, 'provider_transport', None)
        return _reply(admin_call(cw.member_onboarding, settings.supabase_url, customer_admin_dsn(), identity, tenant,
                                 principal_id, request_id(request), transport))

    @app.post('/v1/customer-admin/members/{principal_id}/temporary-password', tags=['customer administration'])
    def customer_admin_member_password(request: Request, principal_id: UUID, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        transport = getattr(request.app.state, 'provider_transport', None)
        return _reply(admin_call(cw.member_temporary_password, settings.supabase_url, customer_admin_dsn(), identity, tenant,
                                 principal_id, request_id(request), transport))

    # ------------------------------------------------------------ organisation structure
    @app.get('/v1/customer-admin/structure', tags=['customer administration'])
    def customer_admin_structure(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        administrator(request, principal)
        with guarded(request, principal, write=False) as session:
            return _reply({'nodes': cw.read_tree(session)})

    @app.post('/v1/customer-admin/structure', status_code=201, tags=['customer administration'])
    def customer_admin_create_node(request: Request, payload: cw.NodeChange, principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        administrator(request, principal)
        with guarded(request, principal, write=True) as session:
            return _reply(admin_call(cw.create_node, session, payload), 201)

    @app.put('/v1/customer-admin/structure/{node_id}', tags=['customer administration'])
    def customer_admin_update_node(request: Request, node_id: str, payload: cw.NodeChange,
                                   principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        administrator(request, principal)
        with guarded(request, principal, write=True) as session:
            return _reply(admin_call(cw.update_node, session, node_id, payload))

    @app.delete('/v1/customer-admin/structure/{node_id}', status_code=204, tags=['customer administration'])
    def customer_admin_delete_node(request: Request, node_id: str, principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        administrator(request, principal)
        with guarded(request, principal, write=True) as session:
            admin_call(cw.delete_node, session, node_id)
        return Response(status_code=204, headers=NO_STORE)

    # ------------------------------------------------------------ knowledge library
    def library(request: Request, principal: Principal, write: bool):
        require('BRI_KNOWLEDGE_LIBRARY')
        return guarded(request, principal, write)

    def open_library(session, principal: Principal) -> cw.Library:
        if 'knowledge' not in cw.enabled_modules(session):
            raise HTTPException(status_code=404, detail='The knowledge library is not enabled for your organisation.')
        try:
            return cw.Library(session, principal)
        except cw.Denied as exc:
            raise HTTPException(status_code=403, detail='You do not have permission for this action.') from exc

    @app.get('/v1/library', tags=['knowledge library'])
    def library_list(request: Request, principal: Principal = Depends(current_principal),
                     q: str | None = Query(default=None, max_length=200), category: str | None = Query(default=None, max_length=20),
                     scope: str | None = Query(default=None, max_length=128), status: str | None = Query(default=None, max_length=20)):
        with library(request, principal, write=False) as session:
            lib = open_library(session, principal)
            return _reply({'records': lib.list(q, category, scope, status), 'units': lib.tree,
                           'permissions': {action: sorted(lib.covered(action)) for action in
                                           ('knowledge:read', 'knowledge:propose', 'knowledge:review', 'knowledge:publish')}})

    @app.post('/v1/library', status_code=201, tags=['knowledge library'])
    def library_create(request: Request, payload: cw.LibraryDraft, principal: Principal = Depends(current_principal)):
        with library(request, principal, write=True) as session:
            return _reply(admin_call(open_library(session, principal).create, payload), 201)

    @app.post('/v1/library/upload', status_code=201, tags=['knowledge library'])
    def library_upload(request: Request, payload: cw.LibraryUpload, principal: Principal = Depends(current_principal)):
        with library(request, principal, write=True) as session:
            return _reply(admin_call(open_library(session, principal).upload, payload), 201)

    @app.get('/v1/library/{record_id}', tags=['knowledge library'])
    def library_detail(request: Request, record_id: str, principal: Principal = Depends(current_principal)):
        with library(request, principal, write=False) as session:
            return _reply(admin_call(open_library(session, principal).detail, record_id))

    @app.put('/v1/library/{record_id}', tags=['knowledge library'])
    def library_edit(request: Request, record_id: str, payload: cw.LibraryDraft, principal: Principal = Depends(current_principal)):
        with library(request, principal, write=True) as session:
            return _reply(admin_call(open_library(session, principal).edit, record_id, payload))

    @app.post('/v1/library/{record_id}/{action}', tags=['knowledge library'])
    def library_action(request: Request, record_id: str, action: str, payload: cw.LibraryDecision | None = None,
                       principal: Principal = Depends(current_principal)):
        if action not in ('submit', 'approve', 'reject', 'publish', 'withdraw', 'archive', 'restore'):
            raise HTTPException(status_code=404, detail='Not found.')
        with library(request, principal, write=True) as session:
            return _reply(admin_call(open_library(session, principal).transition, record_id, action, payload))
