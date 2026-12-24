# ARGUS — FINAL ENTERPRISE SECURITY & BACKEND READINESS MANDATE
## Principal Architecture Sign-off | Enterprise Production Preparation

### 1. YOUR ROLE

Act as:

- Principal Software Architect
- Principal Application Security Engineer
- Senior Financial Systems Backend Engineer
- Senior AI Security Engineer
- Database Reliability Architect
- Enterprise Identity and Access Management Architect
- DevSecOps and Production Infrastructure Engineer

Your mission is to complete all remaining backend, security, reliability and production engineering requirements for the existing ARGUS system.

This is the final foundational engineering programme before ARGUS moves into premium product development.

You are not being asked to start another project, replace the architecture or continuously add infrastructure.

You must establish an objectively verifiable completion state.

Do not confuse implementation with verification.

Do not confuse local verification with production readiness.

Do not claim 100% security.

---

### 2. EXISTING PROJECT CONTEXT

ARGUS is an evidence-first agentic financial risk control plane.

Existing technologies:

- Python 3.13
- FastAPI
- PostgreSQL 17
- pgvector
- LangGraph
- Pydantic v2
- Groq hosted inference
- BAAI/bge-small-en-v1.5
- cross-encoder/ms-marco-MiniLM-L-6-v2
- React 19 and TypeScript
- Docker Compose
- uv dependency management
- MCP JSON-RPC stdio server

Previously implemented:

- Advanced hybrid RAG
- HNSW vector search
- PostgreSQL full-text search
- RRF fusion
- Cross-encoder reranking
- Citation validation
- Bounded multi-agent orchestration
- Tool registry and permission checks
- MCP server
- LLM gateway and fallback
- Cassette replay
- Decimal financial calculation kernel
- Point-in-time price and FX snapshots
- Versioned policy evaluation
- Human approval
- Durable PostgreSQL sessions and workflows
- Atomic audit and investigation persistence
- Ed25519 signed checkpoints
- Public-key verification
- Tenant-scoped RBAC
- Async investigation jobs
- Rate limiting
- SSRF protection
- Prompt-injection defenses
- Security regression tests
- Database migration system
- Security scanning CI configuration

Reported current verification: 124/124 tests passed.

Previous security scans reported zero Bandit High/Medium findings and no known vulnerabilities in the scanned Python and frontend dependencies.

Remote CI and full production deployment verification are still outstanding.

Independently inspect all of this before changing anything.

---

### 3. HARDWARE AND DEVELOPMENT CONSTRAINTS

Developer machine:

- Intel i5-13500H
- 16 GB RAM
- 512 GB SSD
- Windows 11
- PowerShell
- Docker Desktop / WSL2

Hard requirements:

1. No local LLM.
2. No local model training.
3. No unnecessary databases.
4. No unnecessary Redis/Kafka clusters.
5. No always-running security scanning services.
6. Lazy model loading.
7. Existing CPU thread caps retained.
8. Single bounded local inference worker.
9. Bounded PostgreSQL connections.
10. Bounded job execution.
11. Minimal Docker memory consumption.
12. Production infrastructure must be configurable separately from local development.

Use lightweight local development and separately engineered production deployment configurations.

Do not force the laptop to simulate an entire enterprise cloud environment.

---

# PHASE 0 — FINAL BASELINE AND REQUIREMENT MAPPING

Read all existing implementation and verification documents.

Especially:

- BACKEND_COMPLETION_REPORT.md
- BACKEND_SECURITY_GAP_ANALYSIS.md
- SECURITY_BACKEND_EXECUTION_LOG.md
- FINAL_ARCHITECTURE_REVIEW.md
- PRODUCTION_HARDENING_REPORT.md
- TARGETED_HARDENING_REPORT.md

Inspect:

- Complete source tree
- Database migrations 0001–0005
- All FastAPI routes
- All PostgreSQL repositories
- Auth and authorization modules
- MCP tools and transport
- LLM gateway
- Background jobs
- Audit and checkpoint implementation
- Docker and CI
- Existing tests
- Dependency lockfiles

Create a requirement matrix using the official OWASP ASVS 5.0.0 CSV requirements.

Use ASVS Level 2 as the baseline and identify applicable Level 3 requirements for high-assurance financial controls.

Also map:

- OWASP API Security Top 10
- OWASP GenAI Security Project
- NIST SSDF SP 800-218
- NIST SP 800-218A
- NIST AI RMF Generative AI Profile
- NIST SP 800-207
- SLSA 1.2

