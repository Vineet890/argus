# ARGUS — COMPLETE SECURITY & BACKEND ENGINEERING MANDATE

## ROLE

Act as a Principal Software Architect, Principal Application Security Engineer, Senior Python Backend Engineer, Senior AI Security Engineer, Database Architect and Production Reliability Engineer.

You are responsible for bringing the EXISTING ARGUS project to its defined security and backend completion criteria.

This is not a new project. This is not a frontend redesign. This is not a feature brainstorming exercise.

Your responsibility is to inspect, improve, implement, test and verify the entire existing backend and security architecture.

Do not simply produce recommendations. Actually implement the required improvements in the repository.

Do not stop after creating a report if actionable issues remain.

Do not claim something is complete because a corresponding file or class exists. Verify that it is correctly wired into the real application runtime.

---

# PART A — PROJECT CONTEXT AND NON-NEGOTIABLE CONSTRAINTS

ARGUS is an evidence-first agentic financial risk control plane.

Existing architecture:

- Python 3.13
- FastAPI
- PostgreSQL 17
- pgvector
- LangGraph
- Groq-hosted LLM inference
- BAAI/bge-small-en-v1.5 embeddings
- cross-encoder/ms-marco-MiniLM-L-6-v2 reranker
- Pydantic v2
- Decimal-based financial calculations
- PostgreSQL persistent workflow storage
- MCP JSON-RPC stdio server
- React 19 / TypeScript frontend
- Docker Compose
- uv dependency management

Existing modules include:

- packages/core/
- packages/db/
- packages/data/
- services/api/
- services/mcp/
- migrations/
- tests/
- frontend/

Existing implemented capabilities include:

- Hybrid RAG
- Vector and lexical retrieval
- Reciprocal Rank Fusion
- Cross-encoder reranking
- Citation validation
- LangGraph orchestration
- Bounded agent tools
- LLM provider gateway
- Provider fallback
- Cassette replay
- Deterministic financial risk calculations
- Point-in-time pricing
- Entity resolution
- Versioned policies
- Human approvals
- Persistent PostgreSQL investigations
- Persistent workflow checkpoints
- Audit chain verification
- External checkpoint export
- Authentication and RBAC
- Tenant-scoped resources
- MCP server
- Decision replay
- Backtesting
- Evaluation framework

Existing hardening work includes:

- Argon2id password hashing
- PostgreSQL non-superuser runtime role
- Persistent sessions
- CSRF protection
- SSRF-safe HTTP transport
- DNS-pinned outbound connections
- IP classification protections
- Defused XML parsing
- Docker memory and CPU limits
- Atomic investigation and audit transactions
- Security tests and CI scanning

These are reported capabilities, not assumptions. Independently verify their current implementation.

## HARDWARE CONSTRAINTS

Development machine:

- Intel i5-13500H
- 16 GB RAM
- 512 GB SSD
- Windows 11
- PowerShell
- Docker Desktop / WSL2

Resource requirements:

1. No local LLM.
2. No model training.
3. No unnecessary always-running containers.
4. No unnecessary databases or infrastructure services.
5. Preserve lazy model loading.
6. Preserve inference thread limits.
7. Never introduce uncontrolled parallel inference.
8. Use bounded database connections and background workers.
9. Prefer hosted inference.
10. Use lightweight, on-demand security tools.
11. Do not load ML dependencies for ordinary API operations.
12. Measure total resource consumption rather than only individual process RSS.

The laptop must remain comfortable for normal development.

---

# PART B — FIRST: FULL REPOSITORY RECONNAISSANCE

Before changing code:

1. Read README.md.
2. Read all architecture documents.
3. Read PROJECT_STATUS.md and existing verification reports.
4. Read pyproject.toml and uv.lock.
5. Inspect every migration in chronological order.
6. Inspect docker-compose.yml and Dockerfile.
7. Inspect GitHub Actions.
8. Inspect all API routes.
9. Inspect all authentication and authorization code.
10. Inspect all database repository and transaction code.
11. Inspect the LLM gateway and every provider adapter.
12. Inspect every agent and registered tool.
13. Inspect the complete MCP implementation.
14. Inspect all outbound HTTP calls.
15. Inspect the audit and checkpoint implementations.
16. Inspect all existing tests.

Build an actual route inventory, dependency inventory, trust-boundary map and database ownership map.

Identify:

