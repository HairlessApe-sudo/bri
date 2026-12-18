"""FastAPI application with explicitly local synthetic authentication."""
from __future__ import annotations

import hashlib
import json
import ipaddress
import logging
import hmac
import os
from functools import partial
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, ContextManager, Iterator, Literal, Protocol, cast
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from uuid import UUID
from bri.api.customer_administration import (CustomerConflict, CustomerCreation, CustomerPreparationDenied,
    InitialAdminPreparation, RecoveryAdministrator, RecoveryNotRequired, activate_customer, confirm_administrator,
    create_customer, prepare_initial_admins, prepare_recovery_administrator, suspend_administrator)
from pydantic import BaseModel, ConfigDict, Field

from bri.access.policy import Principal, Resource, is_authorized
from bri.api.catalog import (
    OrganizationNode,
    OrganizationRelationship,
    SyntheticCatalog,
    SyntheticOrganization,
    load_catalog,
)
from bri.api.authentication import (
    MfaRejected,
    AuthenticationRejected,
    AuthenticationUnavailable,
    AuthenticatedIdentity,
    SupabaseTokenVerifier,
    has_recent_mfa,
)
from bri.api.configuration import (
    ConfigurationServicesFactory,
    build_postgres_configuration_services,
    TrustedRequestContext,
    build_trusted_request_context,
    create_configuration_router,
)
from bri.api.account_current_grants import create_account_current_grants_router
from bri.api.account_history import create_account_history_router
from bri.api.approval_routes import create_approval_router
from bri.api.boundary_audit import audit_denial, mark
from bri.api.database import Database, DatabaseUnavailable, ProtectedAccessDenied, TenantSession
from bri.api.user_deactivation import create_user_deactivation_router
from bri.api.user_delegation import create_user_delegation_router
from bri.api.user_directory import create_user_directory_router
from bri.api.user_lifecycle import create_user_lifecycle_router
from bri.api.user_provisioning import create_user_provisioning_router
from bri.knowledge.query import EvidenceCitation, KnowledgeItem, answer_question


_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_REQUEST_LOG = logging.getLogger("bri.api.request")
# Durations only: no identifiers, tokens or tenant names.
_TIMING_LOG = logging.getLogger("bri.api.timing")


@dataclass(frozen=True, slots=True)
class ApiSettings:
    environment: str = ""
    dev_auth_enabled: bool = False
    auth_mode: str = ""
    supabase_url: str = field(default="", repr=False)
    supabase_publishable_key: str = field(default="", repr=False)
    database_url: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        mode = self.auth_mode.strip().lower()
        environment = self.environment.strip().lower()
        if not mode:
            mode = "synthetic" if self.dev_auth_enabled and environment == "development" else "disabled"
            object.__setattr__(self, "auth_mode", mode)
        if mode not in {"disabled", "synthetic", "supabase"}:
            raise ValueError("BRI_AUTH_MODE must be disabled, synthetic, or supabase")
        if self.dev_auth_enabled != (mode == "synthetic"):
            raise ValueError("synthetic auth mode and BRI_DEV_AUTH_ENABLED must agree")
        if mode == "synthetic" and environment != "development":
            raise ValueError("synthetic authentication can only be enabled in development")
        if mode == "supabase" and environment != "hosted-development":
            raise ValueError("Supabase authentication is hosted-development only until a production project is approved")
        object.__setattr__(self, "auth_mode", mode)

    @classmethod
    def from_environment(cls) -> ApiSettings:
        environment = os.environ.get("BRI_ENVIRONMENT", "").strip().lower()
        if environment == "development":
            load_dotenv(_PROJECT_ROOT / ".env.local", override=False)
        return cls(
            environment=os.environ.get("BRI_ENVIRONMENT", ""),
            dev_auth_enabled=os.environ.get("BRI_DEV_AUTH_ENABLED", "").strip().lower() == "true",
            auth_mode=os.environ.get("BRI_AUTH_MODE", ""),
            supabase_url=os.environ.get("SUPABASE_URL", ""),
            supabase_publishable_key=os.environ.get("SUPABASE_PUBLISHABLE_KEY", ""),
            database_url=os.environ.get("DATABASE_URL", ""),
        )


@dataclass(frozen=True, slots=True)
class RecoveryOperation:
    issuer: str
    auth_user_id: str
    session_id: str
    operation_id: str


class RecoveryBinding(Protocol):
    """Private integration seam; there is deliberately no runtime implementation.

    Before allowing self-service, an authenticated provider event source and a
    trusted way to bind its eventual password-change event to this exact
    operation must exist. Pinning must not itself mutate provider credentials.
    A browser callback or matching user/timestamp is not a binding.
    """
    def pin(self, operation: RecoveryOperation) -> RecoveryOperation: ...


class DatabaseProtocol(Protocol):
    def record_boundary_denial(self, action: str, phase: str, outcome: str, correlation: str,
                               verified_user: str | None, verified_issuer: str | None) -> None: ...

    def healthcheck(self) -> None: ...

    def resolve_authenticated_principal(
        self,
        auth_user_id: str,
        issuer: str,
        subject: str,
    ) -> Principal | None: ...

    def auth_session_is_active(self, auth_user_id: str, session_id: str) -> bool: ...

    def read_noordlicht_status(self, auth_user_id: str, session_id: str, issuer: str,
                               principal_id: str) -> tuple[str, str] | None: ...

    def protected_tenant_context(self, tenant_id: str, *, auth_user_id: str, session_id: str,
                                 principal_id: str, issuer: str) -> ContextManager[TenantSession]: ...

    def invalidate_for_password_recovery(self, auth_user_id: str, session_id: str, *, correlation_id: str,
                                         recovery_authenticated_at: int | None) -> bool: ...

    def start_auth_session(
        self,
        auth_user_id: str,
        issuer: str,
        subject: str,
        session_id: str,
        *, correlation_id: str, primary_authenticated_at: int | None, totp_authenticated_at: int | None,
    ) -> datetime | None: ...

    def revoke_auth_session(self, auth_user_id: str, session_id: str, *, correlation_id: str) -> bool: ...

    def tenant_context(self, tenant_id: str) -> ContextManager[TenantSession]: ...

    def write_tenant_context(self, tenant_id: str) -> ContextManager[TenantSession]: ...

    def configuration_context(
        self,
        tenant_id: str,
        *,
        auth_user_id: str | None,
        synthetic_principal_id: str | None,
        read_only: bool,
    ) -> ContextManager[TenantSession]: ...


@dataclass(frozen=True, slots=True)
class _HostedConfigurationScope:
    """Bind each repository transaction to the session in the verified request."""
    database: DatabaseProtocol
    context: TrustedRequestContext
    issuer: str

    def configuration_context(self, tenant_id: str, *, auth_user_id: str | None,
                              synthetic_principal_id: str | None, read_only: bool) -> ContextManager[TenantSession]:
        ctx = self.context
        if (not read_only or synthetic_principal_id is not None or ctx.identity_source != "supabase"
                or tenant_id != ctx.tenant_id or not auth_user_id or auth_user_id != ctx.auth_user_id
                or not ctx.session_id):
            raise ProtectedAccessDenied("invalid configuration scope")
        return self.database.protected_tenant_context(
            tenant_id, auth_user_id=auth_user_id, session_id=ctx.session_id,
            principal_id=ctx.principal.subject_id, issuer=self.issuer,
        )


class OrganizationNodeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_id: str
    node_type: str
    display_name: str
    parent_node_id: str | None


class OrganizationRelationshipResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relationship_id: str
    from_node_id: str
    to_node_id: str
    relationship_type: str
    grants_access: bool


class OrganizationStructureResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: list[OrganizationNodeResponse]
    relationships: list[OrganizationRelationshipResponse]


class PublishedCsvProvenance(BaseModel):
    original_sha256: str | None = Field(default=None, exclude_if=lambda value: value is None)
    csv_first_line: int | None = Field(default=None, exclude_if=lambda value: value is None)
    csv_last_line: int | None = Field(default=None, exclude_if=lambda value: value is None)


class KnowledgeRecordResponse(PublishedCsvProvenance):
    model_config = ConfigDict(extra="forbid")
    record_id: str
    title: str
    scope_id: str
    validation_state: str
    source_id: str
    source_version_id: str
    source_version: str
    extraction_id: str
    content_sha256: str
    extractor_name: str
    extractor_version: str
    source_location: str
    content: str


class SourceReferenceResponse(PublishedCsvProvenance):
    model_config = ConfigDict(extra="forbid")
    record_id: str
    title: str
    source_id: str
    source_version_id: str
    source_version: str
    extraction_id: str
    content_sha256: str
    extractor_name: str
    extractor_version: str
    source_location: str


class CitationResponse(PublishedCsvProvenance):
    model_config = ConfigDict(extra="forbid")
    record_id: str
    title: str
    source_id: str
    source_version_id: str
    source_version: str
    extraction_id: str
    content_sha256: str
    extractor_name: str
    extractor_version: str
    source_location: str
    excerpt: str


class KnowledgeSearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    answer: str | None
    citations: list[CitationResponse]


class ProposedKnowledgeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    scope_id: str
    source_id: str
    source_version_id: str
    source_version: str
    extraction_id: str
    content_sha256: str
    extractor_name: str
    extractor_version: str
    source_location: str
    title: str
    content: str
    proposed_by: str
    proposed_at: datetime
    status: Literal["proposed"] = "proposed"


class CreateProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extraction_id: str = Field(min_length=1, max_length=200)


class ValidationDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=1000)


class ValidationDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    decision_id: str
    decision: Literal["approved", "rejected"]
    reviewer_id: str
    decided_at: datetime


def _record_response(item: KnowledgeItem) -> KnowledgeRecordResponse:
    return KnowledgeRecordResponse(
        record_id=item.record_id,
        title=item.title,
        scope_id=item.scope_id,
        validation_state=item.validation_state,
        source_id=item.source_id,
        source_version_id=item.source_version_id,
        source_version=item.source_version,
        extraction_id=item.extraction_id,
        content_sha256=item.content_sha256,
        extractor_name=item.extractor_name,
        extractor_version=item.extractor_version,
        source_location=item.source_location,
        content=item.content,
        original_sha256=item.original_sha256,
        csv_first_line=item.csv_first_line,
        csv_last_line=item.csv_last_line,
    )


def _source_response(item: KnowledgeItem) -> SourceReferenceResponse:
    return SourceReferenceResponse(
        record_id=item.record_id,
        title=item.title,
        source_id=item.source_id,
        source_version_id=item.source_version_id,
        source_version=item.source_version,
        extraction_id=item.extraction_id,
        content_sha256=item.content_sha256,
        extractor_name=item.extractor_name,
        extractor_version=item.extractor_version,
        source_location=item.source_location,
        original_sha256=item.original_sha256,
        csv_first_line=item.csv_first_line,
        csv_last_line=item.csv_last_line,
    )


def _citation_response(citation: EvidenceCitation) -> CitationResponse:
    return CitationResponse(
        record_id=citation.record_id,
        title=citation.title,
        source_id=citation.source_id,
        source_version_id=citation.source_version_id,
        source_version=citation.source_version,
        extraction_id=citation.extraction_id,
        content_sha256=citation.content_sha256,
        extractor_name=citation.extractor_name,
        extractor_version=citation.extractor_version,
        source_location=citation.source_location,
        excerpt=citation.excerpt,
        original_sha256=citation.original_sha256,
        csv_first_line=citation.csv_first_line,
        csv_last_line=citation.csv_last_line,
    )


def _connection(session: TenantSession) -> Any:
    if session.connection is None:
        raise DatabaseUnavailable("persistent knowledge storage is unavailable")
    return cast(Any, session.connection)


_PROPOSAL_SELECT = """
SELECT p.proposal_id, p.tenant_id, p.scope_node_id, p.proposed_by, p.proposed_at,
       s.title, s.source_id, sv.source_version_id, sv.version_label,
       x.extraction_id, x.content, x.content_sha256, x.extractor_name,
       x.extractor_version, x.source_location
FROM bri.knowledge_proposals p
JOIN bri.source_extractions x
  ON x.tenant_id=p.tenant_id AND x.extraction_id=p.extraction_id
 AND x.scope_node_id=p.scope_node_id
JOIN bri.source_records s
  ON s.tenant_id=x.tenant_id AND s.source_id=x.source_id
JOIN bri.source_versions sv
  ON sv.tenant_id=x.tenant_id AND sv.source_id=x.source_id
 AND sv.source_version_id=x.source_version_id
"""


def _verified_content(row: tuple[Any, ...]) -> str:
    content = row[10]
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    if digest != row[11]:
        raise DatabaseUnavailable("stored source content failed integrity verification")
    return content


def _knowledge_item(row: tuple[Any, ...], *, governed_csv: bool = False) -> KnowledgeItem:
    content = _verified_content(row)
    original_digest, first_line, last_line = row[15:18] if governed_csv else (None, None, None)
    if governed_csv and None in (original_digest, first_line, last_line):
        raise DatabaseUnavailable("stored CSV evidence failed integrity verification")
    return KnowledgeItem(
        record_id=row[0],
        tenant_id=row[1],
        scope_id=row[2],
        validation_state="approved",
        title=row[5],
        source_version=row[8],
        source_location=row[14],
        content=content,
        source_id=row[6],
        source_version_id=row[7],
        extraction_id=row[9],
        content_sha256=row[11],
        extractor_name=row[12],
        extractor_version=row[13],
        original_sha256=original_digest,
        csv_first_line=first_line,
        csv_last_line=last_line,
    )


def _proposal_response(row: tuple[Any, ...]) -> ProposedKnowledgeResponse:
    _verified_content(row)
    return ProposedKnowledgeResponse(
        proposal_id=row[0],
        scope_id=row[2],
        proposed_by=row[3],
        proposed_at=row[4],
        title=row[5],
        source_id=row[6],
        source_version_id=row[7],
        source_version=row[8],
        extraction_id=row[9],
        content=row[10],
        content_sha256=row[11],
        extractor_name=row[12],
        extractor_version=row[13],
        source_location=row[14],
    )


def _authorized_scopes(principal: Principal, action: str) -> tuple[str, ...]:
    tenant_ids = principal.tenant_ids
    return tuple(sorted({
        grant.scope_id
        for grant in principal.grants
        if grant.tenant_id in tenant_ids and grant.action == action
    }))


def read_authorized_knowledge(session: TenantSession, principal: Principal) -> tuple[KnowledgeItem, ...]:
    """Load current evidence for a server-verified read transaction.

    Search, exports and AI consumers must hydrate from this boundary, never
    from index excerpts or cached authorization. Missing policy means deny.
    """
    tenant_id = session.tenant_id
    if not tenant_id or principal.tenant_ids != frozenset({tenant_id}):
        return ()
    scopes = _authorized_scopes(principal, "knowledge:read")
    if not scopes:
        return ()
    rows = _connection(session).execute(
        _PROPOSAL_SELECT
        + " JOIN bri.validated_knowledge v "
        "ON v.tenant_id=p.tenant_id AND v.proposal_id=p.proposal_id "
        "JOIN bri.knowledge_record_access kr "
        "ON kr.tenant_id=s.tenant_id AND kr.source_id=s.source_id AND kr.readable IS TRUE "
        "JOIN bri.knowledge_version_access kv "
        "ON kv.tenant_id=sv.tenant_id AND kv.source_id=sv.source_id "
        "AND kv.source_version_id=sv.source_version_id AND kv.readable IS TRUE "
        "WHERE p.tenant_id=%s AND p.scope_node_id = ANY(%s) "
        "ORDER BY p.proposed_at, p.proposal_id",
        (tenant_id, list(scopes)),
    ).fetchall()
    return tuple(
        _knowledge_item(row) for row in rows
        if is_authorized(principal, "knowledge:read", Resource(row[1], row[2]))
    )


def _is_loopback(request: Request) -> bool:
    if request.client is None:
        return False
    try:
        return ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def _has_action(principal: Principal, action: str) -> bool:
    return any(
        grant.action == action and grant.tenant_id in principal.tenant_ids
        for grant in principal.grants
    )


