"""Durable LangGraph workflow checkpoint storage with secret-key scrubbing."""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from typing import Any

from packages.core.audit import canonical_json

_FORBIDDEN_STATE_KEYS = frozenset(
    {
        "api_key",
        "groq_api_key",
        "password",
        "password_hash",
        "secret",
        "session_token",
        "signing_key",
        "database_url",
        "authorization",
    }
)


def _assert_no_secrets(obj: Any, path: str = "state") -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in _FORBIDDEN_STATE_KEYS:
                raise ValueError(
                    f"Refusing to persist forbidden secret-like key {key!r} at {path}"
                )
            _assert_no_secrets(value, f"{path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_no_secrets(item, f"{path}[{idx}]")


class InMemoryWorkflowCheckpointer:
    """Offline workflow checkpoint store for unit tests and dev mode."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._lock = threading.Lock()

    def save(
        self,
        *,
        thread_id: str,
        checkpoint_id: str,
        graph_version: str,
        payload: dict[str, Any],
        parent_id: str | None = None,
        checkpoint_ns: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> str:
        _assert_no_secrets(payload)
        state_hash = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
        record = {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
            "parent_id": parent_id,
            "graph_version": graph_version,
            "state_hash": state_hash,
            "payload": payload,
            "metadata": metadata or {},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with self._lock:
            self._items[(thread_id, checkpoint_ns, checkpoint_id)] = record
        return state_hash

    def get_latest(self, thread_id: str, checkpoint_ns: str = "") -> dict[str, Any] | None:
        with self._lock:
            matches = [
                v
                for (tid, ns, _), v in self._items.items()
                if tid == thread_id and ns == checkpoint_ns
            ]
        if not matches:
            return None
        return max(matches, key=lambda r: r["created_at"])

    def prune_before(self, cutoff_iso: str) -> int:
        removed = 0
        with self._lock:
            for key in list(self._items.keys()):
                if self._items[key]["created_at"] < cutoff_iso:
                    del self._items[key]
                    removed += 1
        return removed


class PostgresWorkflowCheckpointer:
    """PostgreSQL-backed workflow checkpoint persistence (separate from audit log)."""

    def save(
        self,
        *,
        thread_id: str,
        checkpoint_id: str,
        graph_version: str,
        payload: dict[str, Any],
        parent_id: str | None = None,
        checkpoint_ns: str = "",
        metadata: dict[str, Any] | None = None,
        conn: Any | None = None,
    ) -> str:
        from psycopg.types.json import Jsonb

        from packages.db.connection import pooled_connection

        _assert_no_secrets(payload)
        serialized = canonical_json(payload)
        state_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        safe_payload = json.loads(serialized)

        def _write(active_conn: Any) -> str:
            with active_conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO workflow_checkpoints (
                        thread_id, checkpoint_ns, checkpoint_id, parent_id,
                        graph_version, state_hash, payload_json, metadata_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id) DO NOTHING
                    """,
                    (
                        thread_id,
                        checkpoint_ns,
                        checkpoint_id,
                        parent_id,
                        graph_version,
                        state_hash,
                        Jsonb(safe_payload),
                        Jsonb(metadata or {}),
                    ),
                )
            return state_hash

        if conn is not None:
            return _write(conn)
        with pooled_connection() as pooled:
            with pooled:
                return _write(pooled)

    def get_latest(self, thread_id: str, checkpoint_ns: str = "") -> dict[str, Any] | None:
        from packages.db.connection import pooled_connection

        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT checkpoint_id, parent_id, graph_version, state_hash,
                           payload_json, metadata_json, created_at
                    FROM workflow_checkpoints
                    WHERE thread_id = %s AND checkpoint_ns = %s
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (thread_id, checkpoint_ns),
                )
                row = cur.fetchone()
        if row is None:
            return None
        return {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": row[0],
            "parent_id": row[1],
            "graph_version": row[2],
            "state_hash": row[3],
            "payload": row[4],
            "metadata": row[5],
            "created_at": row[6].isoformat() if isinstance(row[6], datetime) else str(row[6]),
        }

    def prune_before(self, cutoff_iso: str) -> int:
        from packages.db.connection import pooled_connection

        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM workflow_checkpoints WHERE created_at < %s",
                        (cutoff_iso,),
                    )
                    return cur.rowcount