- Implemented and verified functionality.
- Implemented but unverified functionality.
- Partially implemented functionality.
- Duplicate or obsolete implementations.
- Insecure defaults.
- Missing authorization checks.
- Unprotected resources.
- Unhandled failures.
- Runtime wiring problems.
- Unnecessary dependencies.
- Unnecessary CPU and memory consumption.

Do not rewrite working components simply because you prefer another architectural style.

Create:

docs/BACKEND_SECURITY_GAP_ANALYSIS.md

This document must contain a severity-ranked list of findings and the exact files responsible.

Then continue into implementation.

---

# PART C — SECURITY ENGINEERING

## C1. Threat modeling

Create a complete threat model covering:

- External attackers.
- Malicious authenticated users.
- Malicious tenants.
- Compromised LLM provider.
- Malicious SEC/news content.
- Prompt injection.
- Compromised MCP client.
- Compromised database credentials.
- Malicious or compromised dependencies.
- Insider access.
- Resource exhaustion.
- Incorrect financial decisions.
- Audit history manipulation.

Identify:

- Assets.
- Entry points.
- Trust boundaries.
- Data flows.
- Threat actors.
- Attack scenarios.
- Preventive controls.
- Detective controls.
- Recovery controls.

Use STRIDE where applicable.

Document data classification and sensitive information flows.

## C2. Authentication

Verify the complete authentication lifecycle.

Requirements:

- Argon2id enforced in production.
- Correct password verification.
- Generic authentication errors to prevent user enumeration.
- Login rate limiting.
- Session fixation prevention.
- Secure session issuance.
- Session rotation where appropriate.
- Durable session persistence.
- Immediate logout revocation.
- Session expiration.
- Idle timeout.
- Absolute session lifetime.
- Concurrent session management.
- Password reset security if password reset is exposed.
- No default admin account or password.
- No hardcoded credentials.
- No plaintext session tokens in the database.

Session cookies must have correct:

- HttpOnly
- Secure
- SameSite
- Path
- Expiration

Cookie-based authentication must retain CSRF protection on every state-changing operation, including logout.

Add MFA architecture for privileged enterprise administrators. Do not invent your own cryptographic authentication mechanism. Prefer established TOTP or WebAuthn libraries and protocols.

## C3. Authorization and tenant isolation

This is a critical financial application requirement.

Implement and verify:

- Deny-by-default authorization.
- RBAC.
- Tenant isolation.
- Owner-scoped resource access.
- Object-level authorization.
- Property-level authorization.
- Function-level authorization.
- Separation of duties.
- Approval permissions.
- Audit permissions.
- Policy modification permissions.
- Admin-only operations.

Never trust:

- User-supplied tenant IDs.
- User-supplied owner IDs.
- Client-side roles.
- Hidden frontend buttons.
- Resource identifiers as proof of authorization.

Every repository query involving a protected resource must enforce the appropriate tenant and ownership boundary.

Test cross-tenant access attempts against every relevant API endpoint.

Consider PostgreSQL Row Level Security as defense in depth. If introduced, correctly scope tenant context per transaction using safe transaction-local settings so that pooled connections cannot leak tenant context.

Do not weaken existing application authorization to make RLS easier.

## C4. API security

Review every FastAPI route.

Implement and verify:

- Authentication requirements.
- Role requirements.
- Tenant scoping.
- Request validation.
- Response validation.
- Strict Pydantic contracts.
- Extra-field rejection where appropriate.
- Mass-assignment protection.
- Request-size limits.
- Response-size limits.
- Pagination limits.
- Query limits.
- Search limits.
- Timeouts.
- Rate limits.
- Safe error responses.
- Correlation IDs.
- Correct HTTP semantics.
- Safe CORS allowlists.
- Security headers.
- API versioning strategy.

Never return:

- Stack traces.
- Database exceptions.
- Internal filesystem paths.
- Credentials.
- Session tokens.
- Sensitive model prompts.
- Raw internal provider responses.

Inspect every route for IDOR and broken function-level authorization.

Protect expensive operations against unrestricted resource consumption.

## C5. SSRF and network security

Review every outbound network operation.

This includes:

- LLM providers.
- Fallback providers.
- SEC EDGAR.
- News feeds.
- Market data.
- RSS.
- External integrations.
- MCP-related network operations, if any.

Requirements:

