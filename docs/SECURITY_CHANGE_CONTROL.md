# VERIDICT — Security Change Control & Architecture Freeze

## Freeze Policy
The foundational backend, security, audit, and data-layer architecture (`packages/core`, `packages/db`, `services/api`, `services/mcp`, `migrations/0001`–`0006`) is now **frozen** for feature expansion. Future product work must build on these services and authorization boundaries rather than bypassing or rewriting them.

## Mandatory Change Rules
1. **API Contract Stability**: Breaking changes require a new version prefix (e.g., `/v2`) and deprecation window; existing `/v1` contracts remain backwards compatible.
2. **Additive Migrations Only**: Never drop tables/columns or destroy `veridict_pgdata`; take and verify a backup before applying migrations.
3. **Security Regression Requirement**: Any change affecting auth, RBAC, tenancy, outbound HTTP, XML/HTML parsing, LLM prompts/tools, MCP, or financial math must include targeted regression tests before merge.
4. **Dependency Updates**: Pin via `uv.lock` and `frontend/package-lock.json`; review advisories (`pip-audit`, `npm audit`) before merging. No silent vulnerability suppression.
5. **Dual Control for Risk Policy**: Production policy threshold changes require two distinct administrators via `policy_change_requests` (`DualControlPolicyWorkflow`).
6. **No Auto-Commits / No Unreviewed Deploys**: All changes require explicit human review and CI status checks once branch protection is enabled.
