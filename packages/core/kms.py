"""Cryptographic Key Management Provider abstraction (Local dev vs. External KMS/HSM).

SECURITY NOTICE:
- `LocalDevKeyProvider` is strictly for local development & testing (`is_hsm_backed=False`).
  Never claim local in-memory/file keys provide HSM-level security.
- Production deployments must implement `ExternalKmsProvider` backed by a real
  cloud KMS / HSM (e.g., AWS KMS, GCP Cloud KMS, Azure Key Vault, HashiCorp Vault)
  so private signing keys never reside in ordinary application containers or Postgres.
"""

from __future__ import annotations

import base64
import os
import threading
from datetime import datetime, timezone
from typing import Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field


class KeyAccessError(PermissionError):
    """Raised when a key is revoked, missing, or inaccessible."""


class KmsNotConfiguredError(RuntimeError):
    """Raised when production KMS credentials/adapter are not configured."""


class KeyMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key_id: str
    algorithm: str = "ed25519"
    status: str = "ACTIVE"  # ACTIVE | RETIRED | REVOKED
    is_hsm_backed: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class KeyManagementProvider(Protocol):
    is_hsm_backed: bool

    def sign_ed25519(self, key_id: str, message: bytes) -> bytes: ...
    def verify_ed25519(self, key_id: str, message: bytes, signature: bytes) -> bool: ...
    def get_public_key_pem(self, key_id: str) -> bytes: ...
    def rotate_key(self, new_key_id: str) -> KeyMetadata: ...
    def revoke_key(self, key_id: str) -> None: ...
    def encrypt_envelope(self, plaintext: bytes, *, aad: bytes = b"") -> dict[str, str]: ...
    def decrypt_envelope(self, envelope: dict[str, str], *, aad: bytes = b"") -> bytes: ...