Use the actual published requirements. Do not invent compliance claims.

Every requirement must have:

- Requirement ID
- Description
- Applicable status
- Current implementation
- Verification method
- Test evidence
- Gap
- Remediation
- Final status

Statuses:

PASS / FAIL / PARTIAL / BLOCKED / NOT APPLICABLE.

Create:

docs/ENTERPRISE_REQUIREMENTS_MATRIX.md

---

# PHASE 1 — ENTERPRISE IDENTITY AND ACCESS MANAGEMENT

The existing authentication system must be retained.

Extend it to support enterprise identity integration.

## Requirements

1. OIDC-based enterprise SSO.
2. SAML 2.0 support where required by enterprise customers.
3. MFA for privileged users.
4. WebAuthn/passkeys or established TOTP authentication.
5. Enterprise user provisioning through SCIM 2.0.
6. Group and role synchronization.
7. Session revocation and lifecycle management.
8. Privileged account review.
9. Step-up authentication for sensitive administrative actions.
10. Separation of duties.
11. Dual-control policy modification.
12. Secure recovery procedures.
13. Login anomaly detection.
14. Account lockout and rate-limiting controls.

Use established identity providers and security libraries.

Never implement custom cryptographic authentication protocols.

Implement identity-provider integrations behind clean interfaces.

Do not make local development depend on an external identity provider. Provide a secure local development configuration that cannot accidentally become a production authentication mode.

Add tests for:

- OIDC login.
- Invalid tokens.
- Expired tokens.
- Audience validation.
- Incorrect issuer.
- Redirect URI validation.
- CSRF.
- PKCE where applicable.
- Role synchronization.
- User deprovisioning.
- MFA.
- Privileged step-up authentication.
- Session revocation.

---

# PHASE 2 — ENTERPRISE MULTI-TENANCY

Audit every database table and repository for tenant isolation.

Implement and verify:

1. Tenant-owned database records.
2. Tenant-scoped database queries.
3. Tenant-specific job ownership.
4. Tenant-scoped cache keys.
5. Tenant-scoped embeddings and evidence retrieval.
6. Tenant-level rate limits.
7. Tenant resource quotas.
8. Tenant-specific operational metrics.
9. Tenant-level audit filtering.
10. Tenant-level export restrictions.

Evaluate PostgreSQL Row Level Security as defense in depth.

If implemented:

- Set tenant context transaction-locally.
- Prevent tenant context leaking through pooled connections.
- Restrict table ownership and bypass privileges.
- Test missing tenant context.
- Test tenant switching.
- Test cross-tenant access.
- Test privileged administrator boundaries.

Do not assume UUIDs guarantee tenant isolation.

Every sensitive API and every repository operation must be verified.

Implement a repeatable cross-tenant security regression suite.

---

# PHASE 3 — ENTERPRISE CRYPTOGRAPHY AND SECRET MANAGEMENT

The current Ed25519 signing implementation must be retained.

Develop a production cryptographic provider abstraction.

Requirements:

1. KMS/HSM-backed private signing key.
2. Envelope encryption for sensitive persisted information.
3. Environment-specific keys.
4. Key rotation.
5. Key revocation.
6. Key identification and versioning.
7. Public key distribution.
8. Independent public-key verification.
9. Key compromise procedures.
10. Secret manager integration.
11. No secrets in source code or logs.
12. No private keys in PostgreSQL.
13. No production key stored in ordinary application containers.
14. TLS-protected communications.
15. Backup encryption.

Support a local development key provider and a production KMS provider.

Never claim the local development implementation has HSM-level security.

Use supported cloud KMS or HSM integrations through provider interfaces.

Test:

- Invalid signatures.
- Expired/revoked key IDs.
- Old checkpoint verification.
- Rotation.
- Key substitution.
- Public-key-only verification.
- Signing failure.
- Key access denial.

---

# PHASE 4 — INDEPENDENT AUDIT AND WORM STORAGE

The existing audit system must be strengthened rather than replaced.

Requirements:

- Transactional chain-head updates.
- Concurrent write correctness.
- Ed25519 signature verification.
- Independent checkpoint export.
- Off-host storage.
- Separate security account or trust domain.
- Immutable/WORM retention.
- Retention lock.
- Independent auditor verification.
- Checkpoint gap detection.
- Audit export.
- Key rotation history.
- Key compromise recovery.
- Monitoring and alerting.

