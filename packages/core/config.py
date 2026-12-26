"""Central runtime configuration for VERIDICT with safe laptop defaults."""

from __future__ import annotations

import ipaddress
import logging
import os
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = REPO_ROOT / "migrations"
DATA_DIR = REPO_ROOT / "data"
CASSETTE_PATH = DATA_DIR / "cassettes.json"
GOLDEN_PATH = DATA_DIR / "golden_dataset.json"
DOCS_DIR = REPO_ROOT / "docs"
REPORT_PATH = DOCS_DIR / "eval_report.md"

DEMO_DISCLAIMER = (
    "Decision-support demonstration — not a trading or investment instruction."
)

_LEGACY_ENV_PREFIX = "ARGUS_"
_ENV_PREFIX = "VERIDICT_"
_ENV_WARNED: set[str] = set()


def _apply_env_aliases() -> None:
    """Deprecation window (one release): VERIDICT_* is canonical; ARGUS_*
    is still honored by copying it into the VERIDICT_* slot with a warning.
    Removal plan: delete this shim and the ARGUS_ branch in a follow-up
    release once deployments have migrated (see docs/RENAME.md)."""
    for key, value in list(os.environ.items()):
        if not key.startswith(_LEGACY_ENV_PREFIX):
            continue
        new_key = _ENV_PREFIX + key[len(_LEGACY_ENV_PREFIX):]
        if new_key in os.environ:
            continue
        os.environ[new_key] = value
        if key not in _ENV_WARNED:
            _ENV_WARNED.add(key)
            warnings.warn(
                f"{key} is deprecated; use {new_key} instead "
                "(ARGUS_* env names are removed next release)",
                DeprecationWarning,
                stacklevel=2,
            )
            logging.getLogger("veridict.config").warning(
                "deprecated env alias %s -> %s", key, new_key
            )


_apply_env_aliases()


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    env: Literal["development", "test", "production"] = "development"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173"]
    )
    auth_disabled_loopback_dev: bool = False
    session_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    session_idle_timeout_seconds: int = Field(default=1800, ge=60, le=86400)
    session_absolute_ttl_seconds: int = Field(default=28800, ge=60, le=7 * 86400)
    max_concurrent_sessions: int = Field(default=5, ge=1, le=50)
    login_rate_limit_per_min: int = Field(default=10, ge=1, le=120)
    max_body_bytes: int = Field(default=65536, ge=1024, le=1_048_576)
    rate_limit_per_min: int = Field(default=60, ge=1, le=1000)
    rate_limit_rpm: int = Field(default=100, ge=1, le=100000)
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=86400)

    db_pool_size: int = Field(default=4, ge=1, le=10)
    db_statement_timeout_ms: int = Field(default=5000, ge=100, le=60000)

    omp_num_threads: int = Field(default=2, ge=1, le=8)
    mkl_num_threads: int = Field(default=2, ge=1, le=8)
    openblas_num_threads: int = Field(default=1, ge=1, le=4)
    torch_num_threads: int = Field(default=2, ge=1, le=8)
    torch_num_interop_threads: int = Field(default=1, ge=1, le=4)
    embed_batch_size: int = Field(default=8, ge=1, le=64)

    retrieval_candidates: int = Field(default=20, ge=1, le=50)
    rerank_pool_size: int = Field(default=10, ge=1, le=30)
    retrieval_top_k: int = Field(default=3, ge=1, le=10)

    llm_primary_provider: str = "groq"
    llm_primary_model: str = "openai/gpt-oss-20b"
    llm_fallback_provider: str | None = None
    llm_fallback_model: str | None = None
    llm_fallback_url: str | None = None
    llm_fallback_allowed_hosts: list[str] = Field(default_factory=list)
    llm_timeout_seconds: float = Field(default=20.0, gt=0.1, le=120.0)
    llm_max_tokens: int = Field(default=512, ge=32, le=4096)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_max_prompt_chars: int = Field(default=24000, ge=500, le=100_000)
    llm_max_response_bytes: int = Field(default=65536, ge=1024, le=524_288)
    llm_circuit_failures: int = Field(default=3, ge=1, le=20)
    llm_circuit_cooldown_seconds: float = Field(default=30.0, gt=0.1, le=600.0)
    llm_rate_limit_per_min: int = Field(default=30, ge=1, le=300)
    llm_provider_chain: list[str] = Field(
        default_factory=lambda: ["cassette", "groq", "openrouter"]
    )
    llm_chain_budget_seconds: float = Field(default=60.0, ge=5.0, le=300.0)
    llm_provider_overrides: dict[str, dict[str, Any]] = Field(default_factory=dict)

    price_max_age_seconds: int = Field(default=86400, ge=60, le=7 * 86400)
    fx_max_age_seconds: int = Field(default=86400, ge=60, le=7 * 86400)

    max_graph_steps: int = Field(default=6, ge=1, le=20)
    max_llm_calls: int = Field(default=2, ge=1, le=10)
    max_tool_calls: int = Field(default=6, ge=1, le=20)

    @model_validator(mode="after")
    def validate_security_invariants(self) -> "Settings":
        if self.auth_disabled_loopback_dev:
            if self.env == "production":
                raise ValueError(
                    "auth_disabled_loopback_dev cannot be enabled in production"
                )
            if not is_loopback_host(self.host):
                raise ValueError(
                    "auth_disabled_loopback_dev requires a loopback bind host"
                )
        if "*" in self.cors_origins:
            raise ValueError("wildcard '*' CORS origin is not allowed")
        if self.llm_fallback_url:
            from packages.core.net_security import UnsafeURLError, validate_outbound_url

            if not self.llm_fallback_allowed_hosts:
                raise ValueError(
                    "llm_fallback_allowed_hosts must be explicitly set when llm_fallback_url is configured"
                )
            try:
                validate_outbound_url(
                    self.llm_fallback_url,
                    self.llm_fallback_allowed_hosts,
                    check_dns=False,
                )
                # Reject literal private/loopback/CGNAT/reserved IPs at startup too.
                from urllib.parse import urlparse

                host = (urlparse(self.llm_fallback_url).hostname or "").strip()
                try:
                    ipaddress.ip_address(host)
                except ValueError:
                    pass
                else:
                    validate_outbound_url(
                        self.llm_fallback_url,
                        self.llm_fallback_allowed_hosts,
                        check_dns=True,
                    )
            except UnsafeURLError as exc:
                raise ValueError(f"Unsafe llm_fallback_url: {exc}") from exc
        known_providers = {"cassette", "groq", "openrouter", "fallback_openai_compat"}
        if not self.llm_provider_chain:
            raise ValueError("llm_provider_chain must not be empty")
        for name in self.llm_provider_chain:
            if name not in known_providers:
                raise ValueError(f"Unknown LLM provider in chain: {name!r}")
        cassette_only = (
            os.getenv("VERIDICT_EVAL_MODE", "").strip().lower() == "cassette"
            or os.getenv("VERIDICT_ENV", "").strip().lower() == "test"
        )
        if cassette_only and self.llm_provider_chain != ["cassette"]:
            # load_settings forces this before validation; unreachable in
            # practice, kept as a fail-closed guard for direct Settings().
            raise ValueError(
                "Cassette eval/test mode requires LLM_PROVIDER_CHAIN=cassette"
            )
        return self