class LocalDevKeyProvider:
    """In-memory local development KMS provider (Ed25519 + AES-256-GCM envelope encryption)."""

    is_hsm_backed = False

    def __init__(self, initial_key_id: str = "local-ed25519-v1") -> None:
        self._lock = threading.Lock()
        self._signing_keys: dict[str, Ed25519PrivateKey] = {}
        self._public_pems: dict[str, bytes] = {}
        self._meta: dict[str, KeyMetadata] = {}
        self._active_key_id = initial_key_id
        self._kek = AESGCM.generate_key(bit_length=256)
        self._generate_signing_key(initial_key_id)

    def _generate_signing_key(self, key_id: str) -> KeyMetadata:
        priv = Ed25519PrivateKey.generate()
        pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        meta = KeyMetadata(key_id=key_id, is_hsm_backed=False, status="ACTIVE")
        self._signing_keys[key_id] = priv
        self._public_pems[key_id] = pub_pem
        self._meta[key_id] = meta
        return meta

    @property
    def active_key_id(self) -> str:
        with self._lock:
            return self._active_key_id

    def rotate_key(self, new_key_id: str) -> KeyMetadata:
        with self._lock:
            if new_key_id in self._meta:
                raise ValueError(f"key_id {new_key_id!r} already exists")
            old = self._meta[self._active_key_id]
            self._meta[self._active_key_id] = old.model_copy(update={"status": "RETIRED"})
            meta = self._generate_signing_key(new_key_id)
            self._active_key_id = new_key_id
            return meta

    def revoke_key(self, key_id: str) -> None:
        with self._lock:
            meta = self._meta.get(key_id)
            if meta is None:
                raise KeyAccessError(f"Unknown key_id: {key_id}")
            self._meta[key_id] = meta.model_copy(update={"status": "REVOKED"})
            self._signing_keys.pop(key_id, None)

    def sign_ed25519(self, key_id: str, message: bytes) -> bytes:
        with self._lock:
            meta = self._meta.get(key_id)
            if meta is None or meta.status != "ACTIVE":
                raise KeyAccessError(f"Signing key {key_id!r} is unavailable or not ACTIVE")
            priv = self._signing_keys[key_id]
        return priv.sign(message)

    def get_public_key_pem(self, key_id: str) -> bytes:
        with self._lock:
            pub = self._public_pems.get(key_id)
        if pub is None:
            raise KeyAccessError(f"Unknown public key_id: {key_id}")
        return pub

    def verify_ed25519(self, key_id: str, message: bytes, signature: bytes) -> bool:
        with self._lock:
            meta = self._meta.get(key_id)
            pub_pem = self._public_pems.get(key_id)
        # Historical RETIRED keys remain valid for verifying old checkpoints; REVOKED keys fail.
        if meta is None or meta.status == "REVOKED" or pub_pem is None:
            return False
        pub = serialization.load_pem_public_key(pub_pem)
        if not isinstance(pub, Ed25519PublicKey):
            return False
        try:
            pub.verify(signature, message)
            return True
        except InvalidSignature:
            return False

    def encrypt_envelope(self, plaintext: bytes, *, aad: bytes = b"") -> dict[str, str]:
        """AES-256-GCM envelope encryption (DEK wrapped by KEK)."""
        dek = AESGCM.generate_key(bit_length=256)
        data_nonce = os.urandom(12)
        wrap_nonce = os.urandom(12)
        ct = AESGCM(dek).encrypt(data_nonce, plaintext, aad or None)
        wrapped_dek = AESGCM(self._kek).encrypt(wrap_nonce, dek, aad or None)
        return {
            "alg": "AES-256-GCM-ENVELOPE",
            "key_id": self.active_key_id,
            "wrapped_dek": base64.b64encode(wrapped_dek).decode("ascii"),
            "wrap_nonce": base64.b64encode(wrap_nonce).decode("ascii"),
            "data_nonce": base64.b64encode(data_nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ct).decode("ascii"),
        }

    def decrypt_envelope(self, envelope: dict[str, str], *, aad: bytes = b"") -> bytes:
        wrapped_dek = base64.b64decode(envelope["wrapped_dek"].encode("ascii"))
        wrap_nonce = base64.b64decode(envelope["wrap_nonce"].encode("ascii"))
        data_nonce = base64.b64decode(envelope["data_nonce"].encode("ascii"))
        ct = base64.b64decode(envelope["ciphertext"].encode("ascii"))
        dek = AESGCM(self._kek).decrypt(wrap_nonce, wrapped_dek, aad or None)
        return AESGCM(dek).decrypt(data_nonce, ct, aad or None)


class ExternalKmsProvider:
    """Production KMS/HSM boundary interface (fails closed until cloud KMS is wired)."""

    is_hsm_backed = True

    def _fail(self) -> None:
        raise KmsNotConfiguredError(
            "External KMS/HSM is not configured in this local environment. "
            "Configure AWS KMS / GCP Cloud KMS / Azure Key Vault / Vault before production."
        )

    def sign_ed25519(self, key_id: str, message: bytes) -> bytes:
        self._fail()
        raise AssertionError

    def verify_ed25519(self, key_id: str, message: bytes, signature: bytes) -> bool:
        self._fail()
        raise AssertionError

    def get_public_key_pem(self, key_id: str) -> bytes:
        self._fail()
        raise AssertionError

    def rotate_key(self, new_key_id: str) -> KeyMetadata:
        self._fail()
        raise AssertionError

    def revoke_key(self, key_id: str) -> None:
        self._fail()
        raise AssertionError

    def encrypt_envelope(self, plaintext: bytes, *, aad: bytes = b"") -> dict[str, str]:
        self._fail()
        raise AssertionError

    def decrypt_envelope(self, envelope: dict[str, str], *, aad: bytes = b"") -> bytes:
        self._fail()
        raise AssertionError


class SecretManagerProvider(Protocol):
    def get_secret(self, name: str) -> str: ...


class EnvSecretManager:
    """Local environment secret reader (never logs secret values)."""

    def get_secret(self, name: str) -> str:
        value = os.getenv(name)
        if not value:
            raise KeyAccessError(f"Required secret {name!r} is missing")
        return value
