"""Authentication, Argon2id password hashing (enforced in production),
durable revocable server-side sessions, CSRF protection, and RBAC helpers."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from packages.core.contracts import ROLE_RANK, Actor, Role

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1


def is_argon2_available() -> bool:
    try:
        from argon2 import PasswordHasher  # noqa: F401

        return True
    except ImportError:
        return False


def assert_argon2_available() -> None:
    if not is_argon2_available():
        raise RuntimeError(
            "argon2-cffi is required in production for Argon2id password hashing."
        )


def hash_password(password: str, *, require_argon2: bool = False) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    try:
        from argon2 import PasswordHasher

        return PasswordHasher().hash(password)
    except ImportError as exc:
        if require_argon2:
            raise RuntimeError(
                "argon2-cffi is required in production for Argon2id password hashing."
            ) from exc
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=32,
        )
        return (
            f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}$"
            f"{base64.b64encode(salt).decode('ascii')}$"
            f"{base64.b64encode(digest).decode('ascii')}"
        )


def verify_password(password: str, stored_hash: str) -> bool:
    if stored_hash.startswith("$argon2"):
        try:
            from argon2 import PasswordHasher
            from argon2.exceptions import (
                InvalidHashError,
                VerificationError,
                VerifyMismatchError,
            )
        except ImportError:
            return False
        try:
            PasswordHasher().verify(stored_hash, password)
            return True
        except (VerifyMismatchError, InvalidHashError, VerificationError, ValueError):
            return False

    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4].encode("ascii"))
        expected = base64.b64decode(parts[5].encode("ascii"))
    except (ValueError, binascii.Error, UnicodeEncodeError):
        return False

    actual = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected)
    )
    return hmac.compare_digest(actual, expected)


@dataclass
class UserRecord:
    user_id: str
    username: str
    password_hash: str
    role: Role
    tenant_id: str = "default"
    is_active: bool = True

    def to_actor(self) -> Actor:
        return Actor(
            actor_id=self.user_id,
            actor_type="user",
            role=self.role,
            tenant_id=self.tenant_id,
            username=self.username,
        )


@dataclass
class SessionRecord:
    token_hash: str
    actor: Actor
    csrf_token: str
    expires_at: float
    revoked: bool = False
    last_seen_at: float | None = None
    max_expires_at: float | None = None


_DUMMY_HASH: str | None = None


def _get_dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("dummy-timing-equalizer-never-matches-000")
    return _DUMMY_HASH


class AuthService:
    """Server-side user & session registry (in-memory for tests, PostgreSQL for runtime)."""

    def __init__(
        self,
        *,
        session_ttl_seconds: int = 3600,
        idle_timeout_seconds: int = 1800,
        absolute_ttl_seconds: int = 28800,
        max_concurrent_sessions: int = 5,
        user_store: Any | None = None,
        session_store: Any | None = None,
        require_argon2: bool = False,
    ) -> None:
        if require_argon2:
            assert_argon2_available()
        self._ttl = session_ttl_seconds
        self._idle_timeout = idle_timeout_seconds
        self._absolute_ttl = absolute_ttl_seconds
        self._max_concurrent = max_concurrent_sessions
        self._user_store = user_store
        self._session_store = session_store
        self._require_argon2 = require_argon2
        self._users_by_name: dict[str, UserRecord] = {}
        self._sessions: dict[str, SessionRecord] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def create_user(
        self,
        *,
        username: str,
        password: str,
        role: Role,
        tenant_id: str = "default",
        user_id: str | None = None,
    ) -> UserRecord:
        clean = username.strip().lower()
        if not clean:
            raise ValueError("username must not be empty")
        pw_hash = hash_password(password, require_argon2=self._require_argon2)
        record = UserRecord(
            user_id=user_id or str(uuid4()),
            username=clean,
            password_hash=pw_hash,
            role=role,
            tenant_id=tenant_id,
        )
        if self._user_store is not None:
            return self._user_store.create_user(record)
        with self._lock:
            if clean in self._users_by_name:
                raise ValueError(f"User {clean!r} already exists")
            self._users_by_name[clean] = record
        return record

    def authenticate(self, username: str, password: str) -> tuple[str, SessionRecord] | None:
        clean = username.strip().lower()
        if self._user_store is not None:
            user = self._user_store.get_user_by_username(clean)
        else:
            with self._lock:
                user = self._users_by_name.get(clean)
        if user is None or not user.is_active:
            # Equalize timing to mitigate username enumeration.
            verify_password(password, _get_dummy_hash())
            return None
        if not verify_password(password, user.password_hash):
            return None

        now = time.time()
        raw_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(24)
        session = SessionRecord(
            token_hash=self._hash_token(raw_token),
            actor=user.to_actor(),
            csrf_token=csrf_token,
            expires_at=now + self._ttl,
            last_seen_at=now,
            max_expires_at=now + self._absolute_ttl,
        )
        if self._session_store is not None:
            self._session_store.save_session(session)
            if hasattr(self._session_store, "enforce_concurrent_session_limit"):
                self._session_store.enforce_concurrent_session_limit(
                    user.user_id, self._max_concurrent
                )
        else:
            with self._lock:
                self._sessions[session.token_hash] = session
                active = [
                    s
                    for s in self._sessions.values()
                    if s.actor.actor_id == user.user_id and not s.revoked
                ]
                if len(active) > self._max_concurrent:
                    active.sort(key=lambda s: s.last_seen_at or 0.0)
                    for old in active[: len(active) - self._max_concurrent]:
                        old.revoked = True
        return raw_token, session

    def resolve_session(self, raw_token: str | None) -> SessionRecord | None:
        if not raw_token:
            return None
        token_hash = self._hash_token(raw_token)
        now = time.time()
        if self._session_store is not None:
            session = self._session_store.get_session(token_hash)
            if session is None or session.revoked:
                return None
            abs_exp = session.max_expires_at or session.expires_at
            idle_exp = (session.last_seen_at or now) + self._idle_timeout
            if now >= session.expires_at or now >= abs_exp or now >= idle_exp:
                self._session_store.revoke_session(token_hash)
                return None
            if hasattr(self._session_store, "touch_session"):
                self._session_store.touch_session(token_hash)
            session.last_seen_at = now
            return session

        with self._lock:
            session = self._sessions.get(token_hash)
            if session is None or session.revoked:
                return None
            abs_exp = session.max_expires_at or session.expires_at
            idle_exp = (session.last_seen_at or now) + self._idle_timeout
            if now >= session.expires_at or now >= abs_exp or now >= idle_exp:
                session.revoked = True
                return None
            session.last_seen_at = now
            return session

    def revoke_session(self, raw_token: str | None) -> bool:
        if not raw_token:
            return False
        token_hash = self._hash_token(raw_token)
        if self._session_store is not None:
            return bool(self._session_store.revoke_session(token_hash))
        with self._lock:
            session = self._sessions.get(token_hash)
            if session is None:
                return False
            session.revoked = True
            return True

    def verify_csrf(self, session: SessionRecord, header_token: str | None) -> bool:
        if not header_token:
            return False
        return hmac.compare_digest(session.csrf_token, header_token)


def require_role(actor: Actor | None, min_role: Role) -> Actor:
    """Deny-by-default server-side RBAC check."""
    if actor is None:
        raise PermissionError("Authentication required")
    if actor.role not in ROLE_RANK or ROLE_RANK[actor.role] < ROLE_RANK[min_role]:
        raise PermissionError(
            f"Role {actor.role.value!r} lacks required permission {min_role.value!r}"
        )
    return actor


def require_tenant_access(
    actor: Actor,
    *,
    resource_tenant_id: str,
    resource_owner_id: str | None = None,
) -> None:
    """Enforce tenant isolation and viewer owner-scoping server-side."""
    if actor.role == Role.ADMIN:
        return
    if actor.tenant_id != resource_tenant_id:
        raise PermissionError("Cross-tenant access denied")
    if (
        actor.role == Role.VIEWER
        and resource_owner_id is not None
        and resource_owner_id != actor.actor_id
    ):
        raise PermissionError("Viewer access is restricted to owned resources")
