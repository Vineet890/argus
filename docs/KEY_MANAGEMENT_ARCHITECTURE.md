# VERIDICT — Key Management Architecture

## Provider Abstraction (`packages/core/kms.py`)
- **`LocalDevKeyProvider`** (`is_hsm_backed=False`, local dev/test only — **NOT HSM security**):
  - Ed25519 signing keys with lifecycle states `ACTIVE` → `RETIRED` → `REVOKED`.
  - Retired keys remain readable for verifying historical checkpoints but cannot sign new ones.
  - Revoked keys fail both signing and verification.
  - AES-256-GCM **envelope encryption** (per-record DEK wrapped by KEK) with AAD binding (verified rejecting wrong tenant AAD).
- **`ExternalKmsProvider`** (`is_hsm_backed=True`): Production boundary failing closed with `KmsNotConfiguredError` until a real cloud KMS/HSM (AWS KMS, GCP Cloud KMS, Azure Key Vault, HashiCorp Vault) is wired.
- **`SecretManagerProvider`** (`EnvSecretManager` for local dev): Reads secrets without logging values.

## Strict Separation Invariants
- Private signing keys **never** enter PostgreSQL, source code, logs, checkpoints, or container images.
- Production deployments must use environment-specific keys, KMS/HSM-backed signing, automated backup encryption, and documented rotation/compromise playbooks (`docs/INCIDENT_RESPONSE.md`).
