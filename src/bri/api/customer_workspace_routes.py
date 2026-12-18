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

    @app.get('/v1/platform/customers/{customer}/setup-mode', tags=['identity'])
    async def platform_customer_setup_mode(request: Request, customer: str, authorization: str | None = Header(default=None),
                                           x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        require('BRI_CUSTOMER_ADMINISTRATION')
        if not cw.TENANT.fullmatch(customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        return _reply(await run_in_threadpool(change_call, cw.read_setup_mode, settings.supabase_url, customer_admin_dsn(),
                                              identity, customer))

    @app.put('/v1/platform/customers/{customer}/setup-mode', tags=['identity'])
    async def platform_set_customer_setup_mode(request: Request, customer: str, payload: cw.ModuleChange,
                                               authorization: str | None = Header(default=None),
                                               x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        require('BRI_CUSTOMER_ADMINISTRATION')
        if not cw.TENANT.fullmatch(customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        return _reply(await run_in_threadpool(change_call, cw.set_setup_mode, settings.supabase_url, customer_admin_dsn(),
                                              identity, customer, payload.enabled, request_id(request)))

    # ------------------------------------------------------------ customer suspension (platform)
    @app.get('/v1/platform/customer-service', tags=['identity'])
    async def platform_customer_service_states(request: Request, authorization: str | None = Header(default=None),
                                               x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        require('BRI_CUSTOMER_SUSPENSION')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        return _reply(await run_in_threadpool(change_call, cw.read_service_states, settings.supabase_url, customer_admin_dsn(), identity))

    @app.get('/v1/platform/customers/{customer}/service', tags=['identity'])
    async def platform_customer_service(request: Request, customer: str, authorization: str | None = Header(default=None),
                                        x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        require('BRI_CUSTOMER_SUSPENSION')
        if not cw.TENANT.fullmatch(customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        return _reply(await run_in_threadpool(change_call, cw.read_service_state, settings.supabase_url, customer_admin_dsn(),
                                              identity, customer))

    @app.put('/v1/platform/customers/{customer}/service', tags=['identity'])
    async def platform_set_customer_service(request: Request, customer: str, payload: cw.ServiceChange,
                                            authorization: str | None = Header(default=None),
                                            x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        require('BRI_CUSTOMER_SUSPENSION')
        if not cw.TENANT.fullmatch(customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        return _reply(await run_in_threadpool(change_call, cw.set_service_state, settings.supabase_url, customer_admin_dsn(),
                                              identity, customer, payload.suspended, payload.reason, request_id(request)))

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

    # Every administrative change is a request (202): it changes nothing until a second eligible administrator
    # account approves it on the Approvals page. Only emergency suspension acts immediately.
    def batch_of(request: Request) -> UUID | None:
        value = request.query_params.get('batch')
        if value is None:
            return None
        try:
            return UUID(value)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail='The batch is not valid.') from exc

    def answered(result: dict) -> JSONResponse:
        # 202: waiting (a request or a draft in a batch); 200: applied at once in Organisation Setup Mode.
        return _reply(result, 200 if result.get('status') in ('completed', 'failed') else 202)

    def ask(request: Request, principal: Principal, kind: str, subject: UUID | None, target: str, proposed: dict):
        tenant, identity = administrator(request, principal)
        transport = getattr(request.app.state, 'provider_transport', None)
        return answered(change_call(cw.request_change, settings.supabase_url, customer_admin_dsn(), identity, tenant, kind,
                                    subject, target, proposed, request_id(request), batch_of(request), transport))

    def change_call(fn, *args):
        try:
            return fn(*args)
        except cw.Refused as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message) from exc
        except (cw.Denied, cw.NotFound, cw.Invalid, CustomerConflict, CustomerPreparationDenied) as exc:
            _fail(exc)

    @app.post('/v1/customer-admin/roles', status_code=202, tags=['customer administration'])
    def customer_admin_create_role(request: Request, payload: cw.RoleDefinition, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return answered(change_call(cw.request_role, settings.supabase_url, customer_admin_dsn(), identity, tenant, None, payload,
                                    request_id(request), batch_of(request)))

    @app.put('/v1/customer-admin/roles/{role_id}', status_code=202, tags=['customer administration'])
    def customer_admin_update_role(request: Request, role_id: str, payload: cw.RoleDefinition,
                                   principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return answered(change_call(cw.request_role, settings.supabase_url, customer_admin_dsn(), identity, tenant, role_id, payload,
                                    request_id(request), batch_of(request)))

    @app.delete('/v1/customer-admin/roles/{role_id}', status_code=202, tags=['customer administration'])
    def customer_admin_delete_role(request: Request, role_id: str, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        if not re.fullmatch(r'cr-[a-z0-9][a-z0-9-]{1,40}', role_id):
            raise HTTPException(status_code=404, detail='Not found.')
        return ask(request, principal, 'role.delete', None, role_id, {})

    @app.post('/v1/customer-admin/assignments', status_code=202, tags=['customer administration'])
    def customer_admin_assign(request: Request, payload: cw.RoleAssignment, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        return ask(request, principal, 'role.assign' if payload.assign else 'role.unassign', payload.principal_id,
                   payload.role_id, {'scope_node_id': payload.scope_node_id})

    @app.post('/v1/customer-admin/members', status_code=202, tags=['customer administration'])
    def customer_admin_add_member(request: Request, payload: cw.MemberAccount, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        return ask(request, principal, 'member.add', None, payload.email,
                   {'email': payload.email, 'first_name': payload.first_name, 'last_name': payload.last_name,
                    'method': payload.method})

    @app.post('/v1/customer-admin/members/{principal_id}/suspension', tags=['customer administration'])
    def customer_admin_suspend_member(request: Request, principal_id: UUID, principal: Principal = Depends(current_principal)):
        """Emergency suspension of a user: immediate. (Administrators: /v1/customers/{customer}/administrators/{id}/suspension.)"""
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(change_call(cw.suspend_member, settings.supabase_url, customer_admin_dsn(), identity, tenant,
                                  principal_id, request_id(request)))

    @app.post('/v1/customer-admin/administrators/{principal_id}/suspension', tags=['customer administration'])
    def customer_admin_suspend_administrator(request: Request, principal_id: UUID, principal: Principal = Depends(current_principal)):
        """Emergency suspension of an administrator account (0008): immediate, never blocked by the minimum."""
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        from bri.api.customer_administration import suspend_administrator
        return _reply(change_call(suspend_administrator, settings.supabase_url, customer_admin_dsn(), identity, tenant,
                                  principal_id, request_id(request)))

    @app.post('/v1/customer-admin/people/{principal_id}/restore', status_code=202, tags=['customer administration'])
    def customer_admin_restore(request: Request, principal_id: UUID, payload: cw.PersonKind,
                               principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        return ask(request, principal, 'admin.restore' if payload.administrator else 'member.restore', principal_id,
                   str(principal_id), {})

    @app.post('/v1/customer-admin/people/{principal_id}/administrator', status_code=202, tags=['customer administration'])
    def customer_admin_administrator(request: Request, principal_id: UUID, payload: cw.AdministratorChange,
                                     principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        return ask(request, principal, 'admin.appoint' if payload.appoint else 'admin.remove', principal_id,
                   str(principal_id), {})

    @app.post('/v1/customer-admin/members/{principal_id}/credentials', status_code=202, tags=['customer administration'])
    def customer_admin_member_credentials(request: Request, principal_id: UUID, payload: cw.CredentialsChange,
                                          principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        return ask(request, principal, 'member.credentials', principal_id, str(principal_id), {'method': payload.method})

    # ------------------------------------------------------------ approvals
    def unit_names(request: Request, principal: Principal) -> dict[str, str]:
        with guarded(request, principal, write=False) as session:
            return {n['node_id']: n['name'] for n in cw.read_tree(session)}

    @app.get('/v1/customer-admin/approvals', tags=['customer administration'])
    def customer_admin_approvals(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        units = unit_names(request, principal)
        return _reply(change_call(cw.read_changes, settings.supabase_url, customer_admin_dsn(), identity, tenant, units))

    @app.get('/v1/customer-admin/approvals/summary', tags=['customer administration'])
    def customer_admin_approvals_summary(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply({'awaiting': change_call(cw.count_awaiting, settings.supabase_url, customer_admin_dsn(), identity, tenant)})

    @app.post('/v1/customer-admin/approvals/approve', tags=['customer administration'])
    def customer_admin_approve_selected(request: Request, payload: cw.Selection, principal: Principal = Depends(current_principal)):
        """Approve several requests in one action (dependent changes together or not at all)."""
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        transport = getattr(request.app.state, 'provider_transport', None)
        return _reply(change_call(cw.approve_selected, settings.supabase_url, customer_admin_dsn(), identity, tenant,
                                  payload.request_ids, request_id(request), transport))

    @app.post('/v1/customer-admin/batches', status_code=201, tags=['customer administration'])
    def customer_admin_create_batch(request: Request, payload: cw.BatchTitle, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(change_call(cw.create_batch, settings.supabase_url, customer_admin_dsn(), identity, tenant, payload.title,
                                  request_id(request)), 201)

    @app.post('/v1/customer-admin/batches/{batch_id}/{action}', tags=['customer administration'])
    def customer_admin_batch_action(request: Request, batch_id: UUID, action: str, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        if action not in ('submit', 'withdraw'):
            raise HTTPException(status_code=404, detail='Not found.')
        tenant, identity = administrator(request, principal)
        fn = cw.submit_batch if action == 'submit' else cw.withdraw_batch
        return _reply(change_call(fn, settings.supabase_url, customer_admin_dsn(), identity, tenant, batch_id, request_id(request)))

    @app.get('/v1/customer-admin/setup', tags=['customer administration'])
    def customer_admin_setup(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(change_call(cw.read_customer_setup, settings.supabase_url, customer_admin_dsn(), identity, tenant))

    @app.post('/v1/customer-admin/setup/end', tags=['customer administration'])
    def customer_admin_end_setup(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(change_call(cw.end_customer_setup, settings.supabase_url, customer_admin_dsn(), identity, tenant,
                                  request_id(request)))

    @app.post('/v1/customer-admin/approvals/{change_id}/approve', tags=['customer administration'])
    def customer_admin_approve(request: Request, change_id: UUID, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        transport = getattr(request.app.state, 'provider_transport', None)
        return _reply(change_call(cw.decide_change, settings.supabase_url, customer_admin_dsn(), identity, tenant, change_id,
                                  True, None, request_id(request), transport))

    @app.post('/v1/customer-admin/approvals/{change_id}/reject', tags=['customer administration'])
    def customer_admin_reject(request: Request, change_id: UUID, payload: cw.Rejection,
                              principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(change_call(cw.decide_change, settings.supabase_url, customer_admin_dsn(), identity, tenant, change_id,
                                  False, payload.reason, request_id(request)))

    @app.post('/v1/customer-admin/approvals/{change_id}/withdraw', tags=['customer administration'])
    def customer_admin_withdraw(request: Request, change_id: UUID, principal: Principal = Depends(current_principal)):
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        return _reply(change_call(cw.withdraw_change, settings.supabase_url, customer_admin_dsn(), identity, tenant, change_id,
                                  request_id(request)))

    @app.post('/v1/customer-admin/approvals/{change_id}/onboarding', tags=['customer administration'])
    def customer_admin_approval_onboarding(request: Request, change_id: UUID, principal: Principal = Depends(current_principal)):
        """Setup-link details for the website server's email after an approved account change (once)."""
        require('BRI_CUSTOMER_ADMINISTRATION')
        tenant, identity = administrator(request, principal)
        transport = getattr(request.app.state, 'provider_transport', None)
        return _reply(change_call(cw.deliver_onboarding, settings.supabase_url, customer_admin_dsn(), identity, tenant, change_id,
                                  request_id(request), transport))

    # ------------------------------------------------------------ organisation structure
    @app.get('/v1/customer-admin/structure', tags=['customer administration'])
    def customer_admin_structure(request: Request, principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        administrator(request, principal)
        with guarded(request, principal, write=False) as session:
            return _reply({'nodes': cw.read_tree(session)})

    @app.post('/v1/customer-admin/structure', status_code=202, tags=['customer administration'])
    def customer_admin_create_node(request: Request, payload: cw.NodeChange, principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        tenant, identity = administrator(request, principal)
        return answered(change_call(cw.request_node, settings.supabase_url, customer_admin_dsn(), identity, tenant, None, payload,
                                    request_id(request), None, batch_of(request)))

    @app.put('/v1/customer-admin/structure/{node_id}', status_code=202, tags=['customer administration'])
    def customer_admin_update_node(request: Request, node_id: str, payload: cw.NodeChange,
                                   principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        tenant, identity = administrator(request, principal)
        if not cw.NODE_ID.fullmatch(node_id):
            raise HTTPException(status_code=404, detail='Not found.')
        with guarded(request, principal, write=False) as session:
            node = next((n for n in cw.read_tree(session) if n['node_id'] == node_id), None)
        if node is None:
            raise HTTPException(status_code=404, detail='Not found.')
        root_type = node['node_type'] if node['parent_node_id'] is None else None
        return answered(change_call(cw.request_node, settings.supabase_url, customer_admin_dsn(), identity, tenant, node_id, payload,
                                    request_id(request), root_type, batch_of(request)))

    @app.delete('/v1/customer-admin/structure/{node_id}', status_code=202, tags=['customer administration'])
    def customer_admin_delete_node(request: Request, node_id: str, principal: Principal = Depends(current_principal)):
        require('BRI_ORGANISATION_EDITOR')
        if not cw.NODE_ID.fullmatch(node_id):
            raise HTTPException(status_code=404, detail='Not found.')
        return ask(request, principal, 'structure.delete', None, node_id, {})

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
