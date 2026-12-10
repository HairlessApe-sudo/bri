"""Credential-free database failure diagnostics for hosted readiness.

Logs the failing stage and an error category, never the connection string,
password, tokens or query parameters other than the sslmode value. A rate limit
keeps a failing health check from flooding the log.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

LOG = logging.getLogger("bri.database.diagnostics")
_LOCK = threading.Lock()
_LAST: dict[str, float] = {}
_INTERVAL_SECONDS = 30.0
SUPABASE_ROOT_2021_SHA256 = "807025ad50d4ed219d2c9c7d299c004f824eb00cf7f65afef607d07b72e6cafa"

_CATEGORIES = (
    ("tls_root_certificate_missing", re.compile(r"root certificate file .* does not exist|could not read root certificate", re.I)),
    ("tls_certificate_verification", re.compile(r"certificate verify failed|server certificate .* does not match host name|self[- ]signed certificate|unable to get local issuer", re.I)),
    ("tls_other", re.compile(r"\bSSL\b|TLS", re.I)),
    ("dns_resolution", re.compile(r"could not translate host name|failed to resolve host|Name or service not known|Temporary failure in name resolution", re.I)),
    ("connection_refused_or_unreachable", re.compile(r"Connection refused|Network is unreachable|No route to host", re.I)),
    ("timeout", re.compile(r"timeout expired|timed out", re.I)),
    ("pooler_tenant_or_user_not_found", re.compile(r"Tenant or user not found", re.I)),
    ("password_authentication_failed", re.compile(r"password authentication failed", re.I)),
    ("role_cannot_login", re.compile(r"is not permitted to log in", re.I)),
    ("too_many_connections", re.compile(r"too many connections|max client connections|MaxClientsInSessionMode", re.I)),
)


def target_shape(database_url: str) -> str:
    """Structural description with no secret: which part of the URL deviates."""
    from bri.api.database import EXPECTED_POOLER_HOST, EXPECTED_PROJECT_REF
    if not database_url:
        return "missing"
    try:
        u = urlsplit(database_url)
        port, query = u.port, parse_qs(u.query, keep_blank_values=True)
    except ValueError:
        return "unparseable"
    issues = []
    if u.scheme not in {"postgres", "postgresql"}:
        issues.append("scheme")
    host = (u.hostname or "").lower()
    if host == EXPECTED_POOLER_HOST:
        if unquote(u.username or "") != f"bri_app.{EXPECTED_PROJECT_REF}":
            issues.append("username")
    elif host == f"db.{EXPECTED_PROJECT_REF}.supabase.co":
        if unquote(u.username or "") != "bri_app":
            issues.append("username")
    else:
        issues.append("host")
    if port != 5432:
        issues.append("port")
    if u.path != "/postgres":
        issues.append("path")
    if set(query) - {"sslmode"} or query.get("sslmode") != ["verify-full"]:
        issues.append("query")
    if not u.password:
        issues.append("password_absent")
    if database_url != database_url.strip():
        issues.append("surrounding_whitespace")
    return "ok" if not issues else "deviates:" + ",".join(issues)


def root_certificate_state() -> str:
    path = os.environ.get("PGSSLROOTCERT", "")
    if not path:
        return "unset"
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        return f"unreadable:{type(exc).__name__}"
    import base64
    body = b"".join(line for line in raw.splitlines() if line and not line.startswith(b"-----"))
    try:
        der = base64.b64decode(body)
    except ValueError:
        return "not_pem"
    return "pinned_supabase_root_2021" if hashlib.sha256(der).hexdigest() == SUPABASE_ROOT_2021_SHA256 else "unexpected_certificate"


def categorise(exc: BaseException) -> tuple[str, str]:
    text = " ".join(str(item) for item in _chain(exc))
    for name, pattern in _CATEGORIES:
        if pattern.search(text):
            return name, getattr(_root(exc), "sqlstate", None) or "-"
    return "other", getattr(_root(exc), "sqlstate", None) or "-"


def _chain(exc: BaseException):
    seen = exc
    while seen is not None:
        yield seen
        seen = seen.__cause__ or seen.__context__


def _root(exc: BaseException) -> BaseException:
    last = exc
    for item in _chain(exc):
        last = item
    return last


def report(stage: str, exc: BaseException | None = None, *, detail: str = "") -> None:
    key = f"{stage}:{type(exc).__name__ if exc else detail}"
    now = time.monotonic()
    with _LOCK:
        if now - _LAST.get(key, -_INTERVAL_SECONDS) < _INTERVAL_SECONDS:
            return
        _LAST[key] = now
    if exc is None:
        LOG.warning("[BRI_DB_DIAG] stage=%s category=%s", stage, detail)
        return
    category, sqlstate = categorise(exc)
    LOG.warning("[BRI_DB_DIAG] stage=%s category=%s sqlstate=%s exception=%s",
                stage, category, sqlstate, type(_root(exc)).__name__)


def startup_report(supabase_url: str, database_url: str) -> None:
    import psycopg
    try:
        libpq = psycopg.pq.version()
        impl = psycopg.pq.__impl__
    except Exception:  # pragma: no cover - informational only
        libpq, impl = 0, "unknown"
    LOG.warning("[BRI_DB_DIAG] stage=startup target=%s supabase_url=%s root_certificate=%s psycopg=%s libpq=%s impl=%s",
                target_shape(database_url),
                "expected" if supabase_url.rstrip("/") == "https://bwqdyibvuecgthtatrtv.supabase.co" else "unexpected",
                root_certificate_state(), psycopg.__version__, libpq, impl)