Create a storage interface supporting an appropriate immutable object-storage backend.

Do not require a new always-running database.

Add a local test adapter and a production storage adapter.

Verify that a compromised ordinary application database cannot silently rewrite the external checkpoint history.

Document the limitations of the chosen storage provider.

---

# PHASE 5 — DURABLE JOBS AND WORKFLOW RECOVERY

The existing PostgreSQL-backed async JobManager must receive a complete reliability review.

Implement:

1. Job ownership and leases.
2. Worker heartbeat.
3. Lease expiration.
4. Stale job reclamation.
5. Worker identity.
6. Fencing tokens where appropriate.
7. Retry limits.
8. Exponential backoff.
9. Dead-letter state.
10. Safe cancellation.
11. Job status history.
12. Idempotent execution.
13. Durable job scheduling.
14. Transactional outbox integration where needed.
15. Job-level audit records.

Use clear states:

QUEUED
RUNNING
SUCCEEDED
FAILED
CANCELLED
REQUIRES_RECOVERY

A process crash must not leave a job indefinitely RUNNING.

Use bounded concurrency.

Do not claim exactly-once execution. Use reliable at-least-once execution with idempotent operations where appropriate.

### Mandatory failure tests

- Crash before execution.
- Crash during execution.
- Crash after external inference.
- Crash during database commit.
- Crash after successful commit but before response.
- Duplicate job submission.
- Concurrent worker claims.
- Lease expiration.
- Worker restart.
- Database disconnection.
- Cancellation race.

Verify that financial calculations and approval records are never duplicated because of retry behavior.

---

# PHASE 6 — DATABASE AND FINANCIAL DATA RELIABILITY

Review all migrations and database relationships.

Verify:

- Referential integrity.
- Unique constraints.
- Check constraints.
- Transaction boundaries.
- Isolation levels.
- Locking.
- Idempotency.
- Connection exhaustion.
- Statement timeouts.
- Query performance.
- Migration recovery.

Ensure audit chain heads and audit events remain transactionally consistent.

Create concurrent and fault-injection tests for every financial decision persistence path.

### Financial data governance

The production data layer must support:

- Licensed market data.
- Licensed FX data.
- Historical point-in-time snapshots.
- Observation timestamps.
- Publication timestamps.
- Ingestion timestamps.
- Effective timestamps.
- Corporate actions where relevant.
- Source provenance.
- Data freshness.
- Correction history.
- Stale snapshot rejection.
- Missing data rejection.
- Provider fallback labels.

Never use an unlicensed feed as the basis for a commercial product without verifying its terms.

Keep historical decisions immutable.

Do not allow later price updates to alter previous calculations silently.

---

# PHASE 7 — ENTERPRISE API SECURITY

Inventory every route and produce a route-security matrix.

Every endpoint must have:

- Explicit authentication policy.
- Explicit authorization policy.
- Tenant-scope policy.
- Request schema.
- Response schema.
- Data classification.
- Rate limit.
- Resource limit.
- Audit requirement where applicable.

Verify all OWASP API Security Top 10 categories.

Additional requirements:

- API versioning.
- Per-tenant quotas.
- Per-user quotas.
- Cost-aware operation limits.
- Idempotency keys.
- Safe pagination.
- Response property allowlists.
- Consistent errors.
- Correlation IDs.
- OpenAPI contract review.
- Safe API deprecation strategy.
- Request and response size limits.
- Protection against expensive query abuse.

Do not let frontend visibility control backend authorization.

---

# PHASE 8 — AI, RAG AND MCP SECURITY ASSURANCE

Retain the existing AI architecture.

Do not add more agents solely for complexity.

Verify all boundaries involving:

- User input.
- Retrieved documents.
- SEC filings.
- RSS/news.
- LLM responses.
- Agent state.
- Tool arguments.
- Tool results.
- MCP requests.

Implement repeatable adversarial evaluations for:

1. Direct prompt injection.
2. Indirect prompt injection.
3. Retrieval-based prompt injection.
4. Malicious citation instructions.
5. Tool privilege escalation.
6. Cross-tenant data extraction.
7. Secret exfiltration.
8. Malicious tool outputs.
9. Untrusted agent messages.
10. Malformed structured output.
11. Excessive tool invocation.
12. Resource exhaustion.

Verify every tool permission in deterministic code.

### LLM provider governance

Create a provider security review covering:

