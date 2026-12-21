-- Additive security & reliability migration (preserves all existing data).

ALTER TABLE auth_sessions
    ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now();

ALTER TABLE auth_sessions
    ADD COLUMN IF NOT EXISTS max_expires_at TIMESTAMPTZ;

ALTER TABLE audit_checkpoints
    ADD COLUMN IF NOT EXISTS algorithm TEXT NOT NULL DEFAULT 'hmac-sha256';

CREATE TABLE IF NOT EXISTS investigation_jobs (
    job_id                  TEXT PRIMARY KEY,
    idempotency_key         TEXT NOT NULL UNIQUE,
    owner_id                TEXT NOT NULL,
    tenant_id               TEXT NOT NULL DEFAULT 'default',
    status                  TEXT NOT NULL CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')),
    attempts                INTEGER NOT NULL DEFAULT 0,
    max_attempts            INTEGER NOT NULL DEFAULT 2,
    request_json            JSONB NOT NULL,
    result_investigation_id TEXT,
    error_code              TEXT,
    cancel_requested        BOOLEAN NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS investigation_jobs_tenant_created_idx
    ON investigation_jobs (tenant_id, created_at DESC);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'argus_app') THEN
        GRANT SELECT, INSERT, UPDATE ON investigation_jobs TO argus_app;
        REVOKE DELETE, TRUNCATE ON investigation_jobs FROM argus_app;
    END IF;
END $$;
