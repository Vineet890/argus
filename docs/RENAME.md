# ADR: ARGUS → VERIDICT Rename

- **Former name**: ARGUS · **New name**: VERIDICT (brand), `veridict` (slugs/ids/env prefix `VERIDICT_`)
- **Date**: 2026-12-22 · **Scope**: living surfaces only — README, living docs (SYSTEM_CARD, TRACING, LLM_PROVIDER_CHAIN, ADVERSARIAL_EVALS, CLAUDE_DESKTOP_CONFIG, and other non-historical docs), frontend brand, pyproject, FastAPI title/OpenAPI, MCP server name + tool descriptions, CI display names/image tags, compose container/image names, scripts, tests.

## Preserved as ARGUS (historical / physical)

- `docs/engineering_logs/*`, dated decision history, git history — former name retained.
- ~~Physical Postgres identifiers~~ — **migrated 2026-12-22** (see below). Historical engineering logs still reference `argus_*` names.
- `.env` (local secrets file) — untouched; `ARGUS_*` names still work via fallback.

## Env deprecation window (one release)

`packages/core/config.py` applies aliases at import: `VERIDICT_*` is canonical; `ARGUS_*` is copied into the `VERIDICT_*` slot with a `DeprecationWarning` + logged warning when the new name is unset. CI and `.env.example` use only `VERIDICT_*`. **Removal plan**: delete `_apply_env_aliases()` and the `ARGUS_` branch in the next release after deployments confirm `VERIDICT_*`.

## Physical migration (EXECUTED — chore/physical-migration)

Completed via dump/restore on a fresh `veridict_pgdata` volume:

- Database `argus` → `veridict`; bootstrap role `argus` → `veridict_admin`; group role `argus_app` → `veridict_app`; login role `argus_runtime` → `veridict_runtime` (membership preserved: `veridict_runtime IN veridict_app`).
- Volume `argus_pgdata` retired; `veridict_pgdata` (and `veridict_prod_pgdata` in compose.prod) now canonical. Old `argus_pgdata` volume is no longer referenced by compose.
- Dump identifiers rewritten pre-restore (`OWNER TO`, `GRANT ... TO` role names) so the restored catalog is self-consistent under the new names.
- **WORM continuity verified**: `audit_chain_head` last_sequence=252, last_hash=`93f99372eb69d692b90951ab28c436d143c90d38f5c0c6889c771432a7d53a71` — identical before and after migration.
- Migration ledger survived intact: runner reports `Applied migrations: []` on the restored database.
- `tests/integration/test_app_role_privileges.py` now loads `.env` via `load_dotenv()` and uses `veridict_*` DSN defaults — app-role privilege tests exercise the real runtime credentials.