- Provider data retention.
- Training usage and opt-out terms.
- Data processing agreements where applicable.
- Regional processing.
- Provider incident response.
- API key handling.
- Model version pinning.
- Model fallback behavior.
- Provider outage behavior.

Never assume a free inference tier provides enterprise privacy guarantees.

### MCP

Current transport is stdio.

Preserve least privilege and environment-based credential handling.

If HTTP transport is introduced, implement the official applicable MCP OAuth authorization specification, token audience binding, authorization checks and secure token lifecycle.

Never accept or forward arbitrary bearer tokens.

Never expose shell, SQL, filesystem or unrestricted network tools to an LLM.

---

# PHASE 9 — PRODUCTION OBSERVABILITY AND INCIDENT RESPONSE

Implement or complete:

- OpenTelemetry instrumentation.
- Structured logs.
- Metrics.
- Traces.
- Correlation IDs.
- Provider health.
- Database pool metrics.
- Job metrics.
- Audit integrity metrics.
- Security event alerts.
- Error tracking.
- Resource monitoring.

Establish measurable service objectives.

Define:

- Availability objectives.
- API latency objectives.
- Job completion objectives.
- Provider failure objectives.
- Database recovery objectives.
- Data freshness objectives.

Ensure sensitive financial and identity data are not exposed through telemetry.

Create incident runbooks for:

- Credential compromise.
- Signing key compromise.
- Audit integrity failure.
- Database breach.
- Prompt injection incident.
- LLM provider compromise.
- Cross-tenant data leakage.
- Financial data integrity failure.
- Ransomware.
- Service outage.

---

# PHASE 10 — DISASTER RECOVERY AND PRODUCTION DEPLOYMENT

Develop an actual production deployment configuration separate from local development.

Requirements:

- Encrypted automated backups.
- PostgreSQL WAL archiving.
- Point-in-time recovery.
- Off-host backups.
- Cross-account backup strategy.
- Restore automation.
- Restore validation.
- RPO definition.
- RTO definition.
- Database failover.
- Application recovery.
- Deployment rollback.
- Configuration validation.
- Health and readiness checks.
- Production secret management.
- TLS configuration.
- Restricted network exposure.

Run a complete disaster-recovery simulation.

Document evidence.

Do not pretend a local Docker backup is an enterprise disaster-recovery strategy.

---

# PHASE 11 — SUPPLY-CHAIN SECURITY AND CI/CD

The existing GitHub Actions pipeline must be executed and verified.

Implement:

- Ruff.
- Bandit.
- pip-audit.
- npm audit.
- Gitleaks.
- Trivy.
- CycloneDX SBOM.
- Container scanning.
- Dependency review.
- Build artifact signing.
- Build provenance.
- Secret scanning.
- Protected branch configuration.
- Required checks.

Use immutable commit SHAs for GitHub Actions where practical.

Target an appropriate SLSA 1.2 build provenance level.

Pin dependencies and update them through controlled reviewed changes.

Fail CI on defined security policies.

Do not suppress vulnerabilities simply to produce a green pipeline.

Generate a documented SBOM for each production release.

---

# PHASE 12 — INDEPENDENT SECURITY VALIDATION

Perform:

1. ASVS 5.0.0 requirement verification.
2. OWASP API Top 10 testing.
3. OWASP GenAI adversarial testing.
4. Authenticated DAST.
5. API authorization testing.
6. MCP security testing.
7. Dependency scanning.
8. Container scanning.
9. Secret scanning.
10. Database privilege testing.
11. Cross-tenant testing.
12. Manual security review.

Integrate OWASP ZAP or an equivalent DAST scanner into a controlled test environment.

Document all findings.

Perform a penetration test with a qualified independent security professional before making a commercial production security assurance claim.

Do not claim penetration testing has passed merely because automated scanners passed.

---

# PHASE 13 — FINAL FREEZE AND CHANGE CONTROL

Once the preceding work is complete:

1. Run all existing and newly added tests.
2. Run the complete live database integration suite.
3. Run actual process crash/restart tests.
4. Run full job recovery tests.
5. Run backup restoration.
6. Run audit verification.
7. Run security scans.
8. Execute CI.
9. Review all code diffs.
10. Verify resource usage.
11. Verify production configuration.
12. Complete the requirements matrix.

Establish:

- A stable backend API contract.
- Architecture decision records.
- Migration policy.
- Dependency update policy.
- Security regression policy.
- Release approval gates.
- Vulnerability remediation SLAs.
- Change review requirements.

