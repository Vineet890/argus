-- Optional least-privilege runtime role setup.
-- Run with a migration/admin role. Set the role password externally; never hardcode credentials.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'argus_app') THEN
        CREATE ROLE argus_app NOLOGIN;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO argus_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON documents, chunks, workflow_checkpoints, users TO argus_app;
GRANT SELECT, INSERT, UPDATE ON investigations, audit_chain_head TO argus_app;
GRANT SELECT, INSERT ON market_events, entity_mappings, portfolio_snapshots, portfolio_positions, price_snapshots, fx_snapshots, policy_versions, evidence_sets, model_assessments, calculation_runs, approval_actions, replay_runs, audit_events, audit_checkpoints TO argus_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO argus_app;

-- Explicitly revoke UPDATE/DELETE on immutable audit/governance tables.
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events, approval_actions, policy_versions, calculation_runs, audit_checkpoints FROM argus_app;
REVOKE DELETE, TRUNCATE ON investigations, audit_chain_head FROM argus_app;
