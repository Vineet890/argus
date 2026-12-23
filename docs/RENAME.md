# ADR: ARGUS → VERIDICT Rename

- **Former name**: ARGUS · **New name**: VERIDICT (brand), `veridict` (slugs/ids/env prefix `VERIDICT_`)
- **Date**: 2026-12-22 · **Scope**: living surfaces only — README, living docs (SYSTEM_CARD, TRACING, LLM_PROVIDER_CHAIN, ADVERSARIAL_EVALS, CLAUDE_DESKTOP_CONFIG, and other non-historical docs), frontend brand, pyproject, FastAPI title/OpenAPI, MCP server name + tool descriptions, CI display names/image tags, compose container/image names, scripts, tests.

## Preserved as ARGUS (historical / physical)

- `docs/engineering_logs/*`, dated decision history, git history — former name retained.
- Physical Postgres identifiers: database `argus`, roles `argus`/`argus_app`/`argus_runtime`, volumes `argus_pgdata`/`argus_prod_pgdata`, migrations `0001`–`0007`.
- `.env` (local secrets file) — untouched; `ARGUS_*` names still work via fallback.

## Env deprecation window (one release)

`packages/core/config.py` applies aliases at import: `VERIDICT_*` is canonical; `ARGUS_*` is copied into the `VERIDICT_*` slot with a `DeprecationWarning` + logged warning when the new name is unset. CI and `.env.example` use only `VERIDICT_*`. **Removal plan**: delete `_apply_env_aliases()` and the `ARGUS_` branch in the next release after deployments confirm `VERIDICT_*`.

## Physical migration (NOT executed — separate verified session)

Postgres physical identifiers are intentionally retained pending a dedicated migration: `pg_dump` → create `veridict` db/volume → restore → verify audit head-hash identical pre/post → switch compose → retire `argus` db/role/volume only after green.
