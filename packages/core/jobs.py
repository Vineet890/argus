"""Durable, single-worker bounded async jobs with leases, heartbeats, fencing & recovery.

Delivery semantics: **at-least-once** with idempotent operations (never claims
exactly-once). Crashed/expired-lease RUNNING jobs are reclaimed via
`reclaim_stale_jobs()` into QUEUED (with exponential backoff) or
REQUIRES_RECOVERY once `max_attempts` is exhausted.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from packages.core.auth import require_role, require_tenant_access
from packages.core.contracts import Actor, Role
from packages.core.metrics import METRICS

TERMINAL_STATES = frozenset({"SUCCEEDED", "FAILED", "CANCELLED", "REQUIRES_RECOVERY"})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _append_history(row: dict[str, Any], state: str, detail: str = "") -> list[dict[str, Any]]:
    history = list(row.get("status_history_json") or [])
    history.append(
        {"status": state, "detail": detail, "at": _utc_now().isoformat()}
    )
    return history


class JobManager:
    """Single-worker executor bounded for 16 GB RAM laptops with lease/recovery semantics."""

    def __init__(
        self,
        *,
        store: Any | None = None,
        max_workers: int = 1,
        worker_id: str | None = None,
        lease_seconds: int = 60,
    ) -> None:
        self._store = store
        self._worker_id = worker_id or f"worker-{str(uuid4())[:8]}"
        self._lease_seconds = max(1, lease_seconds)
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="veridict-job"
        )
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._by_key: dict[str, str] = {}

    def submit(
        self,
        actor: Actor,
        *,
        idempotency_key: str,
        request_payload: dict[str, Any],
        runner: Callable[[], dict[str, Any]],
        max_attempts: int = 2,
    ) -> dict[str, Any]:
        require_role(actor, Role.ANALYST)
        scoped_key = f"{actor.tenant_id}:job:{idempotency_key}"
        now_iso = _utc_now().isoformat()
        job: dict[str, Any] = {
            "job_id": str(uuid4()),
            "idempotency_key": scoped_key,
            "owner_id": actor.actor_id,
            "tenant_id": actor.tenant_id,
            "status": "QUEUED",
            "attempts": 0,
            "max_attempts": max(1, min(max_attempts, 3)),
            "request_json": request_payload,
            "result_investigation_id": None,
            "error_code": None,
            "cancel_requested": False,
            "worker_id": None,
            "lease_expires_at": None,
            "heartbeat_at": None,
            "fencing_token": 0,  # nosec B105 -- integer lease counter, not a credential
            "next_retry_at": None,
            "status_history_json": [{"status": "QUEUED", "detail": "submitted", "at": now_iso}],
            "created_at": now_iso,
            "updated_at": now_iso,
        }

        if self._store is not None:
            saved, created = self._store.create_job(job)
            if not created:
                return saved
            job = saved
        else:
            with self._lock:
                existing_id = self._by_key.get(scoped_key)
                if existing_id is not None:
                    return dict(self._jobs[existing_id])
                self._jobs[job["job_id"]] = job
                self._by_key[scoped_key] = job["job_id"]

        METRICS.inc("jobs.submitted")
        self._executor.submit(self._run_job, job["job_id"], runner)
        return dict(job)

    def _get_raw(self, job_id: str) -> dict[str, Any] | None:
        if self._store is not None:
            return self._store.get_job(job_id)
        with self._lock:
            row = self._jobs.get(job_id)
            return dict(row) if row is not None else None

    def _update(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        fields["updated_at"] = _utc_now().isoformat()
        if self._store is not None:
            return self._store.update_job(job_id, **fields)
        with self._lock:
            row = self._jobs.get(job_id)
            if row is None:
                return None
            row.update(fields)
            return dict(row)

    def heartbeat(self, job_id: str, fencing_token: int) -> bool:
        """Renew worker lease only if caller still holds the current fencing token."""
        row = self._get_raw(job_id)
        if row is None or row["status"] != "RUNNING":
            return False
        if int(row.get("fencing_token", 0)) != fencing_token:
            return False
        now = _utc_now()
        self._update(
            job_id,
            heartbeat_at=now.isoformat(),
            lease_expires_at=(now + timedelta(seconds=self._lease_seconds)).isoformat(),
        )
        return True

    def reclaim_stale_jobs(self, *, now: datetime | None = None) -> list[str]:
        """Reclaim RUNNING jobs whose lease expired (crash recovery)."""
        cutoff = now or _utc_now()
        reclaimed: list[str] = []
        with self._lock:
            candidates = list(self._jobs.values())
        for row in candidates:
            if row["status"] != "RUNNING":
                continue
            lease_raw = row.get("lease_expires_at")
            if not lease_raw:
                continue
            lease_dt = datetime.fromisoformat(lease_raw)
            if lease_dt > cutoff:
                continue
            attempts = int(row.get("attempts", 0))
            max_attempts = int(row.get("max_attempts", 2))
            if attempts >= max_attempts:
                new_status = "REQUIRES_RECOVERY"
                next_retry = None
                detail = "lease_expired_dead_letter"
                METRICS.inc("jobs.requires_recovery")
            else:
                backoff_s = min(60, 2 ** attempts)
                new_status = "QUEUED"
                next_retry = (cutoff + timedelta(seconds=backoff_s)).isoformat()
                detail = f"lease_expired_reclaimed_backoff_{backoff_s}s"
                METRICS.inc("jobs.reclaimed")
            if new_status == "REQUIRES_RECOVERY":
                try:
                    from packages.db import notifications as notif

                    notif.emit_notification(
                        tenant_id=row.get("tenant_id", "default"),
                        actor_id=None, event_type="job_recovery",
                        severity="warning",
                        title=f"Job {row['job_id'][:8]} requires recovery",
                        data={"job_id": row["job_id"], "attempts": attempts},
                        dedupe_key=f"job_recovery:{row['job_id']}",
                    )
                except Exception:  # noqa: BLE001 -- fail-open notification boundary
                    pass  # fail-open
            self._update(
                row["job_id"],
                status=new_status,
                worker_id=None,
                lease_expires_at=None,
                next_retry_at=next_retry,
                status_history_json=_append_history(row, new_status, detail),
            )
            reclaimed.append(row["job_id"])
        return reclaimed

    def _run_job(self, job_id: str, runner: Callable[[], dict[str, Any]]) -> None:
        current = self._get_raw(job_id)
        if current is None:
            return
        if current.get("cancel_requested"):
            self._update(
                job_id,
                status="CANCELLED",
                status_history_json=_append_history(current, "CANCELLED", "cancelled_before_start"),
            )
            METRICS.inc("jobs.cancelled")
            return

        max_attempts = int(current.get("max_attempts", 2))
        for attempt in range(1, max_attempts + 1):
            latest = self._get_raw(job_id)
            if latest is None:
                return
            if latest.get("cancel_requested"):
                self._update(
                    job_id,
                    status="CANCELLED",
                    status_history_json=_append_history(latest, "CANCELLED", "cancelled_before_attempt"),
                )
                METRICS.inc("jobs.cancelled")
                return

            now = _utc_now()
            token = int(latest.get("fencing_token", 0)) + 1
            self._update(
                job_id,
                status="RUNNING",
                attempts=attempt,
                worker_id=self._worker_id,
                fencing_token=token,
                heartbeat_at=now.isoformat(),
                lease_expires_at=(now + timedelta(seconds=self._lease_seconds)).isoformat(),
                status_history_json=_append_history(latest, "RUNNING", f"attempt={attempt},fence={token}"),
            )
            try:
                result = runner()
                after = self._get_raw(job_id) or latest
                # Fencing check: reject stale worker completion if another worker reclaimed the job.
                if int(after.get("fencing_token", 0)) != token:
                    METRICS.inc("jobs.fencing_rejected")
                    return
                self._update(
                    job_id,
                    status="SUCCEEDED",
                    result_investigation_id=result.get("investigation_id"),
                    error_code=None,
                    lease_expires_at=None,
                    status_history_json=_append_history(after, "SUCCEEDED", "completed"),
                )
                METRICS.inc("jobs.succeeded")
                return
            except (OSError, RuntimeError, ValueError, KeyError, TimeoutError) as exc:
                after = self._get_raw(job_id) or latest
                if attempt >= max_attempts:
                    self._update(
                        job_id,
                        status="REQUIRES_RECOVERY",
                        error_code=type(exc).__name__,
                        lease_expires_at=None,
                        status_history_json=_append_history(after, "REQUIRES_RECOVERY", type(exc).__name__),
                    )
                    METRICS.inc("jobs.failed")
                    return

    def get(self, actor: Actor, job_id: str) -> dict[str, Any]:
        require_role(actor, Role.VIEWER)
        row = self._get_raw(job_id)
        if row is None:
            raise KeyError(f"Job {job_id!r} not found")
        require_tenant_access(
            actor,
            resource_tenant_id=row["tenant_id"],
            resource_owner_id=row["owner_id"],
        )
        return dict(row)

    def cancel(self, actor: Actor, job_id: str) -> dict[str, Any]:
        require_role(actor, Role.ANALYST)
        row = self.get(actor, job_id)
        if row["status"] in TERMINAL_STATES:
            return row
        new_status = "CANCELLED" if row["status"] == "QUEUED" else row["status"]
        updated = self._update(
            job_id,
            cancel_requested=True,
            status=new_status,
            status_history_json=_append_history(row, new_status, "cancel_requested"),
        )
        METRICS.inc("jobs.cancel_requested")
        return updated or row

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
