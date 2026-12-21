Act as a principal software architect and senior application security engineer. Fix the verified findings from docs/FINAL_ARCHITECTURE_REVIEW.md. Do not introduce new product features, redesign existing modules, or perform unrelated refactoring.

PRIORITY 0 — LLM FALLBACK SSRF:
1. Fix H-1 in packages/core/llm.py. HTTPS prefix validation is insufficient. Use explicit provider hostname allowlisting and the existing SSRF-safe IP-pinned HTTP transport. Revalidate every redirect. Reject arbitrary fallback URLs at startup. Never forward provider credentials to an untrusted destination.
2. Add tests for loopback, private, link-local, reserved, CGNAT, IPv6, redirect-to-private, DNS rebinding and invalid HTTPS hosts.

PRIORITY 1 — NETWORK AND INPUT SECURITY:
3. Fix M-1 in packages/core/net_security.py. Explicitly reject 100.64.0.0/10, handle IPv6 zone-ID parsing errors safely and test IPv4-mapped IPv6 and other special address forms.
4. Fix M-2 in packages/data/news.py. Replace unsafe ElementTree parsing with defusedxml. Test entity expansion, DOCTYPE, external entities and oversized XML.
5. Fix the cookie logout CSRF issue. Preserve correct session revocation and add regression tests.
6. Fix the viewer owner-scoping logic and ensure all sensitive resource access is tenant- and owner-scoped as intended.
7. Fix list_models response limits and validate every externally controlled pagination/limit parameter.
8. Make Docker Compose fail closed when POSTGRES_PASSWORD is missing. Never use an empty/default production password.

PRIORITY 1 — FINANCIAL AUDIT CORRECTNESS:
9. Fix M-3 in packages/core/service.py. Investigation completion and its corresponding audit event must not produce inconsistent states. Use an atomic PostgreSQL transaction where possible or a transactional outbox pattern. Never silently lose audit history or claim completion before durable persistence.
10. Fix M-4 in packages/core/severity.py. Preserve fallback provider, model, response and hash metadata using the correct completion method.
11. Add fault-injection tests simulating database failures between state persistence and audit recording.

CODE QUALITY:
12. Review all 137 Ruff findings. Fix genuine defects, unused imports and blind exception catches. Do not blindly apply broad formatting changes or suppress entire rule categories.
13. Preserve existing architecture, CPU thread caps, lazy model loading, bounded concurrency and all existing behavior.

VERIFICATION:
14. Run all 81 existing tests and add targeted regression tests for every fix.
15. Run ruff, bandit, pip-audit and npm audit. Report actual results. Do not claim Gitleaks, Trivy or GitHub Actions passed unless actually executed.
16. Run the complete integration and process-restart E2E suites.
17. Produce docs/TARGETED_HARDENING_REPORT.md with before/after findings, exact commands, test results and remaining risks.
18. Inspect git diff carefully. Do not commit, push or modify unrelated files. Do not claim production readiness.

Make small, reviewable changes and stop if a fix requires an architectural decision that could compromise existing guarantees.