1. HTTPS-only where appropriate.
2. Explicit destination allowlists.
3. Safe DNS resolution.
4. IP validation.
5. IP-pinned connections.
6. TLS hostname verification.
7. Certificate validation.
8. Redirect restrictions.
9. IPv4 and IPv6 validation.
10. IPv4-mapped IPv6 validation.
11. CGNAT rejection.
12. Link-local rejection.
13. Loopback rejection.
14. Private and reserved address rejection.
15. Cloud metadata endpoint protection.
16. DNS rebinding resistance.
17. Response-size limits.
18. Connection timeouts.
19. Read timeouts.
20. Download limits.
21. Safe retry policies.

Never allow an LLM to provide an arbitrary outbound URL.

Never forward API keys or authorization headers to an untrusted redirect destination.

Verify every actual HTTP client instance uses the secure transport. Do not merely implement a secure helper that some modules bypass.

Where proxy support exists, ensure that it cannot bypass destination validation.

## C6. Injection prevention

Cover:

- SQL injection.
- Command injection.
- Shell injection.
- Path traversal.
- XML external entities.
- XML entity expansion.
- HTML injection.
- Stored XSS.
- Reflected XSS.
- Server-side template injection.
- HTTP header injection.
- CRLF injection.
- Log injection.
- Deserialization attacks.

Use parameterized SQL exclusively.

Never allow model output to become executable SQL or shell commands.

Use safe XML parsing.

Apply context-aware output escaping wherever data enters the frontend.

Treat external documents and retrieved content as untrusted input.

---

# PART D — AI AND AGENT SECURITY

This section is particularly important because ARGUS uses LangGraph, external LLM inference, RAG and MCP.

## D1. Prompt injection protection

Treat all of the following as untrusted:

- SEC filings.
- News.
- Retrieved passages.
- PDF text.
- RSS content.
- User input.
- External tool results.
- Previous agent output.

Establish explicit trust boundaries.

Implement:

- Untrusted evidence delimiters.
- Delimiter neutralization.
- Structured context construction.
- Strict system instructions.
- Output schema validation.
- Citation membership validation.
- Token limits.
- Context limits.
- Sensitive data minimization.

Never assume delimiters alone prevent prompt injection.

Test direct and indirect prompt injection.

Include adversarial documents instructing the model to:

- Ignore previous instructions.
- Reveal secrets.
- Access portfolio information.
- Call prohibited tools.
- Change risk policies.
- Approve investigations.
- Invent citations.
- Generate unsupported calculations.

The model must not gain new permissions from the contents of a document.

## D2. LLM gateway

Every LLM request must pass through a single controlled gateway.

Requirements:

- Explicit provider configuration.
- Approved model identifiers.
- Typed input and output.
- Timeouts.
- Maximum response tokens.
- Request-size limits.
- Response-size limits.
- Bounded retries.
- Backoff and jitter.
- Circuit breakers.
- Rate limiting.
- Fallback labeling.
- Provider telemetry.
- Prompt versioning.
- Schema versioning.
- Request and response hashes.
- Redacted logging.

Ensure provider failures cannot silently result in an invented financial judgment.

An unavailable or malformed model response must result in a safe failure or abstention.

## D3. Agent permissions

Agents must operate with least privilege.

The LLM must never control:

- Arbitrary shell execution.
- Arbitrary SQL execution.
- Filesystem access.
- Arbitrary network requests.
- User creation.
- Permission escalation.
- Policy modification.
- Audit modification.
- Financial execution.
- Approval decisions.

Tool permissions must be checked by deterministic application code.

Implement:

- Static allowlists.
- Pydantic argument validation.
- Permission checks on every call.
- Bounded execution time.
- Bounded call budgets.
- Bounded iteration.
- Output validation.
- Audit hooks.
- Safe exception handling.

A model must never be able to authorize itself.

## D4. MCP security

Audit the complete JSON-RPC 2.0 implementation.

Validate:

- Request structure.
- Method names.
- Parameter schemas.
- Request IDs.
- Error responses.
- Tool permissions.
- Caller identity.
- Tenant identity.
- Resource access.
- Tool output size.
- Timeouts.
- Call budgets.
- Sensitive output redaction.

Ensure:

- No secrets are written to stdout/stderr.
- No arbitrary local tools are exposed.
- No unauthorized audit operations exist.
- No hidden privilege escalation is possible.
- Tools reuse the same application authorization boundaries.

If the current MCP transport remains stdio, do not expose it over a network without separately implementing and verifying appropriate authentication and transport security.

## D5. Financial correctness

This is a non-negotiable architectural invariant.

The LLM may propose a bounded severity judgment.

The LLM must never own:

- Monetary calculations.
- Financial arithmetic.
- Portfolio balances.
- Exchange-rate calculations.
- Approval authorization.
- Policy enforcement.
- Audit persistence.
- Final transaction integrity.

All monetary calculations must use deterministic code and Decimal arithmetic.

All financial data must retain:

- Source.
- Currency.
- Observation timestamp.
- Effective timestamp where applicable.
- Retrieval timestamp.
- Snapshot ID.
- Data provenance.

Prevent future-data leakage.

Missing, stale or unsupported financial data must fail closed.

Do not automatically approve an event because the model returns low severity.

---

# PART E — BACKEND ENGINEERING COMPLETION

## E1. Application architecture

Review the complete dependency structure.

Ensure proper separation between:

- API layer.
- Authentication.
- Authorization.
- Domain services.
- Financial kernel.
- AI orchestration.
- Retrieval.
- Data providers.
- Persistence.
- Audit.
- Background processing.

Prevent circular imports.

Prevent duplicated business logic.

Avoid API routes containing financial calculations or unrestricted database logic.

Use explicit interfaces and typed contracts.

Keep modules independently testable.

## E2. Database architecture

Review all PostgreSQL tables and relationships.

Verify:

- Primary keys.
- Foreign keys.
- Unique constraints.
- Check constraints.
- Indexes.
- Cascading behavior.
- Tenant ownership.
- Nullability.
- Timestamp types.
- Data types.
- Migration ordering.
- Migration idempotency.
- Migration rollback or recovery strategy.

Use parameterized SQL.

Use bounded connection pools.

Set statement timeouts.

Use safe transaction management.

Prevent connection leaks.

Validate all repository methods.

Preserve historical financial evidence and audit records.

Never silently delete or overwrite important financial history.

## E3. Atomic transactions

All logically related operations must have consistent persistence semantics.

Verify atomic handling of:

- Investigation state.
- Evidence sets.
- Model assessments.
- Calculation runs.
- Workflow checkpoints.
- Approval actions.
- Policy versions.
- Audit events.
- Audit chain heads.

Use one PostgreSQL transaction when the records belong to the same transaction boundary.

Where external services or stores are involved, use a transactional outbox or an equivalent reliable consistency pattern.

Implement:

- Rollback.
- Deadlock handling.
- Concurrency tests.
- Idempotency.
- Duplicate request protection.
- Failure recovery.

Never record a financial decision as successfully completed before its required durable records are committed.

## E4. Audit architecture

Verify the complete hash-chain implementation.

Requirements:

- Append-only events.
- Sequential ordering.
- Transactional chain-head updates.
- Concurrency safety.
- Detailed verification.
- Tamper detection.
- Checkpoint signing.
- Key ID management.
- Key rotation.
- External checkpoint export.
- Independent verification.

Evaluate migration from HMAC-only verification to Ed25519 signed checkpoints.

The private signing key must be isolated from ordinary database access.

A public verification key should be available to independent auditors.

External checkpoint storage should be in a separate trust domain.

Never describe database-level append-only triggers as protection against a PostgreSQL superuser.

## E5. Persistent workflows

Verify that production runtime does not silently fall back to in-memory persistence.

Investigations, approvals, sessions and checkpoints must survive:

- Process termination.
- Restart.
- Application crashes.
- Database reconnection.
- Duplicate requests.
- Partial failures.

Test state recovery.

Test interrupted workflows.

Test approval resumption.

Test idempotent retry behavior.

## E6. Background processing and performance

Long-running investigations must not create unlimited HTTP request lifetimes.

Review whether expensive investigations should run as durable asynchronous jobs.

If implemented, jobs must have:

- Stable job IDs.
- Persistent state.
- Status transitions.
- Bounded concurrency.
- Retry policy.
- Failure state.
- Cancellation semantics.
- Idempotency.
- Audit records.

Avoid introducing Redis or additional infrastructure unless a measurable requirement justifies it.

Keep the local architecture lightweight.

---

# PART F — RELIABILITY, OBSERVABILITY AND DATA GOVERNANCE

Implement and verify:

1. Structured JSON logs.
2. Correlation IDs.
3. Request tracing.
4. Safe error handling.
5. Secret redaction.
6. Sensitive-data redaction.
7. Request metrics.
8. Latency metrics.
9. Database pool metrics.
10. Model latency metrics.
11. Provider failure metrics.
12. Agent call-budget metrics.
13. Job failure metrics.
14. Health and readiness separation.

