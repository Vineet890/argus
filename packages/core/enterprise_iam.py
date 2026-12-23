"""Enterprise IAM abstractions: OIDC validation, PKCE, TOTP MFA, lockout, dual-control, SCIM 2.0.

Local development does NOT depend on an external IdP. Production IdP adapters
(OIDC/SAML/external SCIM) plug behind these narrow interfaces and fail closed
when misconfigured. No custom cryptographic authentication protocols are used.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import threading
import time
from collections import deque
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any, Literal, Protocol
from urllib.parse import urlparse
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from pydantic import BaseModel, ConfigDict, Field

from packages.core.contracts import PolicyVersion, Role


class IdentityError(PermissionError):
    """Raised when enterprise SSO, MFA, step-up, or lockout checks fail."""


class NotConfiguredError(RuntimeError):
    """Raised when an external enterprise adapter is not configured."""


# --- PKCE (RFC 7636) ---


def generate_pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, S256 code_challenge)."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def verify_pkce(code_verifier: str, expected_challenge: str) -> bool:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    actual = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(actual, expected_challenge)


def validate_redirect_uri(redirect_uri: str, allowed_uris: Iterable[str]) -> str:
    """Exact allowlist match; enforces https:// except strict loopback dev callbacks."""
    parsed = urlparse(redirect_uri)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise IdentityError("Invalid redirect_uri scheme or host")
    if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise IdentityError("Non-loopback HTTP redirect_uri is forbidden")
    if redirect_uri not in set(allowed_uris):
        raise IdentityError("redirect_uri is not in the configured allowlist")
    return redirect_uri


# --- OIDC JWT verification (RS256 / ES256 via PyCA cryptography) ---


class OidcConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    issuer: str
    audience: str
    allowed_redirect_uris: tuple[str, ...]
    group_role_map: dict[str, Role] = Field(default_factory=dict)
    leeway_seconds: int = Field(default=30, ge=0, le=120)


