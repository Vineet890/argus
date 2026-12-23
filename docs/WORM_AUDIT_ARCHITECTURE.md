# VERIDICT — WORM Audit Architecture

- **Primary ledger**: PostgreSQL `audit_events` + single-row locked `audit_chain_head`, updated atomically inside the same transaction as `investigations`, `approval_actions`, and `replay_runs`.
- **Database protection**: `veridict_runtime` (`veridict_app`) lacks `UPDATE`/`DELETE`/`TRUNCATE`; `veridict_forbid_mutation()` triggers block `UPDATE`/`DELETE` even for table owners. Triggers do **not** stop a compromised PostgreSQL superuser.
- **External checkpoint signing**: `packages/core/checkpoint_export.py` supports **Ed25519 asymmetric signing** (preferred) and legacy HMAC-SHA256. Auditors verify exported checkpoints using only the public keyring.
- **Immutable storage interface (`packages/core/worm_storage.py`)**:
  - `LocalWormTestAdapter`: local dev/test adapter using exclusive file creation (`open(..., "x")`), `fsync`, SHA-256 digests, `retain_until` metadata, overwrite refusal, and `detect_sequence_gaps()`. **Not off-host immutable storage.**
  - `S3ObjectLockWormAdapter`: production contract failing closed until a separate security-account S3 bucket with **Object Lock Compliance Mode** is configured.
- **Production requirement**: Ship signed Ed25519 checkpoints off-host into a separate trust domain and monitor sequence gaps continuously.
