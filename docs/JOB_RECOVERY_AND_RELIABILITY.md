# VERIDICT — Job Recovery & Reliability

- **Delivery semantics**: **At-least-once** with idempotent operations (never falsely claims exactly-once).
- **Single-worker bounded pool (`packages/core/jobs.py`)**: `ThreadPoolExecutor(max_workers=1)` keeps CPU/RAM bounded on the 16 GB laptop without Redis/Kafka.
- **States (`migrations/0006_enterprise_foundation.sql`)**: `QUEUED` | `RUNNING` | `SUCCEEDED` | `FAILED` | `CANCELLED` | `REQUIRES_RECOVERY`.
- **Lease, heartbeat & fencing**:
  - Each attempt increments `fencing_token`, records `worker_id`, `heartbeat_at`, and `lease_expires_at`.
  - `heartbeat(job_id, fencing_token)` and completion checks reject stale workers whose fencing token was superseded.
  - `reclaim_stale_jobs()` transitions expired `RUNNING` jobs to `QUEUED` (with exponential backoff `next_retry_at`) or `REQUIRES_RECOVERY` (dead-letter) once `max_attempts` is exhausted.
  - Full state transitions are recorded in `status_history_json`.
  - `veridict_runtime` cannot `DELETE` or `TRUNCATE` `investigation_jobs`.
- **Verified**: `test_job_manager_leases_fencing_reclaim_and_dead_letter` (lease expiry, stale fencing rejection, reclamation, dead-letter) and live E2E `ASYNC_JOB_DONE: SUCCEEDED attempts=1`.