class OidcClaims(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sub: str
    iss: str
    aud: str
    exp: int
    iat: int
    tenant_id: str = "default"
    username: str | None = None
    groups: list[str] = Field(default_factory=list)
    mapped_role: Role = Role.VIEWER


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode((segment + pad).encode("ascii"))


class OidcIdentityProvider:
    """Validates signed OIDC ID tokens (RS256/ES256) and maps groups to VERIDICT roles."""

    def __init__(self, config: OidcConfig, public_keys_pem: dict[str, bytes]) -> None:
        self._cfg = config
        self._keys = dict(public_keys_pem)

    def map_groups_to_role(self, groups: list[str]) -> Role:
        best = Role.VIEWER
        order = {Role.VIEWER: 1, Role.ANALYST: 2, Role.APPROVER: 3, Role.ADMIN: 4}
        for group in groups:
            candidate = self._cfg.group_role_map.get(group)
            if candidate and order[candidate] > order[best]:
                best = candidate
        return best

    def validate_id_token(self, token: str, *, now_ts: float | None = None) -> OidcClaims:
        parts = token.split(".")
        if len(parts) != 3:
            raise IdentityError("Malformed JWT token")
        try:
            header = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
            payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
            signature = _b64url_decode(parts[2])
        except (ValueError, UnicodeDecodeError) as exc:
            raise IdentityError("Invalid JWT encoding") from exc

        alg = header.get("alg")
        kid = header.get("kid")
        if alg not in {"RS256", "ES256"} or not isinstance(kid, str):
            raise IdentityError("Unsupported JWT algorithm or missing kid")
        pub_pem = self._keys.get(kid)
        if not pub_pem:
            raise IdentityError("Unknown signing key id (kid)")

        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
        pub_key = serialization.load_pem_public_key(pub_pem)
        try:
            if alg == "RS256" and isinstance(pub_key, rsa.RSAPublicKey):
                pub_key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
            elif alg == "ES256" and isinstance(pub_key, ec.EllipticCurvePublicKey):
                pub_key.verify(signature, signing_input, ec.ECDSA(hashes.SHA256()))
            else:
                raise IdentityError("Algorithm/key type mismatch")
        except InvalidSignature as exc:
            raise IdentityError("Invalid JWT signature") from exc

        now = int(now_ts if now_ts is not None else time.time())
        iss = payload.get("iss")
        aud = payload.get("aud")
        exp = payload.get("exp")
        iat = payload.get("iat")
        sub = payload.get("sub")
        if iss != self._cfg.issuer:
            raise IdentityError("Invalid token issuer")
        if isinstance(aud, list):
            if self._cfg.audience not in aud:
                raise IdentityError("Invalid token audience")
            aud_val = self._cfg.audience
        elif aud == self._cfg.audience:
            aud_val = aud
        else:
            raise IdentityError("Invalid token audience")
        if not isinstance(exp, int) or now > exp + self._cfg.leeway_seconds:
            raise IdentityError("Token expired")
        if not isinstance(iat, int) or iat > now + self._cfg.leeway_seconds:
            raise IdentityError("Token issued in the future")
        if not isinstance(sub, str) or not sub:
            raise IdentityError("Missing subject (sub)")

        groups = [str(g) for g in (payload.get("groups") or [])]
        return OidcClaims(
            sub=sub,
            iss=iss,
            aud=aud_val,
            exp=exp,
            iat=iat,
            tenant_id=str(payload.get("tenant_id") or "default"),
            username=str(payload.get("preferred_username") or sub),
            groups=groups,
            mapped_role=self.map_groups_to_role(groups),
        )


class SamlProvider(Protocol):
    """Enterprise SAML 2.0 boundary interface (requires external XML-DSig IdP library)."""

    def validate_assertion(self, saml_response_b64: str) -> OidcClaims: ...


class UnconfiguredSamlProvider:
    def validate_assertion(self, saml_response_b64: str) -> OidcClaims:
        raise NotConfiguredError(
            "SAML 2.0 provider is not configured. Integrate an enterprise XML-DSig IdP before enabling."
        )


# --- RFC 6238 TOTP MFA & Step-Up Authentication ---


class TotpMfaService:
    """RFC 6238 TOTP MFA with constant-time compare and replay-window defense."""

    def __init__(self, *, period_seconds: int = 30, digits: int = 6) -> None:
        self._period = period_seconds
        self._digits = digits
        self._used_steps: dict[str, set[int]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def generate_secret() -> str:
        return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")

    def _code_at_step(self, secret_b32: str, step: int) -> str:
        pad = "=" * ((8 - len(secret_b32) % 8) % 8)
        key = base64.b32decode((secret_b32 + pad).encode("ascii"), casefold=True)
        counter = struct.pack(">Q", step)
        digest = hmac.new(key, counter, hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        num = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (
            10**self._digits
        )
        return str(num).zfill(self._digits)

    def current_code(self, secret_b32: str, *, now_ts: float | None = None) -> str:
        step = int((now_ts if now_ts is not None else time.time()) // self._period)
        return self._code_at_step(secret_b32, step)

    def verify_code(
        self,
        user_id: str,
        secret_b32: str,
        code: str,
        *,
        now_ts: float | None = None,
        skew_steps: int = 1,
    ) -> bool:
        clean = code.strip()
        if len(clean) != self._digits or not clean.isdigit():
            return False
        step_now = int((now_ts if now_ts is not None else time.time()) // self._period)
        for delta in range(-skew_steps, skew_steps + 1):
            step = step_now + delta
            expected = self._code_at_step(secret_b32, step)
            if hmac.compare_digest(expected, clean):
                with self._lock:
                    used = self._used_steps.setdefault(user_id, set())
                    if step in used:
                        return False  # replay blocked
                    used.add(step)
                return True
        return False


def require_step_up(mfa_verified_at: float | None, *, max_age_seconds: int = 300) -> None:
    """Require recent MFA verification for sensitive admin/policy/export actions."""
    if mfa_verified_at is None or (time.time() - mfa_verified_at) > max_age_seconds:
        raise IdentityError("Recent MFA step-up authentication required")


# --- Login Anomaly Detection & Account Lockout ---


class LoginAnomalyTracker:
    """Bounded per-account failure tracker with lockout cooldown."""

    def __init__(
        self,
        *,
        max_failures: int = 5,
        window_seconds: int = 300,
        lockout_seconds: int = 300,
    ) -> None:
        self._max_failures = max_failures
        self._window = window_seconds
        self._lockout = lockout_seconds
        self._failures: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def check_allowed(self, username: str) -> None:
        key = username.strip().lower()
        now = time.monotonic()
        with self._lock:
            until = self._locked_until.get(key)
            if until is not None:
                if now < until:
                    raise IdentityError("Account temporarily locked due to repeated failures")
                del self._locked_until[key]

    def record_failure(self, username: str) -> bool:
        key = username.strip().lower()
        now = time.monotonic()
        with self._lock:
            q = self._failures.setdefault(key, deque())
            while q and now - q[0] >= self._window:
                q.popleft()
            q.append(now)
            if len(q) >= self._max_failures:
                self._locked_until[key] = now + self._lockout
                q.clear()
                return True
            return False

    def record_success(self, username: str) -> None:
        key = username.strip().lower()
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)


# --- Dual-Control Policy Modification ---


class PolicyChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(default_factory=lambda: str(uuid4()))
    policy: PolicyVersion
    proposed_by: str
    approved_by: str | None = None
    status: Literal["PENDING", "APPROVED", "REJECTED"] = "PENDING"
    reason: str = Field(min_length=3, max_length=500)
    decision_reason: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    decided_at: str | None = None


class DualControlPolicyWorkflow:
    """Requires two distinct administrators to propose and approve a policy version."""

    def __init__(self) -> None:
        self._requests: dict[str, PolicyChangeRequest] = {}
        self._lock = threading.Lock()

    def propose(self, actor_id: str, policy: PolicyVersion, reason: str) -> PolicyChangeRequest:
        req = PolicyChangeRequest(policy=policy, proposed_by=actor_id, reason=reason)
        with self._lock:
            self._requests[req.request_id] = req
        return req

    def decide(
        self,
        request_id: str,
        approver_id: str,
        *,
        approve: bool,
        decision_reason: str,
    ) -> PolicyChangeRequest:
        with self._lock:
            req = self._requests.get(request_id)
            if req is None:
                raise KeyError(f"Policy change request {request_id!r} not found")
            if req.status != "PENDING":
                raise ValueError(f"Request is already {req.status}")
            if approver_id == req.proposed_by:
                raise IdentityError(
                    "Dual control violation: proposer cannot approve own policy change"
                )
            updated = req.model_copy(
                update={
                    "approved_by": approver_id,
                    "status": "APPROVED" if approve else "REJECTED",
                    "decision_reason": decision_reason,
                    "decided_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            self._requests[request_id] = updated
            return updated


# --- SCIM 2.0 Provisioning / Deprovisioning Adapter ---


class ScimUserPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    userName: str = Field(min_length=1, max_length=128)
    active: bool = True
    tenantId: str = Field(default="default", min_length=1, max_length=64)
    role: Role = Role.VIEWER


class ScimProvisioningService:
    """Minimal SCIM 2.0 user provisioning/deprovisioning adapter over AuthService."""

    def __init__(self, auth_service: Any) -> None:
        self._auth = auth_service

    def provision(self, payload: ScimUserPayload) -> dict[str, Any]:
        # Random unusable password for SSO-provisioned accounts (no static default password).
        random_pw = secrets.token_urlsafe(32)
        user = self._auth.create_user(
            username=payload.userName,
            password=random_pw,
            role=payload.role,
            tenant_id=payload.tenantId,
        )
        return {
            "id": user.user_id,
            "userName": user.username,
            "active": user.is_active,
            "role": user.role.value,
            "tenantId": user.tenant_id,
        }

    def deprovision(self, username: str) -> dict[str, Any]:
        clean = username.strip().lower()
        revoked_sessions = 0
        with self._auth._lock:
            user = self._auth._users_by_name.get(clean)
            if user is None:
                raise KeyError(f"User {clean!r} not found")
            user.is_active = False
            for session in self._auth._sessions.values():
                if session.actor.actor_id == user.user_id and not session.revoked:
                    session.revoked = True
                    revoked_sessions += 1
        return {
            "userName": clean,
            "active": False,
            "revoked_sessions": revoked_sessions,
        }