def load_settings() -> Settings:
    env_name = os.getenv("VERIDICT_ENV", "development").strip().lower()
    cors_raw = os.getenv("VERIDICT_CORS_ORIGINS")
    cors = (
        _split_csv(cors_raw)
        if cors_raw is not None
        else ["http://127.0.0.1:5173", "http://localhost:5173"]
    )
    fallback_provider = os.getenv("LLM_FALLBACK_PROVIDER", "").strip() or None
    fallback_model = os.getenv("LLM_FALLBACK_MODEL", "").strip() or None
    fallback_url = os.getenv("LLM_FALLBACK_URL", "").strip() or None
    fallback_hosts = _split_csv(os.getenv("LLM_FALLBACK_ALLOWED_HOSTS"))
    chain = [
        item.strip().lower()
        for item in os.getenv(
            "VERIDICT_LLM_PROVIDER_CHAIN",
            os.getenv("LLM_PROVIDER_CHAIN", "cassette,groq,openrouter"),
        ).split(",")
        if item.strip()
    ]
    cassette_only = (
        os.getenv("VERIDICT_EVAL_MODE", "").strip().lower() == "cassette"
        or env_name == "test"
    )
    if cassette_only and chain != ["cassette"]:
        logging.getLogger("veridict.config").warning(
            "cassette eval/test mode: forcing llm_provider_chain=['cassette'] "
            "(configured %r ignored)", chain,
        )
        chain = ["cassette"]
    provider_overrides: dict[str, dict[str, Any]] = {}
    for key, raw in os.environ.items():
        if not key.startswith("LLM_PROVIDER_"):
            continue
        if key.endswith("_TIMEOUT_SECONDS"):
            name = key[len("LLM_PROVIDER_") : -len("_TIMEOUT_SECONDS")].lower()
            provider_overrides.setdefault(name, {})["timeout_seconds"] = float(raw)
        elif key.endswith("_MAX_RETRIES"):
            name = key[len("LLM_PROVIDER_") : -len("_MAX_RETRIES")].lower()
            provider_overrides.setdefault(name, {})["max_retries"] = int(raw)
    return Settings(
        env=env_name,  # type: ignore[arg-type]
        host=os.getenv("VERIDICT_HOST", "127.0.0.1").strip(),
        port=int(os.getenv("VERIDICT_PORT", "8000")),
        cors_origins=cors,
        auth_disabled_loopback_dev=os.getenv(
            "VERIDICT_AUTH_DISABLED_LOOPBACK_DEV", "false"
        ).strip().lower()
        in {"1", "true", "yes"},
        session_ttl_seconds=int(os.getenv("VERIDICT_SESSION_TTL_SECONDS", "3600")),
        session_idle_timeout_seconds=int(
            os.getenv("VERIDICT_SESSION_IDLE_TIMEOUT_SECONDS", "1800")
        ),
        session_absolute_ttl_seconds=int(
            os.getenv("VERIDICT_SESSION_ABSOLUTE_TTL_SECONDS", "28800")
        ),
        max_concurrent_sessions=int(os.getenv("VERIDICT_MAX_CONCURRENT_SESSIONS", "5")),
        login_rate_limit_per_min=int(os.getenv("VERIDICT_LOGIN_RATE_LIMIT_PER_MIN", "10")),
        max_body_bytes=int(os.getenv("VERIDICT_MAX_BODY_BYTES", "65536")),
        rate_limit_per_min=int(os.getenv("VERIDICT_RATE_LIMIT_PER_MIN", "60")),
        rate_limit_rpm=int(os.getenv("VERIDICT_RATE_LIMIT_RPM", "100")),
        rate_limit_window_seconds=int(os.getenv("VERIDICT_RATE_LIMIT_WINDOW_SECONDS", "60")),
        db_pool_size=int(os.getenv("VERIDICT_DB_POOL_SIZE", "4")),
        db_statement_timeout_ms=int(os.getenv("VERIDICT_DB_STATEMENT_TIMEOUT_MS", "5000")),
        omp_num_threads=int(os.getenv("OMP_NUM_THREADS", "2")),
        mkl_num_threads=int(os.getenv("MKL_NUM_THREADS", "2")),
        openblas_num_threads=int(os.getenv("OPENBLAS_NUM_THREADS", "1")),
        torch_num_threads=int(os.getenv("VERIDICT_TORCH_THREADS", "2")),
        torch_num_interop_threads=int(os.getenv("VERIDICT_TORCH_INTEROP_THREADS", "1")),
        embed_batch_size=int(os.getenv("VERIDICT_EMBED_BATCH_SIZE", "8")),
        retrieval_candidates=int(os.getenv("VERIDICT_RETRIEVAL_CANDIDATES", "20")),
        rerank_pool_size=int(os.getenv("VERIDICT_RERANK_POOL_SIZE", "10")),
        retrieval_top_k=int(os.getenv("VERIDICT_RETRIEVAL_TOP_K", "3")),
        llm_primary_provider=os.getenv("LLM_PRIMARY_PROVIDER", "groq").strip().lower(),
        llm_primary_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip(),
        llm_fallback_provider=fallback_provider.lower() if fallback_provider else None,
        llm_fallback_model=fallback_model,
        llm_fallback_url=fallback_url,
        llm_fallback_allowed_hosts=fallback_hosts,
        llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "20.0")),
        llm_max_tokens=int(os.getenv("LLM_MAX_TOKENS", "512")),
        llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        llm_max_prompt_chars=int(os.getenv("LLM_MAX_PROMPT_CHARS", "24000")),
        llm_max_response_bytes=int(os.getenv("LLM_MAX_RESPONSE_BYTES", "65536")),
        llm_circuit_failures=int(os.getenv("LLM_CIRCUIT_FAILURES", "3")),
        llm_circuit_cooldown_seconds=float(
            os.getenv("LLM_CIRCUIT_COOLDOWN_SECONDS", "30.0")
        ),
        llm_rate_limit_per_min=int(os.getenv("LLM_RATE_LIMIT_PER_MIN", "30")),
        llm_provider_chain=chain,
        llm_chain_budget_seconds=float(
            os.getenv("LLM_CHAIN_BUDGET_SECONDS", "60.0")
        ),
        llm_provider_overrides=provider_overrides,
        price_max_age_seconds=int(os.getenv("VERIDICT_PRICE_MAX_AGE_SECONDS", "86400")),
        fx_max_age_seconds=int(os.getenv("VERIDICT_FX_MAX_AGE_SECONDS", "86400")),
        max_graph_steps=int(os.getenv("VERIDICT_MAX_GRAPH_STEPS", "6")),
        max_llm_calls=int(os.getenv("VERIDICT_MAX_LLM_CALLS", "2")),
        max_tool_calls=int(os.getenv("VERIDICT_MAX_TOOL_CALLS", "6")),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def validate_required_secrets(settings: Settings | None = None) -> None:
    """Fail closed with safe messages when mandatory production secrets are absent."""
    cfg = settings or get_settings()
    if cfg.env != "production":
        return
    missing = [
        name
        for name in ("DATABASE_URL", "VERIDICT_SESSION_SECRET", "VERIDICT_AUDIT_SIGNING_KEY")
        if not os.getenv(name)
    ]
    if missing:
        raise RuntimeError(
            f"Missing required production configuration keys: {', '.join(missing)}"
        )