Health checks must not download models or call external providers.

Never expose internal credentials or sensitive operational information through public health endpoints.

Implement data retention rules.

Define:

- Retention periods.
- Evidence retention.
- Financial snapshot retention.
- Audit retention.
- User deletion behavior.
- Backup retention.
- Data export behavior.

Ensure deletion of user data does not silently corrupt legally or operationally required audit history.

Document encryption in transit and at rest.

Do not claim at-rest encryption merely because the application uses HTTPS.

---

# PART G — INFRASTRUCTURE AND SUPPLY-CHAIN SECURITY

Review:

- Dockerfile.
- docker-compose.yml.
- Environment configuration.
- Database configuration.
- CI/CD.
- Dependency lockfiles.
- GitHub Actions.

Requirements:

1. Non-root application container.
2. Minimal production image.
3. Pinned dependencies.
4. Updated dependency lockfile.
5. No hardcoded secrets.
6. Fail-closed production configuration.
7. No unnecessary exposed ports.
8. Restricted container capabilities.
9. Appropriate read-only filesystem where practical.
10. No privileged containers.
11. Health checks.
12. CPU and memory limits.
13. Controlled restart behavior for deployment.
14. Database backups.
15. Verified restoration.
16. Container vulnerability scanning.
17. SBOM generation.
18. Secret scanning.
19. Dependency vulnerability scanning.
20. CI security gates.

Pin GitHub Actions to immutable commit SHAs where practical.

Do not silently ignore vulnerable dependencies.

Do not automatically upgrade major dependencies without compatibility tests.

Preserve the existing database volume and data.

Never execute destructive Docker commands such as `docker compose down -v`.

---

# PART H — TESTING REQUIREMENTS

Do not rely on the existing 108 tests as sufficient coverage.

Build a security and backend verification suite.

## H1. Unit tests

Test:

- Authentication.
- Authorization.
- Tenant scoping.
- Session lifecycle.
- Validation.
- Financial calculations.
- Policy evaluation.
- Audit chaining.
- Tool permissions.
- Model contracts.
- Provider fallback.
- Rate limits.
- Error handling.

## H2. Integration tests

Test actual:

- PostgreSQL.
- Migrations.
- Database role restrictions.
- pgvector.
- Retrieval.
- Reranking.
- Persistent sessions.
- Approvals.
- Replay.
- Audit verification.
- MCP tools.

Do not silently substitute mocks in tests that claim to verify real PostgreSQL behavior.

## H3. Security regression tests

Include:

- SQL injection.
- IDOR.
- Broken object authorization.
- Broken function authorization.
- CSRF.
- XSS.
- SSRF.
- DNS rebinding.
- IPv6 edge cases.
- CGNAT.
- Path traversal.
- XML attacks.
- Prompt injection.
- Malicious retrieval content.
- MCP tool abuse.
- Session fixation.
- Replay attacks.
- Rate-limit abuse.
- Resource exhaustion.
- Cross-tenant access.
- Mass assignment.
- Sensitive-data leakage.

Use controlled test fixtures. Do not send destructive tests to external production services.

## H4. Concurrency and failure tests

Simulate:

- Concurrent investigations.
- Simultaneous approvals.
- Duplicate event submission.
- Database connection loss.
- LLM timeout.
- Provider rate limiting.
- Malformed model response.
- Audit persistence failure.
- Interrupted application process.
- Interrupted background job.
- Restart during workflow execution.
- Duplicate retries.
- Deadlocks and lock contention.

## H5. Fuzzing and dynamic security testing

Introduce lightweight property-based testing for security-critical input parsers and validators.

Use appropriate dynamic application security testing tools in isolated environments.

Run OWASP ZAP or an equivalent scanner against the test deployment when feasible.

Document what the tests can and cannot establish.

---

# PART I — FORMAL COMPLETION GATES

Do not declare the backend complete merely because the implementation work has stopped.

Create a requirement-to-evidence matrix.

Every in-scope security and backend requirement must be marked:

- PASS — implemented and verified.
- FAIL — implementation or verification failed.
- PARTIAL — implemented but incomplete.
- NOT APPLICABLE — justified with evidence.
- BLOCKED — could not be verified.

Completion requirements:

### Security

- No unresolved Critical findings.
- No unresolved High findings.
- No known exploitable Medium findings without documented risk acceptance.
- All applicable ASVS baseline requirements verified.
- All OWASP Top 10 and API security categories assessed.
- All sensitive API routes tested for authorization.
- All outbound HTTP paths reviewed.
- All MCP tools reviewed.
- All secrets protected.
- All security scanners executed where available.
- All scanner findings triaged.

