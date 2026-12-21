"""Enterprise multi-tenancy quotas, scoped cache keys, and Postgres RLS context helper."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TenantQuotaExceeded(PermissionError):
    """Raised when a tenant exceeds its configured request, job, or daily quota."""


class TenantQuota(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str
    requests_per_minute: int = Field(default=120, ge=1, le=10000)
    max_investigations_per_day: int = Field(default=100, ge=1, le=10000)
    max_concurrent_jobs: int = Field(default=2, ge=1, le=20)
    max_positions_per_portfolio: int = Field(default=200, ge=1, le=2000)


class TenantQuotaManager:
    def __init__(self, default_quota: TenantQuota | None = None) -> None:
        self._default = default_quota or TenantQuota(tenant_id="default")
        self._quotas: dict[str, TenantQuota] = {}
        self._requests: dict[str, deque[float]] = {}
        self._daily_investigations: dict[str, int] = {}
        self._active_jobs: dict[str, int] = {}
        self._lock = threading.Lock()

    def set_quota(self, quota: TenantQuota) -> None:
        with self._lock:
            self._quotas[quota.tenant_id] = quota

    def get_quota(self, tenant_id: str) -> TenantQuota:
        with self._lock:
            return self._quotas.get(tenant_id, self._default)

    def check_request(self, tenant_id: str) -> None:
        quota = self.get_quota(tenant_id)
        now = time.monotonic()
        with self._lock:
            bucket = self._requests.setdefault(tenant_id, deque())
            while bucket and now - bucket[0] >= 60.0:
                bucket.popleft()
            if len(bucket) >= quota.requests_per_minute:
                raise TenantQuotaExceeded(f"Tenant {tenant_id!r} exceeded RPM quota")
            bucket.append(now)

    def consume_investigation(self, tenant_id: str, position_count: int) -> None:
        quota = self.get_quota(tenant_id)
        if position_count > quota.max_positions_per_portfolio:
            raise TenantQuotaExceeded(
                f"Portfolio exceeds tenant position limit ({quota.max_positions_per_portfolio})"
            )
        with self._lock:
            used = self._daily_investigations.get(tenant_id, 0)
            if used >= quota.max_investigations_per_day:
                raise TenantQuotaExceeded(
                    f"Tenant {tenant_id!r} exceeded daily investigation quota"
                )
            self._daily_investigations[tenant_id] = used + 1

    def acquire_job_slot(self, tenant_id: str) -> None:
        quota = self.get_quota(tenant_id)
        with self._lock:
            active = self._active_jobs.get(tenant_id, 0)
            if active >= quota.max_concurrent_jobs:
                raise TenantQuotaExceeded(
                    f"Tenant {tenant_id!r} exceeded concurrent job limit"
                )
            self._active_jobs[tenant_id] = active + 1

    def release_job_slot(self, tenant_id: str) -> None:
        with self._lock:
            self._active_jobs[tenant_id] = max(0, self._active_jobs.get(tenant_id, 0) - 1)


def scoped_cache_key(tenant_id: str, namespace: str, key: str) -> str:
    """Prevent cross-tenant cache collisions."""
    return f"{tenant_id}:{namespace}:{key}"


def set_tenant_context(conn: Any, tenant_id: str) -> None:
    """Set transaction-local tenant context (is_local=true) so pooled connections never leak."""
    if not tenant_id or len(tenant_id) > 64:
        raise ValueError("Invalid tenant_id for database context")
    with conn.cursor() as cur:
        cur.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
