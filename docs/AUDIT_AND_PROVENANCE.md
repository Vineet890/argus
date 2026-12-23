# VERIDICT — Audit & Provenance

- **Hash chain (`packages/core/audit.py`)**: Canonical JSON (`sort_keys=True`, `separators=(",",":")`, UTC ISO timestamps, `Decimal` strings) → SHA-256 `payload_hash` & `record_hash` linking `prev_hash` from `GENESIS_HASH` (`"0" * 64`).
- **Concurrency safety**: Single-row `audit_chain_head` lock (`SELECT ... FOR UPDATE`) serializes concurrent writers inside the same PostgreSQL transaction as `investigations`, `approval_actions`, and `replay_runs` (`save_investigation_bundle`, `save_approval_bundle`, `save_replay_bundle`).
- **Immutability defense in depth**: `veridict_runtime` (`veridict_app`) lacks `UPDATE`/`DELETE`/`TRUNCATE` on append-only tables, and `veridict_forbid_mutation()` triggers reject `UPDATE`/`DELETE` even for table owners. **Triggers do NOT stop a compromised PostgreSQL superuser.**
- **Signed checkpoints (`packages/core/checkpoint_export.py`)**:
  - **Ed25519 asymmetric (preferred)**: Private key stays outside Postgres (KMS/HSM/signing host); auditors verify checkpoints using ONLY the public key (`verify_checkpoint_ed25519`). Supports `key_id` rotation.
  - **HMAC-SHA256 (legacy)**: Symmetric secret via `VERIDICT_AUDIT_SIGNING_KEY` for compatibility.
  - **External storage**: Append-only JSONL export (`fsync`); production deployments must ship checkpoints to an off-host WORM store.
- **Evidence & calculation provenance**: Every investigation stores chunk IDs, `source_id`, section, locator, content hash, URL, rerank score, entity mapping version, `model_assessments` (`provider`, `model_id`, `prompt_version`, `schema_version`, `request_hash`, `response_hash`, `fallback_used`, `fallback_reason`), and `calculation_runs` (`consequence-decimal-v1.0`, `ROUND_HALF_EVEN`).
- **Streaming verifier**: `PostgresAuditStore.verify_detailed()` streams in 200-row batches (constant RAM).
