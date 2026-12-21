"""Independent immutable/WORM checkpoint storage abstraction.

- `LocalWormTestAdapter` simulates WORM semantics locally (write-once refusal,
  retention lock metadata, sequence-gap detection). It is NOT a substitute for
  an off-host cloud WORM store (e.g., S3 Object Lock Compliance Mode).
- `S3ObjectLockWormAdapter` defines the production contract and fails closed
  until external bucket/account credentials are configured.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict


class WormStorageError(RuntimeError):
    """Raised on overwrite attempts, retention violations, or WORM misconfiguration."""


class StoredWormObject(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int
    checkpoint_id: str
    sha256: str
    retain_until: str
    payload: dict


class ImmutableCheckpointStore(Protocol):
    def put_checkpoint(
        self,
        *,
        sequence: int,
        checkpoint_id: str,
        payload: dict,
        retention_days: int = 2555,
    ) -> StoredWormObject: ...

    def list_checkpoints(self) -> list[StoredWormObject]: ...
    def detect_sequence_gaps(self) -> list[int]: ...


class LocalWormTestAdapter:
    """Local write-once test adapter (demonstrates contract; NOT off-host WORM)."""

    def __init__(self, root_dir: Path) -> None:
        self._root = root_dir
        self._root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, sequence: int, checkpoint_id: str) -> Path:
        safe_id = "".join(ch for ch in checkpoint_id if ch.isalnum() or ch in {"-", "_"})
        if not safe_id:
            raise WormStorageError("Invalid checkpoint_id")
        return self._root / f"seq_{sequence:012d}_{safe_id}.json"

    def put_checkpoint(
        self,
        *,
        sequence: int,
        checkpoint_id: str,
        payload: dict,
        retention_days: int = 2555,
    ) -> StoredWormObject:
        target = self._path_for(sequence, checkpoint_id)
        if target.exists():
            raise WormStorageError(
                f"WORM violation: checkpoint {sequence}/{checkpoint_id} already exists"
            )
        retain_until = (
            datetime.now(timezone.utc) + timedelta(days=max(1, retention_days))
        ).isoformat()
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        obj = StoredWormObject(
            sequence=sequence,
            checkpoint_id=checkpoint_id,
            sha256=digest,
            retain_until=retain_until,
            payload=payload,
        )
        # Exclusive create ('x') prevents race overwrites.
        with target.open("x", encoding="utf-8") as handle:
            handle.write(obj.model_dump_json(indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        return obj

    def list_checkpoints(self) -> list[StoredWormObject]:
        items = [
            StoredWormObject.model_validate_json(path.read_text(encoding="utf-8"))
            for path in sorted(self._root.glob("seq_*.json"))
        ]
        items.sort(key=lambda o: o.sequence)
        return items

    def detect_sequence_gaps(self) -> list[int]:
        items = self.list_checkpoints()
        if not items:
            return []
        present = {o.sequence for o in items}
        return [seq for seq in range(items[0].sequence, items[-1].sequence + 1) if seq not in present]


class S3ObjectLockWormAdapter:
    """Production WORM boundary (S3 Object Lock Compliance Mode in separate account)."""

    def __init__(self, bucket: str | None = None, region: str | None = None) -> None:
        self._bucket = bucket
        self._region = region

    def _fail(self) -> None:
        raise WormStorageError(
            "S3 Object Lock WORM storage is not configured in this local environment. "
            "Configure a separate security account bucket with Object Lock Compliance Mode."
        )

    def put_checkpoint(
        self,
        *,
        sequence: int,
        checkpoint_id: str,
        payload: dict,
        retention_days: int = 2555,
    ) -> StoredWormObject:
        self._fail()
        raise AssertionError

    def list_checkpoints(self) -> list[StoredWormObject]:
        self._fail()
        raise AssertionError

    def detect_sequence_gaps(self) -> list[int]:
        self._fail()
        raise AssertionError
