Act as a principal software architect, senior application security engineer and production infrastructure engineer. Work directly on the existing ARGUS repository. Do not redesign the architecture, remove functionality or introduce unnecessary services.

OBJECTIVE: Close the remaining production-hardening gaps documented in docs/FINAL_VERIFICATION_REPORT.md.

P0 — DATABASE SECURITY AND RESOURCE CONTROL
1. Back up the existing argus PostgreSQL database. Verify the backup is restorable before modifying the container.
2. Restrict PostgreSQL host publishing to 127.0.0.1 or remove host publishing if unnecessary. Never expose port 5432 on all interfaces.
3. Add conservative Docker Compose CPU, memory and PID limits. Target approximately 1 CPU and 768 MB–1 GB for PostgreSQL initially. Preserve the argus_pgdata named volume. Never use docker compose down -v. Do not delete existing data.
4. Create a dedicated non-superuser runtime login role with only required argus_app privileges. Keep argus superuser credentials exclusive to migration/admin tasks. Update application configuration using environment variables, never hardcoded credentials.
5. Verify actual runtime session_user/current_user and test that the runtime role cannot create roles, alter schemas, bypass audit protections or perform prohibited operations.
6. Verify the Docker resource limits using docker inspect and docker stats.

P1 — PERSISTENCE AND SECURITY
7. Replace in-memory production session storage with durable PostgreSQL sessions. Store hashed session tokens, enforce expiration and revocation, and preserve CSRF protections. Keep test isolation.
8. Enforce Argon2id in production by adding and locking the appropriate dependency. Fail startup safely if the required production password-hashing configuration is unavailable.
9. Review SSRF protections. Address DNS rebinding TOCTOU risks using safe destination-pinned connections or a controlled egress proxy where practical. Preserve strict allowlists and redirect validation.
10. Design independent signed audit checkpoint export. Private signing keys must be separate from the database. Never claim a database-stored checkpoint is externally immutable.

P2 — AUTOMATED SECURITY VERIFICATION
11. Integrate appropriate Python linting, security and dependency scanning, frontend dependency scanning, secret detection and container image scanning into CI. Use available tools; report unavailable tools honestly. Do not install unnecessary always-running services on the developer laptop.
12. Test tenant isolation and IDOR across every sensitive API route, session revocation, CSRF, SSRF, prompt injection, MCP tool authorization, audit immutability and rate-limit exhaustion.
13. Run an actual application process termination and restart against the same persistent PostgreSQL database. Verify sessions, investigations, approvals, checkpoints and audit replay behave correctly.

RESOURCE CONSTRAINTS
Developer machine: Windows 11, Intel i5-13500H, 16 GB RAM, 512 GB SSD. No local LLM, no training, no unnecessary containers, no uncontrolled concurrency. Keep models lazily loaded and preserve CPU thread limits. Measure total system and container memory as well as application RSS.

VERIFICATION
Run all 76 existing tests, all applicable integration tests, frontend production build and full E2E. Add tests for every change. Produce docs/PRODUCTION_HARDENING_REPORT.md with exact commands, results, residual risks and measured resource usage. Do not fabricate results or bypass failing security checks. Commit changes in small logical increments. Do not claim enterprise production readiness without the evidence.