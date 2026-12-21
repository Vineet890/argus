"""Independent external signed audit checkpoint exporter & verifier.

Supports BOTH:
- **Ed25519 asymmetric signing** (preferred for independent verification: only
  the public key is distributed to auditors; private key stays isolated in
  KMS/HSM or external signing host).
- **HMAC-SHA256** (legacy symmetric mode retained for backwards compatibility).

Security model:
- A checkpoint row stored *inside* the same writable PostgreSQL database is NOT
  externally immutable. Export checkpoints to a separate trust domain (WORM
  object store, separate host, or transparency log).
"""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from pydantic import BaseModel, ConfigDict, Field

from packages.core.audit import (
    AuditCheckpoint,
    AuditStore,
    AuditVerificationResult,
    sign_checkpoint,
)


class Ed25519Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checkpoint_id: str = Field(default_factory=lambda: str(uuid4()))
    algorithm: str = "ed25519"
    sequence: int
    record_hash: str
    key_id: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    signature_b64: str


def _ed25519_message(sequence: int, record_hash: str, key_id: str, created_at: str) -> bytes:
    return f"ed25519|v1|{sequence}|{record_hash}|{key_id}|{created_at}".encode()


def generate_ed25519_keypair_pem() -> tuple[bytes, bytes]:
    """Generate an Ed25519 (private_pem, public_pem) pair."""
    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def sign_checkpoint_ed25519(
    *,
    sequence: int,
    record_hash: str,
    key_id: str,
    private_key_pem: bytes,
    created_at: str | None = None,
) -> Ed25519Checkpoint:
    key = serialization.load_pem_private_key(private_key_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Expected an Ed25519 private key")
    ts = created_at or datetime.now(timezone.utc).isoformat()
    sig = key.sign(_ed25519_message(sequence, record_hash, key_id, ts))
    return Ed25519Checkpoint(
        sequence=sequence,
        record_hash=record_hash,
        key_id=key_id,
        created_at=ts,
        signature_b64=base64.b64encode(sig).decode("ascii"),
    )


def verify_checkpoint_ed25519(
    checkpoint: Ed25519Checkpoint,
    audit_store: AuditStore,
    public_keyring: dict[str, bytes],
) -> AuditVerificationResult:
    """Verify Ed25519 checkpoint using ONLY the public key (zero signing privilege)."""
    pub_pem = public_keyring.get(checkpoint.key_id)
    if not pub_pem:
        return AuditVerificationResult(
            valid=False,
            record_count=0,
            first_failing_sequence=checkpoint.sequence,
            error=f"Unknown Ed25519 key_id: {checkpoint.key_id}",
            checkpoint_verified=False,
        )
    pub_key = serialization.load_pem_public_key(pub_pem)
    if not isinstance(pub_key, Ed25519PublicKey):
        return AuditVerificationResult(
            valid=False,
            record_count=0,
            first_failing_sequence=checkpoint.sequence,
            error="Invalid Ed25519 public key type",
            checkpoint_verified=False,
        )
    try:
        sig = base64.b64decode(checkpoint.signature_b64.encode("ascii"))
        pub_key.verify(
            sig,
            _ed25519_message(
                checkpoint.sequence,
                checkpoint.record_hash,
                checkpoint.key_id,
                checkpoint.created_at,
            ),
        )
    except (InvalidSignature, ValueError):
        return AuditVerificationResult(
            valid=False,
            record_count=0,
            first_failing_sequence=checkpoint.sequence,
            error="Ed25519 checkpoint signature verification failed",
            checkpoint_verified=False,
        )

    chain_res = audit_store.verify_detailed()
    if not chain_res.valid:
        return AuditVerificationResult(
            valid=False,
            record_count=chain_res.record_count,
            head_sequence=chain_res.head_sequence,
            head_hash=chain_res.head_hash,
            first_failing_sequence=chain_res.first_failing_sequence,
            error=chain_res.error,
            checkpoint_verified=False,
        )

    # Confirm exact sequence/hash linkage in the live chain.
    target = None
    offset = 0
    while True:
        batch = audit_store.list_records(offset=offset, limit=200)
        if not batch:
            break
        for rec in batch:
            if rec.sequence == checkpoint.sequence:
                target = rec
                break
        if target is not None or len(batch) < 200:
            break
        offset += len(batch)

    if target is None or target.record_hash != checkpoint.record_hash:
        return AuditVerificationResult(
            valid=False,
            record_count=chain_res.record_count,
            head_sequence=chain_res.head_sequence,
            head_hash=chain_res.head_hash,
            first_failing_sequence=checkpoint.sequence,
            error=f"Ed25519 checkpoint hash mismatch at sequence {checkpoint.sequence}",
            checkpoint_verified=False,
        )

    return AuditVerificationResult(
        valid=True,
        record_count=chain_res.record_count,
        head_sequence=chain_res.head_sequence,
        head_hash=chain_res.head_hash,
        checkpoint_verified=True,
    )


def export_checkpoint_file(
    checkpoint: AuditCheckpoint | Ed25519Checkpoint,
    export_path: Path,
) -> Path:
    """Append a signed checkpoint record to an external JSONL file (never stores private keys)."""
    export_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(checkpoint.model_dump(mode="json"), sort_keys=True) + "\n"
    with export_path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())
    return export_path


def load_exported_checkpoints(export_path: Path) -> list[AuditCheckpoint]:
    if not export_path.exists():
        return []
    items: list[AuditCheckpoint] = []
    for raw in export_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        items.append(AuditCheckpoint.model_validate(json.loads(line)))
    return items


def sign_and_export_latest(
    audit_store: AuditStore,
    *,
    export_path: Path,
    key_id: str,
    secret_key: str,
) -> AuditCheckpoint:
    """HMAC-SHA256 export helper (retained for backwards compatibility)."""
    verification = audit_store.verify_detailed()
    if (
        not verification.valid
        or verification.head_sequence is None
        or verification.head_hash is None
    ):
        raise RuntimeError(
            f"Refusing to sign checkpoint for invalid or empty audit chain: {verification.error}"
        )
    cp = sign_checkpoint(
        sequence=verification.head_sequence,
        record_hash=verification.head_hash,
        key_id=key_id,
        secret_key=secret_key,
    )
    export_checkpoint_file(cp, export_path)
    return cp


def sign_and_export_ed25519(
    audit_store: AuditStore,
    *,
    export_path: Path,
    key_id: str,
    private_key_pem: bytes,
) -> Ed25519Checkpoint:
    """Verify current chain head, sign with Ed25519 private key, and export externally."""
    verification = audit_store.verify_detailed()
    if (
        not verification.valid
        or verification.head_sequence is None
        or verification.head_hash is None
    ):
        raise RuntimeError(
            f"Refusing to sign checkpoint for invalid or empty audit chain: {verification.error}"
        )
    cp = sign_checkpoint_ed25519(
        sequence=verification.head_sequence,
        record_hash=verification.head_hash,
        key_id=key_id,
        private_key_pem=private_key_pem,
    )
    export_checkpoint_file(cp, export_path)
    return cp


def verify_against_external_file(
    audit_store: AuditStore,
    *,
    export_path: Path,
    keyring: dict[str, str],
) -> AuditVerificationResult:
    checkpoints = load_exported_checkpoints(export_path)
    if not checkpoints:
        return AuditVerificationResult(
            valid=False,
            record_count=0,
            error=f"No external checkpoints found at {export_path}",
            checkpoint_verified=False,
        )
    latest = max(checkpoints, key=lambda c: c.sequence)
    return audit_store.verify_detailed(checkpoint=latest, keyring=keyring)
