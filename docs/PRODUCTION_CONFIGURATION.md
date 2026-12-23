# VERIDICT — Production Configuration Reference

> Placeholder template: `.env.example` (never commit `.env`).

## Mandatory Production Environment Variables
| Variable | Requirement | Notes |
|---|---|---|
| `VERIDICT_ENV` | `production` | Disables `/docs`, `/redoc`, `/openapi.json`; enables `Secure` cookie + HSTS; enforces `argon2-cffi`; blocks `auth_disabled_loopback_dev`. |
| `DATABASE_URL` | Non-superuser `veridict_runtime` DSN | Must NOT be superuser `veridict`. |
| `MIGRATION_DATABASE_URL` | Owner/migration DSN | Used solely by `packages/db/migrate.py`. |
| `POSTGRES_PASSWORD` | Strong random secret | `docker-compose.yml` fails closed (`:?`) if unset. |
| `VERIDICT_SESSION_SECRET` | Random secret | Validated at startup in `production`. |
| `VERIDICT_AUDIT_SIGNING_KEY` | External secret (or KMS Ed25519) | Never stored inside Postgres. |
| `GROQ_API_KEY` | Valid Groq key | Single LLM gateway only. |
| `LLM_FALLBACK_URL` + `LLM_FALLBACK_ALLOWED_HOSTS` | HTTPS + explicit host allowlist | Startup fails closed if missing allowlist or targeting forbidden IP. |
| `VERIDICT_CORS_ORIGINS` | Exact origins CSV | Wildcard `*` rejected at startup. |

## Session, Rate-Limit & Compute Controls
- `VERIDICT_SESSION_TTL_SECONDS` (`3600`), `VERIDICT_SESSION_IDLE_TIMEOUT_SECONDS` (`1800`), `VERIDICT_SESSION_ABSOLUTE_TTL_SECONDS` (`28800`), `VERIDICT_MAX_CONCURRENT_SESSIONS` (`5`).
- `VERIDICT_RATE_LIMIT_PER_MIN` (`60`), `VERIDICT_LOGIN_RATE_LIMIT_PER_MIN` (`10`), `VERIDICT_MAX_BODY_BYTES` (`65536`).
- `LLM_MAX_TOKENS` (`512`), `LLM_TIMEOUT_SECONDS` (`20`), `LLM_MAX_RETRIES` (`2`), `LLM_MAX_PROMPT_CHARS` (`24000`), `LLM_MAX_RESPONSE_BYTES` (`65536`).
- `OMP_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, `OPENBLAS_NUM_THREADS=1`, `TOKENIZERS_PARALLELISM=false`, `VERIDICT_TORCH_THREADS=2`, `VERIDICT_TORCH_INTEROP_THREADS=1`, `VERIDICT_DB_POOL_SIZE=4`, `VERIDICT_DB_STATEMENT_TIMEOUT_MS=5000`.
- `HF_HUB_OFFLINE=1` when embedding/reranker models are already cached locally.
