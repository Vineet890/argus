# ARGUS Verification Tooling

Manual and end-to-end verification scripts used during backend hardening and live PostgreSQL validation. None of these scripts are part of the production runtime; they are preserved here for auditability and reproducible local checks.

| Script | Purpose |
| --- | --- |
| `e2e_verify.py` | Runs full end-to-end durable PostgreSQL verification against an isolated temporary database, measuring process RSS memory and request latencies without touching the live `argus` ledger. |
| `inspect_db.py` | Read-only check reporting the current PostgreSQL user, database, and basic table state. |
| `login_check.py` | Interactive utility that confirms a user exists in PostgreSQL and verifies their stored password hash is valid Argon2id. |
| `provision_runtime_role.py` | Provisions the non-superuser `veridict_runtime` login role with a CSPRNG password (never printed) and updates `.env` safely. |
| `real_restart_e2e.py` | Tests real OS process termination and restart persistence using the non-superuser `veridict_runtime` database role. |
| `review_measure.py` | Verifies `veridict_runtime` least-privilege controls, spawns a real `uvicorn` worker to measure RSS/CPU and `docker stats veridict-db` under idle, investigation, and bounded concurrent load, and checks restart persistence. |
| `test_clean_mig.py` | Applies migrations `0001`–`0003` onto a clean temporary database and verifies append-only trigger and role protections. |
| `verify_db_controls.py` | Confirms existing data integrity, immutability triggers, and `veridict_app` least-privilege grants. |
| `verify_left4_e2e.py` | Live PostgreSQL verification of migration `0005`, Ed25519 checkpoints, atomic approval/replay bundles, durable jobs, and restart survival. |
| `verify_pg_atomic_and_restart.py` | Verifies real PostgreSQL atomic rollback on fault injection, model assessment metadata preservation, and restart persistence. |
