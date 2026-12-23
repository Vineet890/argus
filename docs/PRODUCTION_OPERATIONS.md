# VERIDICT — Production Operations & SLOs

## Local Dev vs. Production Separation
- **Local dev (`docker-compose.yml`)**: Single `veridict-db` (`127.0.0.1:5432`, `896 MiB`, `1.0 CPU`, `64 PIDs`, `restart: "no"`, external `veridict_pgdata`). FastAPI runs directly via `uvicorn --host 127.0.0.1 --port 8000`.
- **Production template (`docker-compose.prod.yml`)**: Internal private network (`no` host port `5432`), `read_only: true` + `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges`, `ssl=on`, required secrets (`:?`), `restart: unless-stopped`, `HEALTHCHECK`. Requires external TLS reverse proxy, KMS/secret manager, WAL archiving, and off-host backups.

## Initial Service Level Objectives (Targets)
- API availability (`/ready`): `99.5%` (single-host staging) / `99.9%` (HA production).
- `/health` latency p95: `< 50 ms` (zero DB/ML).
- Cached warm API read p95: `< 250 ms`.
- Async investigation job completion p95: `< 60 s` (warm ML) / `< 90 s` (cold).
- DB recovery: RPO `<= 15 min` (with WAL archiving in prod), RTO `<= 60 min`.
- Audit chain integrity: `100%` valid across all verified checkpoints.

## Observability (`packages/core/metrics.py`, `logging_utils.py`)
- Structured JSON logs with correlation IDs and automatic secret/prompt redaction.
- `ADMIN`-only `GET /v1/system/metrics` exposes bounded counters/percentiles (`http.*`, `llm.*`, `jobs.*`).
- Runbooks for credential compromise, signing-key compromise, audit failure, DB outage, prompt injection, and ransomware: see `docs/INCIDENT_RESPONSE.md`.
