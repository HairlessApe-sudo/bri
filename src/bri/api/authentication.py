"""Server-side Supabase access-token verification."""
from __future__ import annotations

import asyncio
from http.cookiejar import CookieJar, DefaultCookiePolicy
import base64
import json
import math
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from bri.api.database import EXPECTED_PROJECT_REF


class AuthenticationRejected(Exception):
    """The supplied credential cannot access BRI."""


class MfaRejected(AuthenticationRejected):
    """Verified TOTP assurance was missing; do not export the token claims."""


class AuthenticationUnavailable(Exception):
    """The identity provider could not be reached safely."""


@dataclass(frozen=True, slots=True)
class AuthenticatedIdentity:
    auth_user_id: str
    session_id: str
    issuer: str
    assurance_level: str
    assurance_methods: tuple[str, ...]
    # Provider event times (Unix seconds), not token issue or local session times.
    # Legacy/synthetic constructors cannot supply verified evidence.
    totp_authenticated_at: int | None = field(default=None, init=False)
    primary_authenticated_at: int | None = field(default=None, init=False)
    # Cutoff evidence only; not a password-change or recovery completion event.
    recovery_authenticated_at: int | None = field(default=None, init=False)
    # The account still has a temporary password set by BRI (app_metadata.bri_password_change_required): it may only
    # complete account setup (choose its own password); no BRI session is started until then.
    password_change_required: bool = field(default=False, init=False)


RECENT_MFA_SECONDS = 15 * 60
# Owner decision (DEMO-09): explicit four-eyes approvals accept TOTP within 4 hours.
FOUR_EYES_MFA_SECONDS = 4 * 60 * 60


def has_recent_mfa(identity: AuthenticatedIdentity | None, max_age_seconds: int = RECENT_MFA_SECONDS) -> bool:
    """Check at action time; this is additional to ordinary session authorization."""
    if not isinstance(identity, AuthenticatedIdentity):
        return False
    timestamp = identity.totp_authenticated_at
    now = time.time()
    return (
        identity.issuer == f"https://{EXPECTED_PROJECT_REF}.supabase.co/auth/v1"
        and identity.assurance_level == "aal2"
        and "totp" in identity.assurance_methods
        and type(timestamp) is int
        and now - max_age_seconds <= timestamp <= now
    )


_TOTP_METHODS = ("totp", "mfa/totp")
_NON_PRIMARY = (*_TOTP_METHODS, "mfa/phone", "mfa/webauthn", "mfa/recovery_code", "token_refresh")


def _verified_amr_times(amr: list[Any], now: float) -> tuple[int | None, int | None, int | None]:
    """Return TOTP, password, and recovery-cutoff times from structured AMR only."""
    if not all(isinstance(row, dict) and isinstance(row.get("method"), str) for row in amr):
        return None, None, None

    def event_time(rows: list[Any]) -> int | None:
        if len(rows) != 1:
            return None
        timestamp = rows[0].get("timestamp")
        return timestamp if type(timestamp) is int and 0 < timestamp <= now else None

    totp_time = event_time([row for row in amr if row["method"] in _TOTP_METHODS])
    primary = [row for row in amr if row["method"] not in _NON_PRIMARY]
    if len(primary) != 1 or primary[0]["method"] not in ("password", "recovery"):
        return totp_time, None, None
    first_time = event_time(primary)
    return totp_time, first_time if primary[0]["method"] == "password" else None, first_time


class _RejectProviderCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


