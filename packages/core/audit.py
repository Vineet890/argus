"""Tamper-evident SHA-256 hash-chained audit ledger with external checkpoint signing.

NOTE: A hash chain is *tamper-evident*, not *tamper-proof*. External signed
checkpoints (using a signing key held outside the writable database) are needed
to detect full-history rewrites.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

GENESIS_HASH = "0" * 64
AUDIT_SCHEMA_VERSION = "2.0"


def canonical_json(data: Any) -> str:
    def _default(obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return format(obj, "f")
        if isinstance(obj, datetime):
            dt = obj if obj.tzinfo is not None else obj.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
        if isinstance(obj, StrEnum):
            return obj.value
        raise TypeError(f"Unsupported type in canonical JSON: {type(obj).__name__}")

    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_default,
    )


def fingerprint(data: Any) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


class AuditRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid4()))
    sequence: int
    occurred_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    actor_type: Literal["system", "user", "service", "mcp_client"] = "system"
    actor_id: str = "system"
    investigation_id: str | None = None
    correlation_id: str | None = None
    event_type: str = "investigation.recorded"
    schema_version: str = AUDIT_SCHEMA_VERSION
    payload: dict[str, Any]
    payload_hash: str = ""
    prev_hash: str
    record_hash: str
    key_id: str | None = None
    signature: str | None = None


class AuditCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checkpoint_id: str = Field(default_factory=lambda: str(uuid4()))
    sequence: int
    record_hash: str
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    key_id: str
    signature: str


class AuditVerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    record_count: int
    head_sequence: int | None = None
    head_hash: str | None = None
    first_failing_sequence: int | None = None
    expected_hash: str | None = None
    actual_hash: str | None = None
    error: str | None = None
    checkpoint_verified: bool | None = None


def _envelope_body(
    *,
    sequence: int,
    payload: dict[str, Any],
    prev_hash: str,
    schema_version: str,
) -> dict[str, Any]:
    if schema_version == "1.0":
        return {"sequence": sequence, "payload": payload, "prev_hash": prev_hash}
    return {
        "schema_version": schema_version,
        "sequence": sequence,
        "payload": payload,
        "prev_hash": prev_hash,
    }


def sign_checkpoint(
    *,
    sequence: int,
    record_hash: str,
    key_id: str,
    secret_key: str,
) -> AuditCheckpoint:
    message = f"{sequence}|{record_hash}|{key_id}".encode("utf-8")
    sig = hmac.new(secret_key.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return AuditCheckpoint(
        sequence=sequence,
        record_hash=record_hash,
        key_id=key_id,
        signature=sig,
    )


def verify_checkpoint(
    checkpoint: AuditCheckpoint,
    records: list[AuditRecord],
    keyring: dict[str, str],
) -> tuple[bool, str | None]:
    secret = keyring.get(checkpoint.key_id)
    if not secret:
        return False, f"Unknown signing key_id: {checkpoint.key_id}"
    message = (
        f"{checkpoint.sequence}|{checkpoint.record_hash}|{checkpoint.key_id}".encode(
            "utf-8"
        )
    )
    expected_sig = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_sig, checkpoint.signature):
        return False, "Checkpoint signature verification failed"
    matching = [r for r in records if r.sequence == checkpoint.sequence]
    if not matching:
        return False, f"Checkpoint sequence {checkpoint.sequence} not found in audit log"
    if matching[0].record_hash != checkpoint.record_hash:
        return False, (
            f"Checkpoint hash mismatch at sequence {checkpoint.sequence}"
        )
    return True, None


class AuditStore(Protocol):
    def append(
        self,
        payload: dict[str, Any],
        *,
        actor_type: Literal["system", "user", "service", "mcp_client"] = "system",
        actor_id: str = "system",
        investigation_id: str | None = None,
        correlation_id: str | None = None,
        event_type: str = "investigation.recorded",
    ) -> AuditRecord: ...

    def list_records(self, offset: int = 0, limit: int = 100) -> list[AuditRecord]: ...
    def verify_detailed(
        self,
        *,
        checkpoint: AuditCheckpoint | None = None,
        keyring: dict[str, str] | None = None,
    ) -> AuditVerificationResult: ...


def verify_records(
    records: list[AuditRecord],
    *,
    checkpoint: AuditCheckpoint | None = None,
    keyring: dict[str, str] | None = None,
) -> AuditVerificationResult:
    if not records:
        if checkpoint is not None:
            return AuditVerificationResult(
                valid=False,
                record_count=0,
                error="External checkpoint supplied but audit log is empty",
                checkpoint_verified=False,
            )
        return AuditVerificationResult(valid=True, record_count=0)

    prev_hash = GENESIS_HASH
    seen_ids: set[str] = set()
    seen_seqs: set[int] = set()

    for index, record in enumerate(records):
        if record.event_id in seen_ids:
            return AuditVerificationResult(
                valid=False,
                record_count=len(records),
                first_failing_sequence=record.sequence,
                error=f"Duplicate event_id detected at sequence {record.sequence}",
            )
        seen_ids.add(record.event_id)

        if record.sequence in seen_seqs or record.sequence != index:
            return AuditVerificationResult(
                valid=False,
                record_count=len(records),
                first_failing_sequence=record.sequence,
                error=f"Sequence gap or duplicate: expected {index}, got {record.sequence}",
            )
        seen_seqs.add(record.sequence)

        if record.schema_version not in {"1.0", AUDIT_SCHEMA_VERSION}:
            return AuditVerificationResult(
                valid=False,
                record_count=len(records),
                first_failing_sequence=record.sequence,
                error=f"Unsupported schema_version: {record.schema_version}",
            )

        if record.prev_hash != prev_hash:
            return AuditVerificationResult(
                valid=False,
                record_count=len(records),
                first_failing_sequence=record.sequence,
                expected_hash=prev_hash,
                actual_hash=record.prev_hash,
                error="Previous hash linkage mismatch",
            )

        if record.payload_hash and fingerprint(record.payload) != record.payload_hash:
            return AuditVerificationResult(
                valid=False,
                record_count=len(records),
                first_failing_sequence=record.sequence,
                expected_hash=record.payload_hash,
                actual_hash=fingerprint(record.payload),
                error="Payload hash mismatch",
            )

        expected = fingerprint(
            _envelope_body(
                sequence=record.sequence,
                payload=record.payload,
                prev_hash=record.prev_hash,
                schema_version=record.schema_version,
            )
        )
        if expected != record.record_hash:
            return AuditVerificationResult(
                valid=False,
                record_count=len(records),
                first_failing_sequence=record.sequence,
                expected_hash=expected,
                actual_hash=record.record_hash,
                error="Record hash mismatch",
            )
        prev_hash = record.record_hash

    cp_verified: bool | None = None
    if checkpoint is not None:
        ok, err = verify_checkpoint(checkpoint, records, keyring or {})
        cp_verified = ok
        if not ok:
            return AuditVerificationResult(
                valid=False,
                record_count=len(records),
                head_sequence=records[-1].sequence,
                head_hash=records[-1].record_hash,
                first_failing_sequence=checkpoint.sequence,
                error=err,
                checkpoint_verified=False,
            )

    return AuditVerificationResult(
        valid=True,
        record_count=len(records),
        head_sequence=records[-1].sequence,
        head_hash=records[-1].record_hash,
        checkpoint_verified=cp_verified,
    )


class AuditLog:
    """Thread-safe in-memory tamper-evident SHA-256 hash-chained log."""

    def __init__(self) -> None:
        self._records: list[AuditRecord] = []
        self._lock = threading.Lock()

    @property
    def records(self) -> list[AuditRecord]:
        with self._lock:
            return list(self._records)

    def append(
        self,
        payload: dict[str, Any],
        *,
        actor_type: Literal["system", "user", "service", "mcp_client"] = "system",
        actor_id: str = "system",
        investigation_id: str | None = None,
        correlation_id: str | None = None,
        event_type: str = "investigation.recorded",
    ) -> AuditRecord:
        with self._lock:
            sequence = len(self._records)
            prev_hash = self._records[-1].record_hash if self._records else GENESIS_HASH
            body = _envelope_body(
                sequence=sequence,
                payload=payload,
                prev_hash=prev_hash,
                schema_version=AUDIT_SCHEMA_VERSION,
            )
            record = AuditRecord(
                sequence=sequence,
                actor_type=actor_type,
                actor_id=actor_id,
                investigation_id=investigation_id,
                correlation_id=correlation_id,
                event_type=event_type,
                schema_version=AUDIT_SCHEMA_VERSION,
                payload=payload,
                payload_hash=fingerprint(payload),
                prev_hash=prev_hash,
                record_hash=fingerprint(body),
            )
            self._records.append(record)
            return record

    def list_records(self, offset: int = 0, limit: int = 100) -> list[AuditRecord]:
        bounded = max(1, min(limit, 500))
        with self._lock:
            return list(self._records[offset : offset + bounded])

    def verify_detailed(
        self,
        *,
        checkpoint: AuditCheckpoint | None = None,
        keyring: dict[str, str] | None = None,
    ) -> AuditVerificationResult:
        with self._lock:
            snapshot = list(self._records)
        return verify_records(snapshot, checkpoint=checkpoint, keyring=keyring)

    def verify(self) -> bool:
        return self.verify_detailed().valid


class PostgresAuditStore:
    """Transactional Postgres append-only audit store serialized via audit_chain_head."""

    def append(
        self,
        payload: dict[str, Any],
        *,
        actor_type: Literal["system", "user", "service", "mcp_client"] = "system",
        actor_id: str = "system",
        investigation_id: str | None = None,
        correlation_id: str | None = None,
        event_type: str = "investigation.recorded",
        conn: Any | None = None,
    ) -> AuditRecord:
        from psycopg.types.json import Jsonb

        from packages.db.connection import pooled_connection

        def _write(active_conn: Any) -> AuditRecord:
            with active_conn.cursor() as cur:
                # Single-row lock serializes concurrent appends to prevent chain forks.
                cur.execute(
                    "SELECT last_sequence, last_hash FROM audit_chain_head "
                    "WHERE id = 1 FOR UPDATE"
                )
                head = cur.fetchone()
                if head is None:
                    sequence = 0
                    prev_hash = GENESIS_HASH
                    cur.execute(
                        "INSERT INTO audit_chain_head (id, last_sequence, last_hash) "
                        "VALUES (1, %s, %s)",
                        (-1, GENESIS_HASH),
                    )
                else:
                    last_seq, last_hash = head
                    sequence = last_seq + 1
                    prev_hash = last_hash

                body = _envelope_body(
                    sequence=sequence,
                    payload=payload,
                    prev_hash=prev_hash,
                    schema_version=AUDIT_SCHEMA_VERSION,
                )
                record = AuditRecord(
                    sequence=sequence,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    investigation_id=investigation_id,
                    correlation_id=correlation_id,
                    event_type=event_type,
                    schema_version=AUDIT_SCHEMA_VERSION,
                    payload=payload,
                    payload_hash=fingerprint(payload),
                    prev_hash=prev_hash,
                    record_hash=fingerprint(body),
                )
                cur.execute(
                    """
                    INSERT INTO audit_events (
                        sequence_number, event_id, occurred_at, actor_type, actor_id,
                        investigation_id, correlation_id, event_type, schema_version,
                        payload_json, payload_hash, previous_hash, event_hash
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        record.sequence,
                        record.event_id,
                        record.occurred_at,
                        record.actor_type,
                        record.actor_id,
                        record.investigation_id,
                        record.correlation_id,
                        record.event_type,
                        record.schema_version,
                        Jsonb(record.payload),
                        record.payload_hash,
                        record.prev_hash,
                        record.record_hash,
                    ),
                )
                cur.execute(
                    "UPDATE audit_chain_head SET last_sequence = %s, last_hash = %s, "
                    "updated_at = now() WHERE id = 1",
                    (record.sequence, record.record_hash),
                )
                return record

        if conn is not None:
            return _write(conn)
        with pooled_connection() as pooled:
            with pooled:
                return _write(pooled)

    def list_records(self, offset: int = 0, limit: int = 100) -> list[AuditRecord]:
        from packages.db.connection import pooled_connection

        bounded = max(1, min(limit, 500))
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT sequence_number, event_id, occurred_at, actor_type, actor_id,
                           investigation_id, correlation_id, event_type, schema_version,
                           payload_json, payload_hash, previous_hash, event_hash,
                           key_id, signature
                    FROM audit_events
                    ORDER BY sequence_number ASC
                    OFFSET %s LIMIT %s
                    """,
                    (max(0, offset), bounded),
                )
                return [
                    AuditRecord(
                        sequence=row[0],
                        event_id=str(row[1]),
                        occurred_at=row[2].isoformat()
                        if isinstance(row[2], datetime)
                        else str(row[2]),
                        actor_type=row[3],
                        actor_id=row[4],
                        investigation_id=row[5],
                        correlation_id=row[6],
                        event_type=row[7],
                        schema_version=row[8],
                        payload=row[9],
                        payload_hash=row[10],
                        prev_hash=row[11],
                        record_hash=row[12],
                        key_id=row[13],
                        signature=row[14],
                    )
                    for row in cur.fetchall()
                ]

    def verify_detailed(
        self,
        *,
        checkpoint: AuditCheckpoint | None = None,
        keyring: dict[str, str] | None = None,
    ) -> AuditVerificationResult:
        """Stream verification in bounded batches (keeps RAM usage low on large logs)."""
        from packages.db.connection import pooled_connection

        batch_size = 200
        offset = 0
        prev_hash = GENESIS_HASH
        count = 0
        head_seq: int | None = None
        head_hash: str | None = None
        cp_target_hash: str | None = None

        while True:
            with pooled_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT sequence_number, event_id, occurred_at, actor_type, actor_id,
                               investigation_id, correlation_id, event_type, schema_version,
                               payload_json, payload_hash, previous_hash, event_hash,
                               key_id, signature
                        FROM audit_events
                        ORDER BY sequence_number ASC
                        OFFSET %s LIMIT %s
                        """,
                        (offset, batch_size),
                    )
                    rows = cur.fetchall()
            if not rows:
                break
            for row in rows:
                rec = AuditRecord(
                    sequence=row[0],
                    event_id=str(row[1]),
                    occurred_at=row[2].isoformat()
                    if isinstance(row[2], datetime)
                    else str(row[2]),
                    actor_type=row[3],
                    actor_id=row[4],
                    investigation_id=row[5],
                    correlation_id=row[6],
                    event_type=row[7],
                    schema_version=row[8],
                    payload=row[9],
                    payload_hash=row[10],
                    prev_hash=row[11],
                    record_hash=row[12],
                    key_id=row[13],
                    signature=row[14],
                )
                if rec.sequence != count:
                    return AuditVerificationResult(
                        valid=False,
                        record_count=count,
                        first_failing_sequence=rec.sequence,
                        error=f"Sequence gap or duplicate: expected {count}, got {rec.sequence}",
                    )
                if rec.prev_hash != prev_hash:
                    return AuditVerificationResult(
                        valid=False,
                        record_count=count,
                        first_failing_sequence=rec.sequence,
                        expected_hash=prev_hash,
                        actual_hash=rec.prev_hash,
                        error="Previous hash linkage mismatch",
                    )
                if rec.payload_hash and fingerprint(rec.payload) != rec.payload_hash:
                    return AuditVerificationResult(
                        valid=False,
                        record_count=count,
                        first_failing_sequence=rec.sequence,
                        expected_hash=rec.payload_hash,
                        actual_hash=fingerprint(rec.payload),
                        error="Payload hash mismatch",
                    )
                expected = fingerprint(
                    _envelope_body(
                        sequence=rec.sequence,
                        payload=rec.payload,
                        prev_hash=rec.prev_hash,
                        schema_version=rec.schema_version,
                    )
                )
                if expected != rec.record_hash:
                    return AuditVerificationResult(
                        valid=False,
                        record_count=count,
                        first_failing_sequence=rec.sequence,
                        expected_hash=expected,
                        actual_hash=rec.record_hash,
                        error="Record hash mismatch",
                    )
                if checkpoint is not None and rec.sequence == checkpoint.sequence:
                    cp_target_hash = rec.record_hash
                prev_hash = rec.record_hash
                head_seq = rec.sequence
                head_hash = rec.record_hash
                count += 1
            offset += len(rows)
            if len(rows) < batch_size:
                break

        cp_verified: bool | None = None
        if checkpoint is not None:
            secret = (keyring or {}).get(checkpoint.key_id)
            if not secret:
                return AuditVerificationResult(
                    valid=False,
                    record_count=count,
                    head_sequence=head_seq,
                    head_hash=head_hash,
                    first_failing_sequence=checkpoint.sequence,
                    error=f"Unknown signing key_id: {checkpoint.key_id}",
                    checkpoint_verified=False,
                )
            message = f"{checkpoint.sequence}|{checkpoint.record_hash}|{checkpoint.key_id}".encode("utf-8")
            expected_sig = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, checkpoint.signature):
                return AuditVerificationResult(
                    valid=False,
                    record_count=count,
                    head_sequence=head_seq,
                    head_hash=head_hash,
                    first_failing_sequence=checkpoint.sequence,
                    error="Checkpoint signature verification failed",
                    checkpoint_verified=False,
                )
            if cp_target_hash is None or cp_target_hash != checkpoint.record_hash:
                return AuditVerificationResult(
                    valid=False,
                    record_count=count,
                    head_sequence=head_seq,
                    head_hash=head_hash,
                    first_failing_sequence=checkpoint.sequence,
                    error=f"Checkpoint hash mismatch at sequence {checkpoint.sequence}",
                    checkpoint_verified=False,
                )
            cp_verified = True

        return AuditVerificationResult(
            valid=True,
            record_count=count,
            head_sequence=head_seq,
            head_hash=head_hash,
            checkpoint_verified=cp_verified,
        )