def _organization_for_tenant(
    session: TenantSession,
    tenant_id: str,
    fallback: SyntheticOrganization | None,
) -> SyntheticOrganization | None:
    if session.tenant_id != tenant_id:
        raise DatabaseUnavailable("tenant session does not match the authenticated identity")
    if session.connection is None:
        return fallback

    connection = cast(Any, session.connection)
    tenant = connection.execute(
        "SELECT tenant_id, display_name, sector FROM bri.tenants WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchone()
    if tenant is None:
        return fallback
    if tenant[0] != tenant_id:
        raise DatabaseUnavailable("RLS returned an unexpected tenant")
    nodes = tuple(
        OrganizationNode(
            node_id=row[0],
            node_type=row[1],
            display_name=row[2],
            parent_node_id=row[3],
        )
        for row in connection.execute(
            "SELECT node_id, node_type, display_name, parent_node_id "
            "FROM bri.org_nodes WHERE tenant_id=%s ORDER BY node_id",
            (tenant_id,),
        ).fetchall()
    )
    relationships = tuple(
        OrganizationRelationship(
            relationship_id=row[0],
            from_node_id=row[1],
            to_node_id=row[2],
            relationship_type=row[3],
            grants_access=row[4],
        )
        for row in connection.execute(
            "SELECT relationship_id, from_node_id, to_node_id, relationship_type, grants_access "
            "FROM bri.org_relationships WHERE tenant_id=%s ORDER BY relationship_id",
            (tenant_id,),
        ).fetchall()
    )
    return SyntheticOrganization(tenant[0], tenant[1], tenant[2], nodes, relationships)


def create_app(
    *,
    settings: ApiSettings | None = None,
    database: DatabaseProtocol | None = None,
    catalog: SyntheticCatalog | None = None,
    token_verifier: Any | None = None,
    configuration_services_factory: ConfigurationServicesFactory | None = None,
    recovery_binding: RecoveryBinding | None = None,
) -> FastAPI:
    active_settings = settings or ApiSettings.from_environment()
    if recovery_binding is not None and (
        active_settings.auth_mode != "supabase" or database is None or token_verifier is None
    ):
        raise ValueError("Recovery binding requires explicitly isolated database and verifier")
    active_database = database or Database(
        supabase_url=active_settings.supabase_url,
        database_url=active_settings.database_url,
    )
    active_token_verifier = token_verifier
    if active_settings.auth_mode == "supabase" and active_token_verifier is None:
        active_token_verifier = SupabaseTokenVerifier(
            active_settings.supabase_url,
            active_settings.supabase_publishable_key,
        )
    active_catalog = catalog or (
        load_catalog() if active_settings.auth_mode == "synthetic" else SyntheticCatalog({}, {})
    )

    if active_settings.auth_mode == "supabase":
        api_title = "BRI Hosted Development API"
        api_description = "Supabase-authenticated API with BRI-managed tenant and resource authorization."
    elif active_settings.auth_mode == "synthetic":
        api_title = "BRI Development API"
        api_description = (
            "Development-only API using synthetic identities and PostgreSQL-backed knowledge. "
            "Synthetic identity selection is local-only and is not production authentication."
        )
    else:
        api_title = "BRI API — authentication disabled"
        api_description = "Authentication is disabled; protected routes are unavailable."

    app = FastAPI(
        title=api_title,
        version="0.1.0",
        description=api_description,
        openapi_tags=[
            {"name": "health", "description": "Restricted-role database readiness."},
            {"name": "organizations", "description": "Read only exact-scope organizational structures."},
            {"name": "knowledge", "description": "Approved synthetic knowledge and source references."},
            {"name": "configuration", "description": "Tenant-scoped prompt and Privacy Shield configuration."},
        ],
    )
    app.state.settings = active_settings
    app.state.database = active_database
    app.state.catalog = active_catalog
    app.state.token_verifier = active_token_verifier

    @app.middleware("http")
    async def safe_request_observability(request: Request, call_next):
        request_id = str(uuid4())
        request.state.request_id = request_id
        path = request.url.path
        path_parts = path.rstrip("/").split("/")
        private_account_read = (
            len(path_parts) == 5 and path_parts[1:3] == ["v1", "users"]
            and path_parts[4] in {"history", "grants"}
        )
        log_method = request.method if request.method in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"} else "OTHER"
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            _REQUEST_LOG.error(
                "request_failed request_id=%s method=%s error_type=%s duration_ms=%.1f",
                request_id,
                log_method,
                type(exc).__name__,
                elapsed_ms,
            )
            if not private_account_read and (
                active_settings.auth_mode != "supabase" or not getattr(request.state, "audit_action", None)
            ):
                raise
            response = JSONResponse({"detail": "Security service unavailable"}, status_code=503)
        if active_settings.auth_mode == "supabase":
            response = await audit_denial(request, response, active_database)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        if private_account_read or path in {"/v1/me/workspace", "/v1/me/workspaces"}:
            response.headers["Cache-Control"] = "no-store"
        if path == "/v1/knowledge" or path.startswith(("/v1/knowledge/", "/v1/sources/")):
            response.headers["Cache-Control"] = "private, no-store"
        _REQUEST_LOG.info(
            "request_completed request_id=%s method=%s status=%s duration_ms=%.1f",
            request_id,
            log_method,
            response.status_code,
            elapsed_ms,
        )
        return response

    # Hosted edge gate: the API answers only the BRI web server (shared secret
    # header), except liveness/readiness for the platform health check. Fails
    # closed at startup in the hosted environment if the secret is absent.
    edge_token = os.environ.get("BRI_API_EDGE_TOKEN", "")
    if (os.environ.get("BRI_ENVIRONMENT") == "hosted-development" and active_settings.auth_mode == "supabase"
            and len(edge_token) < 32):
        raise RuntimeError("BRI_API_EDGE_TOKEN (>= 32 characters) is required in the hosted environment")

    @app.middleware("http")
    async def edge_gate(request: Request, call_next):
        if edge_token and request.url.path not in {"/live", "/ready"}:
            supplied = request.headers.get("x-bri-edge-token", "")
            if not hmac.compare_digest(supplied.encode(), edge_token.encode()):
                return JSONResponse({"detail": "Not Found"}, status_code=404, headers={"Cache-Control": "no-store"})
        return await call_next(request)

    @app.exception_handler(DatabaseUnavailable)
    async def database_unavailable_handler(request: Request, exc: DatabaseUnavailable) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": "unavailable"},
        )

    def auth_outcome(reason: str) -> dict[str, str]:
        return {"X-BRI-Auth-Outcome": reason}

    async def verify_remote_identity(
        request: Request,
        authorization: str | None,
        x_dev_identity: str | None,
        *, typed: bool = False, account_setup: bool = False,
    ) -> AuthenticatedIdentity:
        request.state.audit_phase = "authentication"
        if active_settings.auth_mode != "supabase":
            raise HTTPException(status_code=404, detail="Remote authentication is not enabled")
        if x_dev_identity is not None:
            raise HTTPException(status_code=400, detail="Development identity headers are not accepted by hosted APIs")
        if "x-tenant-id" in request.headers or "x-bri-tenant-context" in request.headers or "tenant_id" in request.query_params:
            raise HTTPException(status_code=400, detail="Tenant selection is server-controlled")
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="A valid Supabase access token is required")
        access_token = authorization.removeprefix("Bearer ")
        if not access_token or " " in access_token:
            raise HTTPException(status_code=401, detail="A valid Supabase access token is required")
        if active_token_verifier is None:
            raise HTTPException(status_code=503, detail="Authentication is not configured")
        try:
            setup_verify = getattr(active_token_verifier, 'verify_account_setup', None) if account_setup else None
            identity: AuthenticatedIdentity = await (setup_verify or active_token_verifier.verify)(access_token)
        except MfaRejected as exc:
            request.state.audit_phase = "mfa"
            raise HTTPException(status_code=401, detail="Authentication was rejected",
                                headers=auth_outcome("mfa-required") if typed else None) from exc
        except AuthenticationRejected as exc:
            raise HTTPException(status_code=401, detail="Authentication was rejected") from exc
        except AuthenticationUnavailable as exc:
            raise HTTPException(status_code=503, detail="Authentication service is unavailable",
                                headers=auth_outcome("auth-unavailable") if typed else None) from exc
        request.state.authenticated_identity = identity
        request.state.audit_phase = "membership"
        return identity

    async def current_principal(
        request: Request,
        x_dev_identity: str | None = Header(
            default=None,
            alias="X-Dev-Identity",
            description="Synthetic fixture identity; local development only.",
        ),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> Principal:
        mark(request, "authenticate", "input")
        if "x-tenant-id" in request.headers or "x-bri-tenant-context" in request.headers or "tenant_id" in request.query_params:
            raise HTTPException(status_code=400, detail="Tenant selection is server-controlled")
        if request.method in {"GET", "HEAD"} and await request.body():
            raise HTTPException(status_code=400, detail="Request bodies are not accepted on read endpoints")

        if active_settings.auth_mode == "synthetic":
            if authorization is not None:
                raise HTTPException(status_code=400, detail="Bearer authentication is disabled in local synthetic mode")
            if not _is_loopback(request):
                raise HTTPException(status_code=403, detail="Development identities are restricted to loopback clients")
            if not x_dev_identity:
                raise HTTPException(status_code=401, detail="A synthetic development identity is required")
            principal = active_catalog.principals.get(x_dev_identity)
            if principal is None:
                raise HTTPException(status_code=401, detail="Unknown synthetic development identity")
            return principal

        if active_settings.auth_mode != "supabase":
            raise HTTPException(status_code=503, detail="Authentication is not configured")
        identity = await verify_remote_identity(request, authorization, x_dev_identity)
        # Synchronous database checks run off the event loop so one slow
        # connection does not stall every concurrent request on the worker.
        principal = await run_in_threadpool(
            active_database.resolve_authenticated_principal,
            identity.auth_user_id,
            identity.issuer,
            identity.auth_user_id,
        )
        if principal is None:
            raise HTTPException(status_code=403, detail="No active BRI identity mapping exists")
        request.state.audit_phase = "session"
        if not await run_in_threadpool(active_database.auth_session_is_active, identity.auth_user_id, identity.session_id):
            raise HTTPException(status_code=401, detail="BRI session is inactive or expired")
        request.state.audit_action = None  # Later resource errors are not authentication failures.
        return principal

    @app.exception_handler(ProtectedAccessDenied)
    async def protected_access_denied(request: Request, exc: ProtectedAccessDenied) -> JSONResponse:
        mark(request, "authenticate", "authority")
        return JSONResponse(status_code=403, content={"detail": "Client access is not authorized"})

    def tenant_session(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> Iterator[TenantSession]:
        if len(principal.tenant_ids) != 1:
            raise HTTPException(
                status_code=403,
                detail="A server-resolved tenant context is required for this identity",
            )
        tenant_id = next(iter(principal.tenant_ids))
        if active_settings.auth_mode == "supabase":
            identity: AuthenticatedIdentity = request.state.authenticated_identity
            scope = active_database.protected_tenant_context(
                tenant_id, auth_user_id=identity.auth_user_id, session_id=identity.session_id,
                principal_id=principal.subject_id, issuer=identity.issuer,
            )
        else:
            scope = active_database.tenant_context(tenant_id)
        with scope as session:
            yield session

    def tenant_write_session(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> Iterator[TenantSession]:
        if active_settings.auth_mode == "supabase":
            raise HTTPException(status_code=403, detail="Remote development API is read-only")
        if len(principal.tenant_ids) != 1:
            raise HTTPException(status_code=403, detail="Synthetic identity must map to exactly one tenant")
        tenant_id = next(iter(principal.tenant_ids))
        try:
            with request.app.state.database.write_tenant_context(tenant_id) as session:
                yield session
        except DatabaseUnavailable:
            raise

    def require_permission(principal: Principal, action: str) -> None:
        if not _has_action(principal, action):
            raise HTTPException(status_code=403, detail="Required permission is missing")

    @app.post("/v1/auth/session", status_code=201, tags=["identity"], summary="Start an eight-hour BRI session after Supabase TOTP verification")
    async def start_auth_session(
        request: Request,
        authorization: str | None = Header(default=None, alias="Authorization"),
        x_dev_identity: str | None = Header(default=None, alias="X-Dev-Identity"),
    ) -> dict[str, str]:
        mark(request, "session_start", "input")
        if await request.body():
            raise HTTPException(status_code=400, detail="Session requests do not accept a body")
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        if getattr(identity, "password_change_required", False):
            # Mandatory password replacement: a temporary password set by BRI never opens a BRI session, even after
            # the authenticator is set up. Only the account setup flow (own password) is available to this account.
            raise HTTPException(status_code=403, detail="Choose your own password before using BRI",
                                headers=auth_outcome("password-change-required"))
        principal = active_database.resolve_authenticated_principal(
            identity.auth_user_id,
            identity.issuer,
            identity.auth_user_id,
        )
        if principal is None or (not principal.platform_superadmin and not principal.tenant_ids):
            if (principal is not None and os.environ.get("BRI_CUSTOMER_SUSPENSION") == "qualified"
                    and hasattr(active_database, "own_organisations_suspended")
                    and active_database.own_organisations_suspended(identity.auth_user_id)):
                raise HTTPException(status_code=403, detail="Your organisation's access to BRI is suspended",
                                    headers=auth_outcome("organisation-suspended"))
            raise HTTPException(status_code=403, detail="No active BRI access assignment exists",
                                headers=auth_outcome("account-ineligible"))
        request.state.audit_phase = "session"
        expires_at = active_database.start_auth_session(
            identity.auth_user_id,
            identity.issuer,
            identity.auth_user_id,
            identity.session_id,
            correlation_id=request.state.request_id,
            primary_authenticated_at=identity.primary_authenticated_at,
            totp_authenticated_at=identity.totp_authenticated_at,
        )
        if expires_at is None:
            # The database can refuse for several reasons (including a retired
            # SID or stale authentication). The result does not identify which.
            raise HTTPException(status_code=403, detail="BRI session cannot be started for this identity")
        return {"status": "active", "expires_at": expires_at.isoformat()}

    @app.post("/v1/auth/recovery/invalidate", status_code=204, tags=["identity"],
              summary="Invalidate the verified caller's BRI sessions before password recovery")
    async def invalidate_for_recovery(
        request: Request,
        authorization: str | None = Header(default=None, alias="Authorization"),
        x_dev_identity: str | None = Header(default=None, alias="X-Dev-Identity"),
    ) -> Response:
        mark(request, "recovery", "input")
        if request.query_params or await request.body():
            raise HTTPException(status_code=400, detail="Recovery does not accept target or session parameters")
        if active_settings.auth_mode == "synthetic":
            raise HTTPException(status_code=503, detail="Password recovery is unavailable")
        identity = await verify_remote_identity(request, authorization, x_dev_identity)
        request.state.audit_phase = "mfa"
        if not has_recent_mfa(identity):
            raise HTTPException(status_code=403, detail="A recent verified TOTP challenge is required")
        request.state.audit_phase = "membership"
        principal = active_database.resolve_authenticated_principal(
            identity.auth_user_id, identity.issuer, identity.auth_user_id,
        )
        if principal is None or not principal.tenant_ids:
            raise HTTPException(status_code=403, detail="Recovery is unavailable for this identity")
        request.state.audit_phase = "operation"
        if recovery_binding is None:
            raise HTTPException(status_code=503, detail="Password recovery is unavailable")
        operation = RecoveryOperation(identity.issuer, identity.auth_user_id, identity.session_id, request.state.request_id)
        try:
            bound = recovery_binding.pin(operation)
        except Exception:  # noqa: BLE001 -- Any binding failure must deny recovery without exposing details.
            raise HTTPException(status_code=503, detail="Password recovery is unavailable") from None
        if type(bound) is not RecoveryOperation or bound != operation:
            raise HTTPException(status_code=503, detail="Password recovery is unavailable")
        if not active_database.invalidate_for_password_recovery(
            identity.auth_user_id, identity.session_id, correlation_id=request.state.request_id,
            recovery_authenticated_at=identity.recovery_authenticated_at,
        ):
            raise HTTPException(status_code=403, detail="Recovery session cannot be used")
        return Response(status_code=204)

    @app.delete("/v1/auth/session", status_code=204, tags=["identity"], summary="Revoke the current BRI session")
    async def end_auth_session(
        request: Request,
        authorization: str | None = Header(default=None, alias="Authorization"),
        x_dev_identity: str | None = Header(default=None, alias="X-Dev-Identity"),
    ) -> Response:
        mark(request, "session_end", "input")
        if await request.body():
            raise HTTPException(status_code=400, detail="Session requests do not accept a body")
        identity = await verify_remote_identity(request, authorization, x_dev_identity)
        principal = active_database.resolve_authenticated_principal(
            identity.auth_user_id,
            identity.issuer,
            identity.auth_user_id,
        )
        if principal is None:
            raise HTTPException(status_code=403, detail="No active BRI identity mapping exists")
        request.state.audit_phase = "session"
        if not active_database.revoke_auth_session(identity.auth_user_id, identity.session_id, correlation_id=request.state.request_id):
            raise HTTPException(status_code=403, detail="Session revocation was not confirmed")
        return Response(status_code=204)

    def platform_status_after_customer_creation(identity, principal) -> tuple[str, str] | None:
        """Release 1: the AM7 aggregate refuses any platform administrator holding a tenant membership, but
        0006 customer creation gives the creator a 'platform_superadmin' membership in the new customer. For
        exactly that shape, confirm platform authority database-side through the qualified 0005 directory
        function (same identity, session, issuer, superadmin and pending-credential checks, run as the
        restricted customer administration login) and derive the same Noordlicht summary from it. Any other
        membership type, a disabled directory or a denial keeps the original refusal."""
        dsn = os.environ.get('BRI_CUSTOMER_ADMIN_DATABASE_URL')
        if not principal.platform_superadmin or os.environ.get('BRI_CUSTOMER_DIRECTORY') != 'qualified' or not dsn:
            return None
        if not principal.role_bindings or any(kind != 'platform_superadmin' for _, kind in principal.role_bindings):
            return None
        from bri.api.customer_directory import read_platform_customers
        try:
            rows = read_platform_customers(active_settings.supabase_url, dsn, identity, 'tenant-synth-noordlicht')
        except CustomerPreparationDenied:
            return None
        if not rows:
            return ('not-activated', 'unavailable')
        row = rows[0]
        return ('activated' if row['activated'] else 'not-activated',
                'meets-floor' if row['eligible_administrators'] >= row['required_administrators'] else 'below-floor')

    def _organisation_name(scope: Any) -> str | None:
        connection = getattr(scope, "connection", None)
        if connection is None:
            return None
        try:
            row = connection.execute("SELECT display_name FROM bri.tenants WHERE tenant_id=%s", (scope.tenant_id,)).fetchone()
        except Exception:  # noqa: BLE001 -- the name is presentation only; the context stays valid without it
            return None
        name = row[0] if row else None
        return name if isinstance(name, str) and 0 < len(name) <= 160 and name.isprintable() else None

    async def _workspace_response(
        request: Request,
        navigation: bool = False,
        authorization: str | None = Header(default=None, alias="Authorization"),
        x_dev_identity: str | None = Header(default=None, alias="X-Dev-Identity"),
    ) -> dict[str, Any]:
        mark(request, "authenticate", "input")
        if request.query_params or await request.body():
            raise HTTPException(status_code=400, detail="Workspace does not accept selection parameters")
        started = time.perf_counter()
        timing: dict[str, int] = {}
        def lap(name: str) -> None:
            timing[name] = round((time.perf_counter() - started) * 1000) - sum(timing.values())
        stage = "verify_ms"
        try:
            identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
            lap("verify_ms"); stage = "principal_ms"
            principal = await run_in_threadpool(active_database.resolve_authenticated_principal,
                                                identity.auth_user_id, identity.issuer, identity.auth_user_id)
            lap("principal_ms"); stage = "session_ms"
            if principal is None:
                raise HTTPException(status_code=403, detail="No active BRI identity mapping exists",
                                    headers=auth_outcome("account-ineligible"))
            request.state.audit_phase = "session"
            session_active = await run_in_threadpool(active_database.auth_session_is_active, identity.auth_user_id, identity.session_id)
            lap("session_ms"); stage = "authority_ms"
            if not session_active:
                raise HTTPException(status_code=401, detail="BRI session is inactive or expired",
                                    headers=auth_outcome("session-inactive"))
            def context_response(base: dict[str, Any]) -> dict[str, Any]:
                if not navigation:
                    return base
                customers = []
                for tenant in sorted(principal.tenant_ids):
                    # Platform authority never makes a customer scope usable.
                    if principal.platform_superadmin:
                        try:
                            with active_database.protected_tenant_context(tenant, auth_user_id=identity.auth_user_id,
                                    session_id=identity.session_id, principal_id=principal.subject_id, issuer=identity.issuer):
                                pass
                        except ProtectedAccessDenied:
                            continue
                    customers.append({"tenant_id": tenant,
                        "administrator": dict(principal.role_bindings).get(tenant) == "admin",
                        "permissions": sorted({g.action for g in principal.grants if g.tenant_id == tenant})})
                return {**base, "authorization": {"platform_administrator": principal.platform_superadmin,
                                                  "customers": customers}}
            def authority() -> dict[str, Any]:
                request.state.audit_phase = "authority"
                if principal.platform_superadmin:
                    status = active_database.read_noordlicht_status(
                        identity.auth_user_id, identity.session_id, identity.issuer, principal.subject_id,
                    )
                    if status is None:
                        status = platform_status_after_customer_creation(identity, principal)
                    if status is None:
                        raise HTTPException(status_code=403, detail="Platform access could not be confirmed")
                    activation, eligibility = status
                    return context_response({"workspace": "platform", "noordlicht": {"activation": activation, "eligibility": eligibility}})
                if len(principal.tenant_ids) == 1:
                    try:
                        with active_database.protected_tenant_context(
                            next(iter(principal.tenant_ids)), auth_user_id=identity.auth_user_id,
                            session_id=identity.session_id, principal_id=principal.subject_id, issuer=identity.issuer,
                        ) as scope:
                            base: dict[str, Any] = {"workspace": "customer"}
                            if navigation:
                                # Release 3: the organisation's own name, read inside its guarded context (RLS).
                                name = _organisation_name(scope)
                                if name:
                                    base["organisation"] = {"name": name}
                                # Release 4: the optional modules BRS has enabled for this organisation.
                                if os.environ.get("BRI_CUSTOMER_MODULES") == "qualified":
                                    from bri.api.customer_workspace import enabled_modules
                                    base["modules"] = enabled_modules(scope)
                            return context_response(base)
                    except ProtectedAccessDenied:
                        pass
                raise HTTPException(status_code=403, detail="No usable client context could be confirmed",
                                    headers=auth_outcome("no-tenant-access"))
            return await run_in_threadpool(authority)
        finally:
            lap(stage)
            _TIMING_LOG.info("[BRI_API_TIMING] %s", json.dumps({"route": "workspaces" if navigation else "workspace", **timing,
                "total_ms": round((time.perf_counter() - started) * 1000)}, separators=(",", ":")))

    @app.get("/v1/me/workspace", tags=["identity"], summary="Resolve the signed-in caller's ordinary workspace")
    async def my_workspace(request: Request,
            authorization: str | None = Header(default=None, alias="Authorization"),
            x_dev_identity: str | None = Header(default=None, alias="X-Dev-Identity")) -> dict[str, Any]:
        return await _workspace_response(request, authorization=authorization, x_dev_identity=x_dev_identity)

    @app.get("/v1/me/workspaces", tags=["identity"], summary="Current caller's permission-driven workspace context; UI metadata, not operation authority")
    async def my_workspaces(request: Request,
            authorization: str | None = Header(default=None, alias="Authorization"),
            x_dev_identity: str | None = Header(default=None, alias="X-Dev-Identity")) -> dict[str, Any]:
        return await _workspace_response(request, navigation=True, authorization=authorization, x_dev_identity=x_dev_identity)

    async def customer_directory_response(request, authorization, x_dev_identity, customer=None):
        from bri.api.customer_directory import read_platform_customers
        dsn = os.environ.get('BRI_CUSTOMER_ADMIN_DATABASE_URL')
        if os.environ.get('BRI_CUSTOMER_DIRECTORY') != 'qualified' or not dsn:
            raise HTTPException(status_code=404, detail='Customer directory is not enabled')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            rows = await run_in_threadpool(read_platform_customers, active_settings.supabase_url, dsn, identity, customer)
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Customer directory denied') from exc
        if customer is not None and not rows:
            raise HTTPException(status_code=404, detail='Customer not found')
        if os.environ.get('BRI_PLATFORM_INSIGHT') == 'qualified':
            # 0009: organisation type, creation date and administrators prepared. Optional fields;
            # if the read is unavailable the directory is still served without them.
            from bri.api.platform_insight import read_profiles
            try:
                profiles = await run_in_threadpool(read_profiles, active_settings.supabase_url, dsn, identity, customer)
            except (CustomerPreparationDenied, DatabaseUnavailable):
                profiles = {}
            rows = [{**row, **profiles.get(row['tenant_id'], {})} for row in rows]
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content=rows if customer is None else rows[0])

    async def platform_insight_response(request, authorization, x_dev_identity, reader, customer, **options):
        from bri.api.platform_insight import InvalidInsightRequest
        dsn = os.environ.get('BRI_CUSTOMER_ADMIN_DATABASE_URL')
        if os.environ.get('BRI_PLATFORM_INSIGHT') != 'qualified' or not dsn:
            raise HTTPException(status_code=404, detail='Platform customer insight is not enabled')
        if not re.fullmatch(r'tenant-[a-z0-9](?:[a-z0-9-]{1,50}[a-z0-9])', customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            result = await run_in_threadpool(reader, active_settings.supabase_url, dsn, identity, customer, **options)
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Platform customer insight denied') from exc
        except InvalidInsightRequest as exc:
            raise HTTPException(status_code=422, detail='Invalid request') from exc
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content=result)

    @app.get('/v1/platform/customers/{customer}/structure', tags=['identity'])
    async def platform_customer_structure(request: Request, customer: str, authorization: str | None = Header(default=None),
                                          x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        from bri.api.platform_insight import read_structure
        return await platform_insight_response(request, authorization, x_dev_identity, read_structure, customer)

    @app.get('/v1/platform/customers/{customer}/audit', tags=['identity'])
    async def platform_customer_audit(request: Request, customer: str, event_type: str | None = Query(default=None, alias='type', max_length=64),
                                      before: str | None = Query(default=None, max_length=40), before_id: str | None = Query(default=None, max_length=36),
                                      limit: int = Query(default=25, ge=1, le=100), authorization: str | None = Header(default=None),
                                      x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        from bri.api.platform_insight import read_audit
        return await platform_insight_response(request, authorization, x_dev_identity, read_audit, customer,
                                               event_type=event_type, before=before, before_id=before_id, limit=limit)

    @app.get('/v1/platform/audit', tags=['identity'])
    async def platform_audit_history(request: Request, customer: str | None = Query(default=None, max_length=64),
                                     administrator: str | None = Query(default=None, max_length=36),
                                     event_type: str | None = Query(default=None, alias='type', max_length=64),
                                     outcome: str | None = Query(default=None, max_length=16),
                                     since: str | None = Query(default=None, alias='from', max_length=40),
                                     until: str | None = Query(default=None, alias='to', max_length=40),
                                     before: str | None = Query(default=None, max_length=40),
                                     before_id: str | None = Query(default=None, max_length=36),
                                     limit: int = Query(default=25, ge=1, le=100), authorization: str | None = Header(default=None),
                                     x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        from bri.api.platform_insight import InvalidInsightRequest, read_platform_audit
        dsn = os.environ.get('BRI_CUSTOMER_ADMIN_DATABASE_URL')
        if os.environ.get('BRI_PLATFORM_AUDIT') != 'qualified' or not dsn:
            raise HTTPException(status_code=404, detail='Platform audit history is not enabled')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            result = await run_in_threadpool(partial(read_platform_audit, customer=customer, administrator=administrator,
                                                     event_type=event_type, outcome=outcome, since=since, until=until,
                                                     before=before, before_id=before_id, limit=limit),
                                             active_settings.supabase_url, dsn, identity)
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Platform audit history denied') from exc
        except InvalidInsightRequest as exc:
            raise HTTPException(status_code=422, detail='Invalid request') from exc
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content=result)

    @app.get('/v1/platform/customers', tags=['identity'])
    async def platform_customer_directory(request: Request, authorization: str | None = Header(default=None),
                                        x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        return await customer_directory_response(request, authorization, x_dev_identity)

    @app.get('/v1/platform/customers/{customer}', tags=['identity'])
    async def platform_customer_detail(request: Request, customer: str, authorization: str | None = Header(default=None),
                                     x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')):
        return await customer_directory_response(request, authorization, x_dev_identity, customer)

    @app.post('/v1/platform/customers/{customer}/initial-administrators', status_code=201, tags=['identity'])
    async def prepare_customer_administrators(
        request: Request, customer: str, payload: InitialAdminPreparation,
        authorization: str | None = Header(default=None),
        x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity'),
    ) -> JSONResponse:
        dsn = os.environ.get('BRI_CUSTOMER_ADMIN_DATABASE_URL')
        if not dsn:
            raise HTTPException(status_code=404, detail='Customer administration is not enabled')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            principals = await run_in_threadpool(prepare_initial_admins, active_settings.supabase_url,
                dsn, identity, customer, payload, UUID(str(request.state.request_id)))
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Customer administrator preparation denied') from exc
        return JSONResponse(status_code=201, headers={'Cache-Control': 'no-store'},
                            content={'status': 'pending', 'principal_ids': [str(p) for p in principals]})

    def lifecycle_dsn() -> str:
        dsn = os.environ.get('BRI_CUSTOMER_ADMIN_DATABASE_URL')
        if os.environ.get('BRI_CUSTOMER_LIFECYCLE') != 'qualified' or not dsn:
            raise HTTPException(status_code=404, detail='Customer lifecycle is not enabled')
        return dsn

    # --- Release 2: administrator account provisioning (src/bri/api/customer_onboarding.py, 0011) ---
    def onboarding_dsn() -> str:
        from bri.api.customer_onboarding import onboarding_enabled
        dsn = lifecycle_dsn()
        if not onboarding_enabled():
            raise HTTPException(status_code=404, detail='Customer administrator provisioning is not enabled')
        return dsn

    def onboarding_errors(exc: Exception) -> HTTPException:
        from bri.api.customer_onboarding import OnboardingUnavailable, ProviderRefused
        if isinstance(exc, CustomerPreparationDenied):
            return HTTPException(status_code=403, detail='Customer administrator preparation denied')
        if isinstance(exc, CustomerConflict):
            return HTTPException(status_code=409, detail='An account is already assigned or not in a state that allows this')
        if isinstance(exc, OnboardingUnavailable):
            return HTTPException(status_code=404, detail='This account setup method is not enabled')
        if isinstance(exc, ProviderRefused):
            return HTTPException(status_code=502, detail='The sign-in service refused the account operation')
        raise exc

    @app.post('/v1/platform/customers/{customer}/administrators', status_code=201, tags=['identity'])
    async def provision_customer_administrators(request: Request, customer: str, payload: dict = Body(...),
                                                authorization: str | None = Header(default=None),
                                                x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        from bri.api.customer_onboarding import AdministratorProvisioning, provision_administrators
        dsn = onboarding_dsn()
        try:
            parsed = AdministratorProvisioning.model_validate(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail='The administrator details are invalid') from exc
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            accounts = await run_in_threadpool(provision_administrators, active_settings.supabase_url, dsn, identity,
                                               customer, parsed, UUID(str(request.state.request_id)))
        except Exception as exc:  # mapped explicitly; anything else propagates
            raise onboarding_errors(exc) from exc
        return JSONResponse(status_code=201, headers={'Cache-Control': 'no-store', 'Pragma': 'no-cache'},
                            content={'status': 'pending', 'administrators': accounts})

    @app.get('/v1/platform/customers/{customer}/administrators', tags=['identity'])
    async def customer_administrator_accounts(request: Request, customer: str, authorization: str | None = Header(default=None),
                                              x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        from bri.api.customer_onboarding import read_administrator_accounts
        dsn = onboarding_dsn()
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            rows = await run_in_threadpool(read_administrator_accounts, active_settings.supabase_url, dsn, identity, customer)
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Customer directory denied') from exc
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content=rows)

    @app.post('/v1/platform/customers/{customer}/administrators/{principal}/onboarding', status_code=201, tags=['identity'])
    async def issue_customer_administrator_onboarding(request: Request, customer: str, principal: UUID,
                                                      authorization: str | None = Header(default=None),
                                                      x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        """Issues a single-use setup link for the website server to send in the BRI onboarding emails. The edge
        token restricts this to the website server; the response is never cached and never logged."""
        from bri.api.customer_onboarding import issue_onboarding
        dsn = onboarding_dsn()
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            result = await run_in_threadpool(issue_onboarding, active_settings.supabase_url, dsn, identity, customer,
                                             principal, UUID(str(request.state.request_id)))
        except Exception as exc:
            raise onboarding_errors(exc) from exc
        return JSONResponse(status_code=201, headers={'Cache-Control': 'no-store', 'Pragma': 'no-cache'}, content=result)

    @app.post('/v1/platform/customers/{customer}/administrators/{principal}/onboarding/outcome', tags=['identity'])
    async def record_customer_administrator_onboarding(request: Request, customer: str, principal: UUID,
                                                       payload: dict = Body(...), authorization: str | None = Header(default=None),
                                                       x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        from bri.api.customer_onboarding import OnboardingOutcome, record_onboarding_outcome
        dsn = onboarding_dsn()
        try:
            parsed = OnboardingOutcome.model_validate(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail='The sending outcome is invalid') from exc
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            result = await run_in_threadpool(record_onboarding_outcome, active_settings.supabase_url, dsn, identity,
                                             customer, principal, parsed, UUID(str(request.state.request_id)))
        except Exception as exc:
            raise onboarding_errors(exc) from exc
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content=result)

    @app.post('/v1/platform/customers/{customer}/administrators/{principal}/temporary-password', tags=['identity'])
    async def reissue_customer_administrator_password(request: Request, customer: str, principal: UUID,
                                                      authorization: str | None = Header(default=None),
                                                      x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        from bri.api.customer_onboarding import reissue_temporary_password
        dsn = onboarding_dsn()
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            result = await run_in_threadpool(reissue_temporary_password, active_settings.supabase_url, dsn, identity,
                                             customer, principal)
        except Exception as exc:
            raise onboarding_errors(exc) from exc
        return JSONResponse(headers={'Cache-Control': 'no-store', 'Pragma': 'no-cache'}, content=result)

    @app.post('/v1/account/initial-password', status_code=204, tags=['identity'])
    async def account_initial_password(request: Request, payload: dict = Body(...), authorization: str | None = Header(default=None),
                                       x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> Response:
        from bri.api.customer_onboarding import InitialPassword, onboarding_enabled, set_initial_password
        if not onboarding_enabled():
            raise HTTPException(status_code=404, detail='Account setup is not enabled')
        try:
            parsed = InitialPassword.model_validate(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail='Use at least 12 characters with upper- and lower-case letters and a digit') from exc
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True, account_setup=True)
        try:
            await run_in_threadpool(set_initial_password, active_settings.supabase_url, identity, parsed)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail='Use at least 12 characters with upper- and lower-case letters and a digit') from exc
        except Exception as exc:
            raise onboarding_errors(exc) from exc
        return Response(status_code=204, headers={'Cache-Control': 'no-store'})

    @app.post('/v1/platform/customers', status_code=201, tags=['identity'])
    async def create_platform_customer(request: Request, payload: CustomerCreation,
                                       authorization: str | None = Header(default=None),
                                       x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        dsn = lifecycle_dsn()
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            tenant = await run_in_threadpool(create_customer, active_settings.supabase_url, dsn, identity,
                                             payload, UUID(str(request.state.request_id)))
        except CustomerConflict as exc:
            raise HTTPException(status_code=409, detail='Customer already exists') from exc
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Customer creation denied') from exc
        # Report what actually happened to the caller's session: before db/iam_changes/0010 creation added a
        # customer membership (and the 0008 triggers ended the session); from 0010 on it does not.
        try:
            still_active = await run_in_threadpool(active_database.auth_session_is_active,
                                                   identity.auth_user_id, identity.session_id)
        except DatabaseUnavailable:
            still_active = False
        return JSONResponse(status_code=201, headers={'Cache-Control': 'no-store'},
                            content={'tenant_id': tenant, 'status': 'created', 'reauthentication_required': not still_active})

    @app.post('/v1/platform/customers/{customer}/activation', tags=['identity'])
    async def activate_platform_customer(request: Request, customer: str,
                                         authorization: str | None = Header(default=None),
                                         x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        dsn = lifecycle_dsn()
        if not re.fullmatch(r'tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9]', customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            await run_in_threadpool(activate_customer, active_settings.supabase_url, dsn, identity,
                                    customer, UUID(str(request.state.request_id)))
        except CustomerConflict as exc:
            raise HTTPException(status_code=409, detail='At least two eligible customer administrators are required') from exc
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Customer activation denied') from exc
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content={'tenant_id': customer, 'status': 'activated'})

    @app.post('/v1/customers/{customer}/administrators/{principal_id}/suspension', tags=['identity'])
    async def suspend_customer_administrator(request: Request, customer: str, principal_id: UUID,
                                             authorization: str | None = Header(default=None),
                                             x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        dsn = lifecycle_dsn()
        if not re.fullmatch(r'tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9]', customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            receipt = await run_in_threadpool(suspend_administrator, active_settings.supabase_url, dsn, identity,
                                              customer, principal_id, UUID(str(request.state.request_id)))
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Administrator suspension denied') from exc
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content=receipt)

    @app.post('/v1/platform/customers/{customer}/recovery-administrators', status_code=201, tags=['identity'])
    async def prepare_recovery_customer_administrator(request: Request, customer: str, payload: RecoveryAdministrator,
                                                      authorization: str | None = Header(default=None),
                                                      x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        dsn = lifecycle_dsn()
        if not re.fullmatch(r'tenant-[a-z0-9][a-z0-9-]{1,58}[a-z0-9]', customer):
            raise HTTPException(status_code=404, detail='Customer not found')
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            principal = await run_in_threadpool(prepare_recovery_administrator, active_settings.supabase_url, dsn,
                                                identity, customer, payload, UUID(str(request.state.request_id)))
        except RecoveryNotRequired as exc:
            raise HTTPException(status_code=409, detail='Administrator recovery is not required') from exc
        except CustomerConflict as exc:
            raise HTTPException(status_code=409, detail='Account unavailable or already assigned') from exc
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Administrator recovery denied') from exc
        return JSONResponse(status_code=201, headers={'Cache-Control': 'no-store'},
                            content={'principal_id': str(principal), 'status': 'pending', 'next': 'administrator_confirmation'})

    @app.post('/v1/customer-administrator/confirmation', tags=['identity'])
    async def confirm_customer_administrator(request: Request,
                                             authorization: str | None = Header(default=None),
                                             x_dev_identity: str | None = Header(default=None, alias='X-Dev-Identity')) -> JSONResponse:
        dsn = lifecycle_dsn()
        identity = await verify_remote_identity(request, authorization, x_dev_identity, typed=True)
        try:
            receipt = await run_in_threadpool(confirm_administrator, active_settings.supabase_url, dsn, identity,
                                              UUID(str(request.state.request_id)))
        except CustomerPreparationDenied as exc:
            raise HTTPException(status_code=403, detail='Administrator confirmation denied') from exc
        return JSONResponse(headers={'Cache-Control': 'no-store'}, content=receipt)

    @app.get("/v1/me/tenants", tags=["identity"], summary="List the caller's explicitly active BRI tenant memberships")
    def my_tenants(principal: Principal = Depends(current_principal)) -> dict[str, list[str]]:
        return {"tenant_ids": sorted(principal.tenant_ids)}

    @app.get("/live", tags=["health"], summary="Process liveness without dependency checks")
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["health"], summary="Check restricted-role database readiness")
    def readiness() -> dict[str, str]:
        active_database.healthcheck()
        return {"status": "ready", "database": "ok"}

    @app.get("/health", tags=["health"], summary="Legacy alias for restricted-role database readiness")
    def health() -> dict[str, str]:
        active_database.healthcheck()
        return {"status": "ok", "database": "ok"}

    @app.get(
        "/v1/organizations/structure",
        response_model=OrganizationStructureResponse,
        tags=["organizations"],
        summary="List individually authorized organizational nodes and relationships",
    )
    def organization_structure(
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ) -> OrganizationStructureResponse:
        authorized: list[tuple[str, OrganizationNode]] = []
        organizations: dict[str, SyntheticOrganization] = {}
        for tenant_id in principal.tenant_ids:
            organization = _organization_for_tenant(
                session,
                tenant_id,
                active_catalog.organizations.get(tenant_id),
            )
            if organization is None:
                continue
            organizations[tenant_id] = organization
            authorized.extend(
                (tenant_id, node)
                for node in organization.nodes
                if is_authorized(principal, "organisation:read", Resource(tenant_id, node.node_id))
            )
        if not authorized:
            raise HTTPException(status_code=403, detail="No organizational nodes are authorized")
        visible_node_ids = {node.node_id for _, node in authorized}
        nodes = [
            OrganizationNodeResponse(
                node_id=node.node_id,
                node_type=node.node_type,
                display_name=node.display_name,
                parent_node_id=(node.parent_node_id if node.parent_node_id in visible_node_ids else None),
            )
            for _, node in authorized
        ]
        relationships = [
            OrganizationRelationshipResponse(
                relationship_id=relationship.relationship_id,
                from_node_id=relationship.from_node_id,
                to_node_id=relationship.to_node_id,
                relationship_type=relationship.relationship_type,
                grants_access=relationship.grants_access,
            )
            for tenant_id, organization in organizations.items()
            for relationship in organization.relationships
            if relationship.from_node_id in visible_node_ids
            and relationship.to_node_id in visible_node_ids
        ]
        return OrganizationStructureResponse(nodes=nodes, relationships=relationships)

    @app.get(
        "/v1/organizations/nodes/{node_id}",
        response_model=OrganizationNodeResponse,
        tags=["organizations"],
        summary="Read one organization node at its exact authorized scope",
    )
    def organization_node(
        node_id: str,
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ) -> OrganizationNodeResponse:
        for tenant_id in principal.tenant_ids:
            organization = _organization_for_tenant(
                session,
                tenant_id,
                active_catalog.organizations.get(tenant_id),
            )
            if organization is None:
                continue
            for node in organization.nodes:
                if node.node_id == node_id and is_authorized(
                    principal, "organisation:read", Resource(tenant_id, node_id)
                ):
                    parent = node.parent_node_id
                    if parent is not None and not is_authorized(
                        principal, "organisation:read", Resource(tenant_id, parent)
                    ):
                        parent = None
                    return OrganizationNodeResponse(
                        node_id=node.node_id,
                        node_type=node.node_type,
                        display_name=node.display_name,
                        parent_node_id=parent,
                    )
        raise HTTPException(status_code=404, detail="Organization node not found")

    @app.get(
        "/v1/knowledge",
        response_model=list[KnowledgeRecordResponse],
        tags=["knowledge"],
        summary="List approved knowledge records from persistent tenant-scoped storage",
    )
    def list_knowledge(
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ) -> list[KnowledgeRecordResponse]:
        require_permission(principal, "knowledge:read")
        return [_record_response(item) for item in read_authorized_knowledge(session, principal)]

    @app.get(
        "/v1/knowledge/proposals",
        response_model=list[ProposedKnowledgeResponse],
        tags=["knowledge"],
        summary="List pending proposals in the reviewer's exact authorized scopes",
    )
    def list_proposals(
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ) -> list[ProposedKnowledgeResponse]:
        require_permission(principal, "knowledge:review")
        scopes = _authorized_scopes(principal, "knowledge:review")
        if not scopes:
            raise HTTPException(status_code=403, detail="No review scopes are authorized")
        rows = _connection(session).execute(
            _PROPOSAL_SELECT
            + " LEFT JOIN bri.validation_decisions d "
            "ON d.tenant_id=p.tenant_id AND d.proposal_id=p.proposal_id "
            "WHERE p.tenant_id=%s AND p.scope_node_id = ANY(%s) "
            "AND d.proposal_id IS NULL ORDER BY p.proposed_at, p.proposal_id",
            (next(iter(principal.tenant_ids)), list(scopes)),
        ).fetchall()
        return [
            _proposal_response(row)
            for row in rows
            if is_authorized(principal, "knowledge:review", Resource(row[1], row[2]))
        ]

    @app.post(
        "/v1/knowledge/proposals",
        response_model=ProposedKnowledgeResponse,
        status_code=201,
        tags=["knowledge"],
        summary="Create a proposed knowledge item from an authorized source extraction",
    )
    def create_proposal(
        request_body: CreateProposalRequest,
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_write_session),
    ) -> ProposedKnowledgeResponse:
        require_permission(principal, "knowledge:propose")
        tenant_id = next(iter(principal.tenant_ids))
        connection = _connection(session)
        source = connection.execute(
            "SELECT x.scope_node_id, s.title, s.source_id, sv.source_version_id, "
            "sv.version_label, x.extraction_id, x.content, x.content_sha256, "
            "x.extractor_name, x.extractor_version, x.source_location "
            "FROM bri.source_extractions x "
            "JOIN bri.source_records s ON s.tenant_id=x.tenant_id AND s.source_id=x.source_id "
            "JOIN bri.source_versions sv ON sv.tenant_id=x.tenant_id AND sv.source_id=x.source_id "
            "AND sv.source_version_id=x.source_version_id "
            "WHERE x.tenant_id=%s AND x.extraction_id=%s",
            (tenant_id, request_body.extraction_id),
        ).fetchone()
        if source is None:
            raise HTTPException(status_code=404, detail="Source extraction not found")
        if not is_authorized(
            principal,
            "knowledge:propose",
            Resource(tenant_id, source[0]),
        ):
            raise HTTPException(status_code=403, detail="Proposal scope is not authorized")
        source_content = source[6]
        source_digest = hashlib.sha256(source_content.encode("utf-8")).hexdigest()
        if source_digest != source[7]:
            raise DatabaseUnavailable("stored source content failed integrity verification")
        proposal_id = str(uuid4())
        inserted = connection.execute(
            "INSERT INTO bri.knowledge_proposals "
            "(tenant_id, proposal_id, extraction_id, scope_node_id, proposed_by) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING proposed_at",
            (tenant_id, proposal_id, source[5], source[0], principal.subject_id),
        ).fetchone()
        if inserted is None:
            raise DatabaseUnavailable("proposal was not persisted")
        return ProposedKnowledgeResponse(
            proposal_id=proposal_id,
            scope_id=source[0],
            source_id=source[2],
            source_version_id=source[3],
            source_version=source[4],
            extraction_id=source[5],
            content=source_content,
            content_sha256=source[7],
            extractor_name=source[8],
            extractor_version=source[9],
            source_location=source[10],
            title=source[1],
            proposed_by=principal.subject_id,
            proposed_at=inserted[0],
        )

    @app.post(
        "/v1/knowledge/proposals/{proposal_id}/decision",
        response_model=ValidationDecisionResponse,
        tags=["knowledge"],
        summary="Approve or reject a pending proposal with server-attributed reviewer identity",
    )
    def decide_proposal(
        proposal_id: str,
        request_body: ValidationDecisionRequest,
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_write_session),
    ) -> ValidationDecisionResponse:
        require_permission(principal, "knowledge:review")
        tenant_id = next(iter(principal.tenant_ids))
        connection = _connection(session)
        proposal = connection.execute(
            _PROPOSAL_SELECT + " WHERE p.tenant_id=%s AND p.proposal_id=%s",
            (tenant_id, proposal_id),
        ).fetchone()
        if proposal is None:
            raise HTTPException(status_code=404, detail="Knowledge proposal not found")
        if not is_authorized(
            principal,
            "knowledge:review",
            Resource(tenant_id, proposal[2]),
        ):
            raise HTTPException(status_code=403, detail="Review scope is not authorized")
        if proposal[3] == principal.subject_id:
            raise HTTPException(status_code=403, detail="Proposers cannot review their own proposal")
        _verified_content(proposal)
        decision_id = str(uuid4())
        decided = connection.execute(
            "INSERT INTO bri.validation_decisions "
            "(tenant_id, decision_id, proposal_id, reviewer_id, decision, comment) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, proposal_id) DO NOTHING RETURNING decided_at",
            (
                tenant_id,
                decision_id,
                proposal_id,
                principal.subject_id,
                request_body.decision,
                request_body.comment,
            ),
        ).fetchone()
        if decided is None:
            raise HTTPException(status_code=409, detail="Proposal has already been decided")
        if request_body.decision == "approved":
            connection.execute(
                "INSERT INTO bri.validated_knowledge (tenant_id, proposal_id, decision_id) "
                "VALUES (%s, %s, %s)",
                (tenant_id, proposal_id, decision_id),
            )
        return ValidationDecisionResponse(
            proposal_id=proposal_id,
            decision_id=decision_id,
            decision=request_body.decision,
            reviewer_id=principal.subject_id,
            decided_at=decided[0],
        )

    @app.get(
        "/v1/knowledge/search",
        response_model=KnowledgeSearchResponse,
        tags=["knowledge"],
        summary="Search validated PostgreSQL evidence with source/version citations",
    )
    def search_knowledge(
        q: str = Query(min_length=1, max_length=512),
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ) -> KnowledgeSearchResponse:
        require_permission(principal, "knowledge:read")
        result = answer_question(principal, q, read_authorized_knowledge(session, principal))
        return KnowledgeSearchResponse(
            status=result.status,
            answer=result.answer,
            citations=[_citation_response(citation) for citation in result.citations],
        )

    @app.get(
        "/v1/knowledge/{record_id}",
        response_model=KnowledgeRecordResponse,
        tags=["knowledge"],
        summary="Read one approved record at its exact authorized scope",
    )
    def get_knowledge(
        record_id: str,
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ) -> KnowledgeRecordResponse:
        require_permission(principal, "knowledge:read")
        for item in read_authorized_knowledge(session, principal):
            if item.record_id == record_id:
                return _record_response(item)
        raise HTTPException(status_code=404, detail="Knowledge record not found")

    @app.get(
        "/v1/sources/{record_id}",
        response_model=SourceReferenceResponse,
        tags=["knowledge"],
        summary="Read provenance for an approved authorized knowledge record",
    )
    def source_reference(
        record_id: str,
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ) -> SourceReferenceResponse:
        require_permission(principal, "knowledge:read")
        for item in read_authorized_knowledge(session, principal):
            if item.record_id == record_id:
                return _source_response(item)
        raise HTTPException(status_code=404, detail="Source reference not found")

    @app.post(
        "/v1/intelligence/answers",
        tags=["knowledge"],
        summary="Answer a question from the caller's authorized knowledge in one exact scope",
    )
    def answer_question_with_evidence(
        body: dict,
        principal: Principal = Depends(current_principal),
        session: TenantSession = Depends(tenant_session),
    ):
        from bri.api import questions
        if questions.mode() == "off":
            raise HTTPException(status_code=404, detail="Question answering is not enabled")
        require_permission(principal, "knowledge:read")
        from bri.intelligence import PROFILES
        if not isinstance(body, dict) or set(body) != {"question", "scope_node_id", "profile_id"}:
            raise HTTPException(status_code=422, detail="Invalid question request")
        question, scope_id, profile_id = body["question"], body["scope_node_id"], body["profile_id"]
        if (not isinstance(question, str) or not question.strip() or len(question) > 512
                or not isinstance(scope_id, str) or not 1 <= len(scope_id) <= 128
                or profile_id not in PROFILES):
            raise HTTPException(status_code=422, detail="Invalid question request")
        if scope_id not in _authorized_scopes(principal, "knowledge:read") or session.tenant_id is None:
            raise HTTPException(status_code=403, detail="Scope not authorized")
        library_items = None
        if os.environ.get("BRI_CUSTOMER_MODULES") == "qualified":
            from bri.api.customer_workspace import enabled_modules
            if "ai" not in enabled_modules(session):
                raise HTTPException(status_code=404, detail="BRI AI is not enabled for your organisation")
        if os.environ.get("BRI_KNOWLEDGE_LIBRARY") == "qualified":
            from bri.api.customer_workspace import Library, descendants
            library = Library(session, principal)
            subtree = descendants(library.tree, [scope_id])

            def library_items() -> tuple[KnowledgeItem, ...]:
                # Published library knowledge in the chosen unit and its sub-units that this caller may read,
                # re-read at every stage like all other evidence.
                return tuple(KnowledgeItem(
                    record_id=f"library:{e['record_id']}:{e['version']}", tenant_id=session.tenant_id, scope_id=scope_id,
                    validation_state="approved", title=e["title"], source_version=f"version {e['version']}",
                    source_location=e["file_name"] or "Knowledge library", content=e["body"], source_id=e["record_id"],
                    source_version_id=str(e["version"]), extraction_id=f"library-{e['record_id']}-v{e['version']}",
                    content_sha256=e["sha256"], extractor_name="bri-library",
                    extractor_version="1") for e in library.published_evidence() if e["scope_node_id"] in subtree)
        try:
            result = questions.service().answer(
                principal=principal, tenant_id=session.tenant_id, scope_id=scope_id, profile_id=profile_id,
                question=question.strip(),
                read_items=(lambda: read_authorized_knowledge(session, principal) + library_items()) if library_items
                else (lambda: read_authorized_knowledge(session, principal)))
        except questions.ConfigurationError as exc:
            raise HTTPException(status_code=503, detail="Question answering is not configured") from exc
        return JSONResponse(headers={"Cache-Control": "no-store"}, content=result)

    def trusted_configuration_context(
        request: Request,
        principal: Principal = Depends(current_principal),
    ) -> TrustedRequestContext:
        if len(principal.tenant_ids) != 1:
            raise HTTPException(
                status_code=403,
                detail="A server-resolved single-tenant configuration context is required",
            )
        identity = getattr(request.state, "authenticated_identity", None)
        if active_settings.auth_mode == "synthetic":
            identity_source: Literal["supabase", "synthetic"] = "synthetic"
            auth_user_id = None
            session_id = None
            assurance_level = "development-synthetic"
            assurance_methods: tuple[str, ...] = ()
        else:
            identity_source = "supabase"
            auth_user_id = getattr(identity, "auth_user_id", None)
            session_id = getattr(identity, "session_id", None)
            assurance_level = getattr(identity, "assurance_level", "")
            assurance_methods = tuple(getattr(identity, "assurance_methods", ()))
        try:
            return build_trusted_request_context(
                principal,
                request_id=getattr(request.state, "request_id", ""),
                identity_source=identity_source,
                auth_user_id=auth_user_id,
                session_id=session_id,
                assurance_level=assurance_level,
                assurance_methods=assurance_methods,
            )
        except ValueError:
            raise HTTPException(status_code=403, detail="Trusted configuration context is unavailable") from None

    if active_settings.auth_mode == "supabase":
        if configuration_services_factory is not None:
            raise ValueError("Hosted configuration requires the session-bound database repository")

        def hosted_services(context: TrustedRequestContext, write: bool):
            if write:
                raise ProtectedAccessDenied("hosted configuration is read-only")
            scope = _HostedConfigurationScope(
                active_database, context, f"{active_settings.supabase_url.rstrip('/')}/auth/v1",
            )
            return build_postgres_configuration_services(scope, context, read_only=True)

        configuration_services_factory = hosted_services

    app.include_router(create_approval_router(principal_dependency=current_principal))
    app.include_router(create_user_provisioning_router())
    app.include_router(create_user_lifecycle_router())
    app.include_router(create_user_delegation_router())
    app.include_router(create_user_deactivation_router())
    app.include_router(create_user_directory_router(
        principal_dependency=current_principal,
        protected_scope=lambda *args, **kwargs: active_database.protected_tenant_context(*args, **kwargs),
    ))
    app.include_router(create_account_history_router(
        principal_dependency=current_principal,
        protected_scope=lambda *args, **kwargs: active_database.protected_tenant_context(*args, **kwargs),
    ))
    app.include_router(create_account_current_grants_router(
        principal_dependency=current_principal,
        protected_scope=lambda *args, **kwargs: active_database.protected_tenant_context(*args, **kwargs),
    ))
    app.include_router(create_configuration_router(
        context_dependency=trusted_configuration_context,
        database=active_database,
        services_factory=configuration_services_factory,
    ))

    # Release 4: customer modules, customer administration, organisation structure, knowledge library.
    from bri.api.customer_workspace_routes import register as register_customer_workspace

    def customer_admin_dsn() -> str:
        dsn = os.environ.get('BRI_CUSTOMER_ADMIN_DATABASE_URL')
        if not dsn:
            raise HTTPException(status_code=404, detail='Customer administration is not enabled')
        return dsn

    register_customer_workspace(app, current_principal=current_principal, verify_remote_identity=verify_remote_identity,
                                database=active_database, settings=active_settings, customer_admin_dsn=customer_admin_dsn)

    return app