class SupabaseTokenVerifier:
    """Validate a Supabase JWT through Auth, then inspect its verified claims.

    Signature validation is delegated to Supabase Auth's ``/user`` endpoint.
    Claims are used only after that endpoint accepts the exact bearer token.
    """

    def __init__(self, supabase_url: str, publishable_key: str, *, client: Any = None) -> None:
        parsed = urlsplit(supabase_url)
        expected_host = f"{EXPECTED_PROJECT_REF}.supabase.co"
        if (
            parsed.scheme != "https"
            or parsed.hostname != expected_host
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Supabase Auth must use the approved HTTPS project origin")
        if not publishable_key.strip():
            raise ValueError("Supabase publishable key is required")
        self.supabase_url = f"https://{expected_host}"
        self.publishable_key = publishable_key
        self.client = client
        self._loop_client: tuple[Any, httpx.AsyncClient] | None = None

    def _shared_client(self) -> httpx.AsyncClient:
        """Reuse one keep-alive client per event loop for the fixed Auth origin.

        Every request is still verified by Supabase Auth; only the TCP/TLS
        connection is reused. No cookies, credentials or responses are cached.
        """
        loop = asyncio.get_running_loop()
        if self._loop_client is None or self._loop_client[0] is not loop or self._loop_client[1].is_closed:
            self._loop_client = (loop, httpx.AsyncClient(
                timeout=5.0, follow_redirects=False,
                cookies=CookieJar(policy=_RejectProviderCookies()),
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=5, keepalive_expiry=30.0),
            ))
        return self._loop_client[1]

    @staticmethod
    def _decode_segment(segment: str) -> bytes:
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        if not segment or any(character not in alphabet for character in segment) or len(segment) % 4 == 1:
            raise ValueError("invalid base64url segment")
        encoded = segment.encode("ascii")
        decoded = base64.b64decode(
            encoded + b"=" * (-len(encoded) % 4),
            altchars=b"-_",
            validate=True,
        )
        if base64.urlsafe_b64encode(decoded).rstrip(b"=") != encoded:
            raise ValueError("non-canonical base64url segment")
        return decoded

    @staticmethod
    def _decode_claims(access_token: str) -> tuple[dict[str, Any], dict[str, Any]]:
        if not isinstance(access_token, str) or len(access_token) > 16_384:
            raise AuthenticationRejected("Invalid access token")
        try:
            header_part, payload_part, signature_part = access_token.split(".")
            header_bytes = SupabaseTokenVerifier._decode_segment(header_part)
            payload_bytes = SupabaseTokenVerifier._decode_segment(payload_part)
            SupabaseTokenVerifier._decode_segment(signature_part)
            header = json.loads(header_bytes)
            claims = json.loads(payload_bytes)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise AuthenticationRejected("Invalid access token") from exc
        if not isinstance(header, dict) or not isinstance(claims, dict):
            raise AuthenticationRejected("Invalid access token")
        if not isinstance(header.get("alg"), str) or header["alg"].lower() == "none":
            raise AuthenticationRejected("Invalid access token")
        return header, claims

    @staticmethod
    def _valid_time_claim(value: Any, *, now: float, allow_future: bool = False) -> bool:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return False
        return value > now if not allow_future else value <= now + 60

    async def verify(self, access_token: str) -> AuthenticatedIdentity:
        return await self._verify(access_token, account_setup=False)

    async def verify_account_setup(self, access_token: str) -> AuthenticatedIdentity:
        """Release 2 account setup only (POST /v1/account/initial-password). Identical verification, except that an
        account BRI prepared which has no verified authenticator yet and still has to set its own password
        (app_metadata.bri_password_change_required) is accepted at aal1, so it can set the password before enrolling
        its authenticator. Every other account still needs a TOTP-verified aal2 session."""
        return await self._verify(access_token, account_setup=True)

    async def _verify(self, access_token: str, *, account_setup: bool) -> AuthenticatedIdentity:
        if not isinstance(access_token, str) or not access_token or len(access_token) > 16_384:
            raise AuthenticationRejected("Invalid access token")

        url = f"{self.supabase_url}/auth/v1/user"
        headers = {
            "apikey": self.publishable_key,
            "authorization": f"Bearer {access_token}",
            "accept": "application/json",
        }
        try:
            client = self.client if self.client is not None else self._shared_client()
            response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise AuthenticationUnavailable("Supabase Auth verification is unavailable") from exc

        if response.status_code in (401, 403):
            raise AuthenticationRejected("Invalid access token")
        if response.status_code != 200:
            raise AuthenticationUnavailable("Supabase Auth verification is unavailable")
        try:
            user = response.json()
        except ValueError as exc:
            raise AuthenticationUnavailable("Supabase Auth verification is unavailable") from exc
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise AuthenticationUnavailable("Supabase Auth verification is unavailable")

        header, claims = self._decode_claims(access_token)
        issuer = f"{self.supabase_url}/auth/v1"
        if claims.get("iss") != issuer:
            raise AuthenticationRejected("Invalid token issuer")
        if claims.get("aud") != "authenticated" and not (
            isinstance(claims.get("aud"), list) and "authenticated" in claims["aud"]
        ):
            raise AuthenticationRejected("Invalid token audience")
        if claims.get("role") != "authenticated" or claims.get("is_anonymous") is True:
            raise AuthenticationRejected("Invalid authenticated user token")

        try:
            subject = str(UUID(claims.get("sub", "")))
            auth_user_id = str(UUID(user["id"]))
            session_id = str(UUID(claims.get("session_id", "")))
        except (ValueError, TypeError, AttributeError) as exc:
            raise AuthenticationRejected("Invalid access token subject") from exc
        if subject != auth_user_id:
            raise AuthenticationRejected("Access token subject does not match Supabase Auth user")

        now = time.time()
        if not self._valid_time_claim(claims.get("exp"), now=now):
            raise AuthenticationRejected("Expired access token")
        if not self._valid_time_claim(claims.get("iat"), now=now, allow_future=True):
            raise AuthenticationRejected("Invalid access token issue time")

        factors = user.get("factors")
        has_verified_totp_factor = isinstance(factors, list) and any(
            isinstance(factor, dict)
            and factor.get("factor_type") == "totp"
            and factor.get("status") == "verified"
            for factor in factors
        )
        amr = claims.get("amr")
        if not isinstance(amr, list):
            raise MfaRejected("Verified TOTP MFA is required")
        methods = tuple(sorted({
            "totp" if method["method"] in _TOTP_METHODS else method["method"]
            for method in amr
            if isinstance(method, dict) and isinstance(method.get("method"), str)
        }))
        if claims.get("aal") != "aal2" or "totp" not in methods or not has_verified_totp_factor:
            app_metadata = user.get("app_metadata")
            setup_pending = isinstance(app_metadata, dict) and app_metadata.get("bri_password_change_required") is True
            if not (account_setup and setup_pending and not has_verified_totp_factor and claims.get("aal") == "aal1"):
                raise MfaRejected("Verified TOTP MFA is required")
        identity = AuthenticatedIdentity(
            auth_user_id=auth_user_id,
            session_id=session_id,
            issuer=issuer,
            assurance_level=str(claims["aal"]),
            assurance_methods=methods,
        )
        # Initialize the frozen evidence fields only on the verified path.
        totp, password, recovery = _verified_amr_times(amr, now)
        object.__setattr__(identity, "totp_authenticated_at", totp)
        object.__setattr__(identity, "primary_authenticated_at", password)
        object.__setattr__(identity, "recovery_authenticated_at", recovery)
        app_metadata = user.get("app_metadata")
        object.__setattr__(identity, "password_change_required",
                           isinstance(app_metadata, dict) and app_metadata.get("bri_password_change_required") is True)
        return identity
