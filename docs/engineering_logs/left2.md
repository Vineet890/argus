Perform an independent principal-level architecture and security review of the current ARGUS repository. Do not add product features or perform a large refactor.

Verify the actual source code rather than trusting previous execution reports.

1. Inspect all uncommitted diffs and identify regressions, insecure defaults, unused code and architectural inconsistencies.
2. Verify every outbound HTTP path uses the intended SSRF-safe implementation, including async clients, redirects, TLS validation and IPv4/IPv6 handling.
3. Review tenant isolation, RBAC, IDOR, session lifecycle, CSRF, password hashing and MCP tool permissions.
4. Review the HMAC checkpoint design. Document the transition requirements for Ed25519, external private-key management, public verification and external immutable storage.
5. Produce a fresh post-migration PostgreSQL backup and verify a clean restore of the current four-migration schema, preserving representative records.
6. Verify the runtime database role cannot perform administrative or prohibited audit operations.
7. Execute the GitHub Actions security workflow and report actual Ruff, Bandit, pip-audit, Gitleaks, npm audit and Trivy findings. Do not claim scanner success without results.
8. Measure application and PostgreSQL memory and CPU together under idle, normal investigation and bounded concurrent load. Stay within the local 16 GB RAM laptop constraints.
9. Re-run the complete unit, API, integration and process-restart E2E suites.
10. Produce docs/FINAL_ARCHITECTURE_REVIEW.md with severity-ranked findings, evidence, exact commands, remaining risks and a clear release-readiness assessment.
11. Propose logical Git commits grouped by P0, P1 and P2. Do not commit or push without permission.

Preserve functionality. Do not invent test results. Do not call ARGUS enterprise production-ready solely because all tests pass.