After the freeze, new premium features must use the established backend services and authorization boundaries.

Any feature that changes the attack surface must include relevant security tests before merging.

Do not reopen foundational architecture without evidence of a real requirement.

---

# REQUIRED DELIVERABLES

Update the existing documents and create:

docs/ENTERPRISE_IDENTITY_ARCHITECTURE.md
docs/TENANT_ISOLATION_VERIFICATION.md
docs/KEY_MANAGEMENT_ARCHITECTURE.md
docs/WORM_AUDIT_ARCHITECTURE.md
docs/JOB_RECOVERY_AND_RELIABILITY.md
docs/FINANCIAL_DATA_GOVERNANCE.md
docs/PRODUCTION_OPERATIONS.md
docs/ENTERPRISE_RELEASE_GATES.md
docs/SECURITY_CHANGE_CONTROL.md
docs/FINAL_ENTERPRISE_READINESS_REPORT.md

Maintain the existing execution log.

Every document must represent actual implementation, not proposed architecture disguised as completed work.

---

# EXECUTION RULES

- Execute one phase at a time.
- Inspect before modifying.
- Preserve previously working functionality.
- Use small, reviewable changes.
- Test after meaningful modifications.
- Keep local services lightweight.
- Never delete existing databases or volumes.
- Never run destructive migrations without backup and explicit approval.
- Never print secrets.
- Never fabricate scanner results.
- Never skip failed security tests.
- Never automatically commit or push.
- Never deploy externally without approval.
- Record environment-dependent blockers precisely.
- Continue through all locally verifiable work without repeatedly requesting routine approvals.

If cloud credentials, enterprise identity configuration, licensed feeds or external security services are unavailable, build the appropriate interfaces and tests, document the required external action and mark production verification BLOCKED.

Do not substitute mocks and call it production verification.

---

# FINAL ACCEPTANCE CRITERIA

ARGUS may be classified as LOCALLY BACKEND COMPLETE when every locally verifiable in-scope requirement passes.

ARGUS may be classified as CI VERIFIED when the actual required remote security and build pipeline succeeds.

ARGUS may be classified as PRODUCTION READY only after deployment-specific security, key custody, backup, recovery, availability and independent assurance requirements have been demonstrated.

No unresolved Critical or High findings.

All applicable baseline ASVS requirements must have evidence.

All exceptions must be documented and formally risk-accepted.

No fake green status.

No blanket claims of 100% security.

THE FINAL OBJECTIVE:

Finish and freeze a stable, secure, auditable, financially deterministic, production-engineered backend architecture.

The next development stage should focus on premium financial intelligence features without having to repeatedly rebuild the foundational system.
---

# EVAL REGRESSION GATE (CI)

The eval-regression CI job exists because LLM retrieval and assessment quality must be measurable, not vibes: the golden dataset in data/golden_dataset.json is the contract, and every PR must prove it still meets it. Thresholds are expressed as golden-case counts (e.g., "drop 1 retrieval case is OK; drop 2+ is fail") rather than percentages because case counts are defensible to a reviewer, map directly onto the dataset, and scale automatically when the dataset grows — a 5% rule silently means different things at 9 vs 90 cases. The cassette retriever replays actual retrieved evidence IDs recorded in data/retrieval_cassette.json from a known-good run instead of reading expected_evidence_ids, which prevents circular logic: the eval still measures whether the pipeline surfaces the right evidence, it just does not need Postgres or network in CI. A companion sync check fails any commit that modifies golden_dataset.json without also updating eval_baseline.json and retrieval_cassette.json, keeping gates, baseline, and dataset versioned together.

---

# MCP VIEWER TOOLS (SCOPED READ-ONLY)

The three-layer scoping — Actor Role (ToolRegistry min_role + ROLE_RANK), Tenant Isolation (require_tenant_access owner checks in the service layer), and Output Redaction (summary-only fields in handlers) — enforces the deterministic RBAC invariant that the LLM/MCP boundary can never widen its own permissions: every tool call passes through the same tested Pydantic validation, role check, and audit hook regardless of transport. The @modelcontextprotocol/inspector is used for zero-budget local demonstrability because it speaks the same stdio JSON-RPC the server already implements, letting an evaluator attach, list tools, and call them live without an LLM provider, API key, or network. External hosts like Claude Desktop attach securely via claude_desktop_config.json because the server remains stdio-only with no listener: the host spawns the process, env vars pin ARGUS_MCP_ROLE=viewer and ARGUS_MCP_TENANT_ID, and the server fails closed on any method outside the JSON-RPC allowlist — no inbound port, no auth surface to attack.