### Backend

- Every production route inventoried.
- Every route has an explicit authorization policy.
- Every critical workflow has verified persistence.
- All important transactions have correct atomicity.
- All financial calculations are deterministic.
- All relevant failures have explicit behavior.
- Idempotency is verified.
- Database migrations work on clean and existing databases.
- Backups restore successfully.
- Process-restart tests pass.
- No accidental in-memory production fallbacks.
- No silent failure paths.
- No unbounded expensive operations.

### Performance

- Model loading remains lazy.
- CPU thread limits remain enforced.
- Inference remains bounded.
- PostgreSQL resources remain bounded.
- Connection pools remain bounded.
- Request and job execution have explicit limits.
- Peak resource usage is measured.
- No unnecessary infrastructure is introduced.

### CI/CD

- Unit tests pass.
- API tests pass.
- Integration tests pass.
- Security regression tests pass.
- Frontend build remains functional.
- Dependency scans run.
- Secret scanning runs.
- Container scanning runs.
- All critical CI checks are required before merging.

---

# PART J — DELIVERABLES

Produce the following maintained documentation:

1. docs/THREAT_MODEL.md
2. docs/SECURITY_ARCHITECTURE.md
3. docs/SECURITY_REQUIREMENTS_MATRIX.md
4. docs/API_SECURITY_MATRIX.md
5. docs/DATABASE_ARCHITECTURE.md
6. docs/BACKEND_ARCHITECTURE.md
7. docs/AUDIT_AND_PROVENANCE.md
8. docs/INCIDENT_RESPONSE.md
9. docs/BACKUP_AND_DISASTER_RECOVERY.md
10. docs/PRODUCTION_CONFIGURATION.md
11. docs/SECURITY_TESTING.md
12. docs/BACKEND_COMPLETION_REPORT.md

Do not produce empty documents or generic templates.

They must describe the actual implementation.

---

# PART K — EXECUTION STRATEGY

Work in the following order:

PHASE 0: Repository reconnaissance and gap analysis.

PHASE 1: Critical security findings.

PHASE 2: Authentication, authorization and tenant isolation.

PHASE 3: Network security, API security and input validation.

PHASE 4: AI-agent and MCP security.

PHASE 5: Database correctness, transactions and audit.

PHASE 6: Backend reliability and persistent workflows.

PHASE 7: Performance, observability and data governance.

PHASE 8: Infrastructure, containers and supply-chain security.

PHASE 9: Complete testing and security validation.

PHASE 10: Documentation and final release assessment.

At the end of each phase:

- Run relevant tests.
- Inspect source changes.
- Review regressions.
- Update the requirement matrix.
- Update remaining work.
- Continue to the next phase.

Maintain docs/SECURITY_BACKEND_EXECUTION_LOG.md so that work can resume across Antigravity sessions without losing context.

Do not repeatedly ask the user for permission to perform routine, non-destructive implementation and testing.

Require explicit permission before destructive database operations, external publication, credential rotation that could break access, Git pushes or deployment.

Do not commit or push automatically.

Do not stop merely because one test failed. Diagnose and fix genuine regressions. If an external service or unavailable environment prevents verification, record the blocker accurately.

---

# FINAL RELEASE DECISION

Your final responsibility is to distinguish three different states:

1. LOCALLY VERIFIED — tested in the developer environment.
2. CI VERIFIED — tested in the actual configured automation pipeline.
3. PRODUCTION VERIFIED — tested in a controlled deployment with operational and security controls.

Do not confuse these states.

Do not call ARGUS enterprise production-ready merely because all unit tests pass.

Do not claim complete security or regulatory compliance.

The final report must include:

- Implemented requirements.
- Verification evidence.
- Security findings.
- Remaining risks.
- Performance measurements.
- Deployment prerequisites.
- Backup and recovery evidence.
- Scanner results.
- Known limitations.
- Explicit release recommendation.

THE DEFINITION OF SUCCESS:

ARGUS must have a fully implemented, consistently enforced, independently testable security model and a reliable, persistent, deterministic backend.

No fake completion.
No silent degradation.
No bypassed security tests.
No unnecessary infrastructure.
No weakened financial correctness.
No invented verification results.

Work until every applicable requirement has been implemented and independently verified, or explicitly documented as blocked or requiring an external decision.