-- Additive enterprise foundation migration (preserves all existing tables and rows).

-- Extend investigation_jobs with lease, heartbeat, fencing, backoff, and status history.
ALTER TABLE investigation_jobs
    DROP CONSTRAINT IF EXISTS investigation_jobs_status_check;

ALTER TABLE investigation_jobs
    ADD CONSTRAINT investigation_jobs_status_check
    CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED', 'REQUIRES_RECOVERY'));

ALTER TABLE investigation_jobs
    ADD COLUMN IF NOT EXISTS worker_id TEXT;

ALTER TABLE investigation_jobs
    ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ;

ALTER TABLE investigation_jobs
    ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ;

ALTER TABLE investigation_jobs
    ADD COLUMN IF NOT EXISTS fencing_token BIGINT NOT NULL DEFAULT 0;

ALTER TABLE investigation_jobs
    ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ;

ALTER TABLE investigation_jobs
    ADD COLUMN IF NOT EXISTS status_history_json JSONB NOT NULL DEFAULT '[]'::jsonb;

-- Dual-control policy change requests (proposer != approver).
CREATE TABLE IF NOT EXISTS policy_change_requests (
    request_id        TEXT PRIMARY KEY,
    policy_version    TEXT NOT NULL,
    config_json       JSONB NOT NULL,
    content_hash      TEXT NOT NULL,
    proposed_by       TEXT NOT NULL,
    approved_by       TEXT,
    status            TEXT NOT NULL CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    reason            TEXT NOT NULL,
    decision_reason   TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at        TIMESTAMPTZ
);

-- Index tenant lookups across sensitive tables.
CREATE INDEX IF NOT EXISTS audit_events_investigation_idx
    ON audit_events (investigation_id);

CREATE INDEX IF NOT EXISTS investigation_jobs_status_lease_idx
    ON investigation_jobs (status, lease_expires_at);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'argus_app') THEN
        GRANT SELECT, INSERT, UPDATE ON policy_change_requests TO argus_app;
        REVOKE DELETE, TRUNCATE ON policy_change_requests FROM argus_app;
    END IF;
END $$;
