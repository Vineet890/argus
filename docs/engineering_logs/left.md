Act as a principal software architect, senior security engineer and senior AI engineer. Do NOT add new product features yet. First audit the current ARGUS repository against the implementation report and independently verify every claim. Do not trust task logs as proof. Preserve all existing functionality.

1. Start Docker PostgreSQL and verify migrations 0001, 0002 and 0003 on a clean database and an existing database.
2. Wire PostgresAuditStore and PostgresWorkflowCheckpointer into the actual non-test application runtime. Ensure InvestigationService uses durable storage outside tests. Verify restart persistence and transaction safety.
3. Run all 14 integration tests against real PostgreSQL and actual cached embedding/reranker models. Do not silently deselect failures.
4. Run npm ci and npm run build in frontend, fixing all build and type errors.
5. Perform an end-to-end test: event submission -> ingestion/retrieval -> LLM judgment -> deterministic calculation -> policy evaluation -> human approval -> PostgreSQL audit -> restart -> replay -> independent audit verification.
6. Conduct a security review covering tenant isolation, IDOR, session cookie flags, CSRF, authentication, password hashing, SSRF/DNS rebinding, prompt injection, XML/HTML injection, MCP permission boundaries, secret handling, database least privilege, audit signing key isolation, rate limits and resource exhaustion.
7. Verify CPU/RAM limits under normal API use and concurrent requests. No local LLMs, no model training, no uncontrolled concurrency and no unnecessary services.
8. Verify frontend RBAC against server-side authorization. UI hiding is never an authorization mechanism.
9. Run dependency and container security scans where tools are available. Report unavailable scans honestly.
10. Produce docs/FINAL_VERIFICATION_REPORT.md. Include exact commands, pass/fail results, unverified items, known risks, performance measurements, security findings and remaining work.

Do not claim production readiness based on unit tests. Never fabricate test results. Fix issues in small commits and preserve existing tests. Stop and report blockers rather than bypassing controls.