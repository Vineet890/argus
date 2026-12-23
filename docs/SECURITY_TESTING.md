# VERIDICT — Security Testing Guide

## Test Layers

1. **Fast offline unit & domain tests** (`55` tests): `tests/unit/` (excluding `TestClient` suites). No DB, no network, no ML model downloads.
   ```powershell
   uv run pytest -m "not integration" --ignore=tests/unit/test_api.py --ignore=tests/unit/test_production_hardening.py --ignore=tests/unit/test_targeted_hardening.py --ignore=tests/unit/test_security_regression_suite.py -q
   ```
2. **API, RBAC, hardening, targeted & security regression tests** (`55` tests, run outside Windows sandbox due to `asyncio` loopback `socket.accept()`):
   - `tests/unit/test_api.py` (7 tests)
   - `tests/unit/test_production_hardening.py` (5 tests)
   - `tests/unit/test_targeted_hardening.py` (27 tests: 16 IPv4/IPv6/CGNAT cases, zone IDs, fallback SSRF, `list_models` cap, XXE/DTD/billion-laughs, oversized XML, logout CSRF, viewer owner scope, fallback metadata, fault injection, Compose password)
   - `tests/unit/test_security_regression_suite.py` (16 tests: Ed25519 sign/verify/rotation, auth idle/absolute/concurrent/fixation, `/v1` & `/ready` & `/system/metrics` & login `429`, `max_tokens` & metrics, 8-scenario prompt-injection matrix, strict MCP JSON-RPC & redaction, concurrent duplicate events & approvals & rollback, async job lifecycle & retention, deterministic fuzzing of JSON/URL/event parsers)
   ```powershell
   uv run pytest tests/unit/test_api.py tests/unit/test_production_hardening.py tests/unit/test_targeted_hardening.py tests/unit/test_security_regression_suite.py -q
   ```
3. **Live PostgreSQL + cached model integration tests** (`14` tests):
   ```powershell
   uv run pytest -m integration -q
   ```
4. **Static & dependency scanners**:
   ```powershell
   uvx ruff check --select F401,BLE001,B017 packages services tests
   uvx bandit -r packages services -ll -f txt -q
   uvx pip-audit --progress-spinner off
   Set-Location frontend; npm audit --json
   ```
5. **What is NOT yet run locally**: `gitleaks`, `trivy` container scan + SBOM, GitHub Actions CI, and dynamic scanning (OWASP ZAP) against a staging deployment. Never claim those passed without actual run output.
