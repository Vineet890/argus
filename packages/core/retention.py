"""Safe retention cleanup helper (never deletes audit or governance history)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

# Policy defaults documented in docs/DATABASE_ARCHITECTURE.md.
DEFAULT_CHECKPOINT_RETENTION_DAYS = 30
IMMUTABLE_RETENTION_TABLES = frozenset(
    {
        "audit_events",
        "audit_checkpoints",
        "approval_actions",
        "policy_versions",
        "calculation_runs",
    }
)


def run_safe_retention(
    *,
    session_store: Any | None = None,
    checkpointer: Any | None = None,
    checkpoint_retention_days: int = DEFAULT_CHECKPOINT_RETENTION_DAYS,
) -> dict[str, int]:
    """Prune expired/revoked sessions and obsolete workflow checkpoints only."""
    if checkpoint_retention_days < 1:
        raise ValueError("checkpoint_retention_days must be >= 1")
    cutoff = (
        datetime.now(timezone.utc) - timedelta(days=checkpoint_retention_days)
    ).isoformat()

    pruned_sessions = 0
    if session_store is not None and hasattr(session_store, "prune_expired_sessions"):
        pruned_sessions = int(session_store.prune_expired_sessions())

    pruned_checkpoints = 0
    if checkpointer is not None and hasattr(checkpointer, "prune_before"):
        pruned_checkpoints = int(checkpointer.prune_before(cutoff))

    return {
        "pruned_sessions": pruned_sessions,
        "pruned_checkpoints": pruned_checkpoints,
    }