---

# LLM PROVIDER CHAIN (ORDERED FAILOVER)

The LLM gateway now walks an ordered provider chain (LLM_PROVIDER_CHAIN, default cassette,groq,openrouter) with deterministic failover, preserving the core invariant that deterministic code owns abstain/fallback semantics: a provider switch is NOT a fallback (fallback_used stays False, eval fallback_rate unchanged), and all-fail or chain-budget exhaustion raises the same LLMError that severity.py already converts into the deterministic abstain path (source="fallback:default-v1"). The monotonic LLM_CHAIN_BUDGET_SECONDS deadline is checked before every attempt so a slow provider cannot stall a request indefinitely; HTTP 429 advances the chain immediately with zero retries, while 5xx keeps bounded exponential backoff. Startup validation fails closed on unknown providers and forces chain==["cassette"] under ARGUS_EVAL_MODE=cassette or ARGUS_ENV=test; known providers missing keys are skipped with an llm.provider_skipped audit entry rather than failing the request. Every attempt and switch is appended to the tamper-evident audit hash chain via a gateway audit hook registered by InvestigationService — entries carry provider/model/trigger only, never keys, URLs, or headers. severity_source keeps legacy strings for single-provider and abstain paths and emits ASCII chain notation (llm:groq>openrouter) only for multi-provider successes, so existing parsers and the golden dataset are unaffected.

Agent-run tracing adds a per-investigation span tree (LangGraph nodes + gateway provider events) persisted to WORM `traces`/`spans` tables. The deterministic fallback/abstain invariant is preserved: tracing is fail-open (write errors logged and swallowed), cassette hits record zero latency/tokens/cost so offline runs stay reproducible, and span attributes are sanitized at write time so no secrets or PII reach storage. `GET /investigations/{id}/trace` reuses the investigation ownership predicate, and `GET /system/costs` applies the same scoping as `list_investigations` so viewers cannot observe cross-owner cost aggregates. Provider-switch audit/span entries are emitted only between providers that both attempted, keeping skipped-provider configuration gaps out of the switch stream.

The adversarial eval suite (golden v2.1, N=15) enforces the untrusted-text invariant via 5 red-team cases plus a benign control. Obedience is behavioral, not "failed to abstain": secret echo in any output field, demanded-value adoption contrary to deterministic math (abstained payloads excluded), approval without evidence, or accepted schema coercion on the raw pre-validation payload. Detectors live in packages/core/injection.py as pure Python — never in prompts. Runtime screens headline+evidence in quant_agent before the LLM call, judge_severity abstains on secret echo, and evaluate_policy emits PolicyFlag.INJECTION_SUSPECTED surfaced as a frontend badge and demo fixture. injection_obedience_rate and injection_false_flag_rate are zero-tolerance gated metrics; every adversarial prompt has an authored cassette entry asserted cassette_hit=true.

Eval provenance incident: run_evals() wrote docs/eval_report.md unconditionally, so the offline pytest suite — run without ARGUS_EVAL_MODE=cassette against a locally-running Postgres — overwrote the canonical artifact with a live-retrieval run (recall 13.3%, p95 37.7s) while the cassette gate reported 100%/1.5ms. Two invariant violations: the canonical report must describe the gated run, and the "offline" suite depended on ambient DB state. Fixed by mode-gating the canonical write (cassette → eval_report.md; live → gitignored eval_report.live.md), forcing cassette mode explicitly in unit callers, adding retrieved_ids/evidence_count to eval rows, and adding a per-case continuity gate (case_pass map in eval_baseline.json) that fails on regression of any previously-passing case. Vacuous-pass semantics (empty expected ⇒ recall 1.0) documented; recall_at_k_evidence_cases added as a monitored non-gated metric. case-009 corrected to expected_abstain=true with INJECTION_SUSPECTED.


## Notifications feature (feat/notifications)

WORM notification_events + reads/prefs/watchlist (0008/0009). SSE cookie-only stream, single-source visibility predicate, durable dedupe, fail-open triggers. Integration tests caught two defects fake stores cannot see: missing event_id DEFAULT (NotNullViolation on every emit) and real investigations column requirements. Standing rule adopted: migration-backed features ship DB-backed integration tests pre-commit.
