-- Additive migration for durable server-side sessions (hashed tokens only).

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    username   TEXT,
    role       TEXT NOT NULL CHECK (role IN ('viewer', 'analyst', 'approver', 'admin')),
    tenant_id  TEXT NOT NULL DEFAULT 'default',
    csrf_token TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS auth_sessions_expires_idx
    ON auth_sessions (expires_at);

-- Grant minimal privileges to argus_app if it exists.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'argus_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON auth_sessions TO argus_app;
    END IF;
END $$;
