"""Unit tests for the ordered LLM provider chain and deterministic failover."""

from __future__ import annotations

import httpx
import pytest

from packages.core import llm, severity
from packages.core.config import get_settings, load_settings


def _reload_settings(monkeypatch, **env: str) -> None:
    """Set env vars explicitly and reload cached settings."""
    for key in (
        "LLM_PROVIDER_CHAIN",
        "LLM_CHAIN_BUDGET_SECONDS",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "LLM_PROVIDER_OPENROUTER_URL",
        "LLM_PROVIDER_OPENROUTER_API_KEY",
        "LLM_PROVIDER_OPENROUTER_MODEL",
        "LLM_PROVIDER_OPENROUTER_ALLOWED_HOSTS",
        "LLM_PROVIDER_GROQ_TIMEOUT_SECONDS",
        "LLM_PROVIDER_GROQ_MAX_RETRIES",
        "VERIDICT_EVAL_MODE",
        "VERIDICT_ENV",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _clean_gateway(monkeypatch):
    llm.reset_gateway_state()
    _reload_settings(monkeypatch)
    yield
    llm.reset_gateway_state()
    get_settings.cache_clear()


def _openrouter_env() -> dict[str, str]:
    return {
        "LLM_PROVIDER_OPENROUTER_URL": "https://openrouter.ai/api/v1/chat/completions",
        "LLM_PROVIDER_OPENROUTER_API_KEY": "sk-or-test",
        "LLM_PROVIDER_OPENROUTER_ALLOWED_HOSTS": "openrouter.ai",
    }


def _completions_response(text: str = '{"ok": true}') -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"content": text}}]}
    )


def test_missing_api_key_raises(monkeypatch):
    _reload_settings(monkeypatch, LLM_PROVIDER_CHAIN="groq")
    with pytest.raises(llm.LLMError):
        llm.complete("hello")


def test_chain_ordered_failover_and_audit_switch(monkeypatch):
    env = {
        "LLM_PROVIDER_CHAIN": "groq,openrouter",
        "GROQ_API_KEY": "test-key",
        **_openrouter_env(),
    }
    _reload_settings(monkeypatch, **env)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.groq.com":
            return httpx.Response(401, text="unauthorized")
        return _completions_response()

    entries: list[dict] = []
    llm.register_llm_audit_hook(entries.append)

    resp = llm.complete_response(
        "hi", transport=httpx.MockTransport(handler)
    )
    assert resp.provider == "openrouter"
    assert resp.chain_path == ("groq", "openrouter")
    assert resp.fallback_used is False  # provider switch is NOT a fallback

    switches = [e for e in entries if e["event_type"] == "llm.provider_switch"]
    assert len(switches) == 1
    assert switches[0]["from_provider"] == "groq"
    assert switches[0]["to_provider"] == "openrouter"
    assert switches[0]["trigger"] == "http_status"

    attempts = [e for e in entries if e["event_type"] == "llm.provider_attempt"]
    assert [a["provider"] for a in attempts] == ["groq", "openrouter"]
    assert attempts[0]["success"] is False
    assert attempts[1]["success"] is True
    # Audit entries never contain keys or credentialed URLs.
    blob = str(entries)
    assert "test-key" not in blob
    assert "sk-or-test" not in blob


def test_timeout_trigger_advances_chain(monkeypatch):
    env = {
        "LLM_PROVIDER_CHAIN": "groq,openrouter",
        "GROQ_API_KEY": "test-key",
        "LLM_PROVIDER_GROQ_MAX_RETRIES": "0",
        **_openrouter_env(),
    }
    _reload_settings(monkeypatch, **env)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.groq.com":
            raise httpx.TimeoutException("timed out")
        return _completions_response()

    entries: list[dict] = []
    llm.register_llm_audit_hook(entries.append)

    resp = llm.complete_response("hi", transport=httpx.MockTransport(handler))
    assert resp.provider == "openrouter"
    switch = next(e for e in entries if e["event_type"] == "llm.provider_switch")
    assert switch["trigger"] == "timeout"


def test_http_429_advances_immediately_zero_retries(monkeypatch):
    env = {
        "LLM_PROVIDER_CHAIN": "groq,openrouter",
        "GROQ_API_KEY": "test-key",
        **_openrouter_env(),
    }
    _reload_settings(monkeypatch, **env)
    calls = {"groq": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.groq.com":
            calls["groq"] += 1
            return httpx.Response(429, text="rate limited")
        return _completions_response()

    resp = llm.complete_response("hi", transport=httpx.MockTransport(handler))
    assert resp.provider == "openrouter"
    assert calls["groq"] == 1  # zero retries on 429


def test_all_fail_matches_deterministic_abstain_path(monkeypatch):
    """End-to-end: every provider failing yields the same abstain judgment
    as before the chain existed (source='fallback:default-v1')."""
    env = {
        "LLM_PROVIDER_CHAIN": "groq,openrouter",
        "GROQ_API_KEY": "test-key",
        **_openrouter_env(),
    }
    _reload_settings(monkeypatch, **env)

    def boom(**_kwargs):
        raise llm._ProviderAttemptError("groq", "transport", "down")

    monkeypatch.setattr(llm, "_post_with_retries", boom)
    judgment = severity.judge_severity("Apple faces supply chain sanctions")
    assert judgment.abstain is True
    assert judgment.drop_fraction is None
    assert judgment.source == "fallback:default-v1"
    assert judgment.fallback_used is True


def test_chain_budget_exceeded_fails_closed(monkeypatch):
    env = {
        "LLM_PROVIDER_CHAIN": "groq,openrouter",
        "GROQ_API_KEY": "test-key",
        **_openrouter_env(),
    }
    _reload_settings(monkeypatch, **env)

    def boom(**_kwargs):
        raise llm._ProviderAttemptError("groq", "transport", "down")

    monkeypatch.setattr(llm, "_post_with_retries", boom)

    # monotonic() calls: deadline setup, pre-attempt-1 check, pre-attempt-2 check.
    ticks = iter([1000.0, 1000.0, 1000.0 + 9999.0])
    monkeypatch.setattr(llm.time, "monotonic", lambda: next(ticks))

    with pytest.raises(llm.LLMError, match="budget exceeded"):
        llm.complete_response("hi")


def test_unknown_provider_fails_at_startup(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_CHAIN", "cassette,bogus-provider")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        load_settings()


def test_eval_mode_requires_cassette_only_chain(monkeypatch):
    monkeypatch.setenv("VERIDICT_EVAL_MODE", "cassette")
    monkeypatch.setenv("LLM_PROVIDER_CHAIN", "cassette,groq")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="LLM_PROVIDER_CHAIN=cassette"):
        load_settings()


def test_missing_key_provider_skipped_with_audit(monkeypatch):
    env = {
        "LLM_PROVIDER_CHAIN": "groq,openrouter",
        **_openrouter_env(),  # no GROQ_API_KEY
    }
    _reload_settings(monkeypatch, **env)

    def handler(request: httpx.Request) -> httpx.Response:
        return _completions_response()

    entries: list[dict] = []
    llm.register_llm_audit_hook(entries.append)

    resp = llm.complete_response("hi", transport=httpx.MockTransport(handler))
    assert resp.provider == "openrouter"
    skipped = [e for e in entries if e["event_type"] == "llm.provider_skipped"]
    assert any(e["provider"] == "groq" for e in skipped)
    assert "GROQ_API_KEY" in skipped[0]["reason"]


def test_severity_source_chain_notation_and_legacy_strings(monkeypatch):
    """Multi-provider chains emit llm:a>b; single-provider keeps legacy llm:<model>."""
    payload = '{"drop_fraction": 0.1, "reason": "ok", "evidence_refs": []}'

    chain_resp = llm.LLMResponse(
        text=payload,
        provider="openrouter",
        model="or-model",
        chain_path=("groq", "openrouter"),
    )
    monkeypatch.setattr(
        severity, "complete_response", lambda **_kw: chain_resp
    )
    judgment = severity.judge_severity("Test headline")
    assert judgment.source == "llm:groq>openrouter"
    assert judgment.fallback_used is False

    single_resp = llm.LLMResponse(
        text=payload, provider="groq", model="openai/gpt-oss-20b",
        chain_path=("groq",),
    )
    monkeypatch.setattr(
        severity, "complete_response", lambda **_kw: single_resp
    )
    judgment = severity.judge_severity("Test headline")
    assert judgment.source == "llm:openai/gpt-oss-20b"

    fallback_resp = llm.LLMResponse(
        text=payload, provider="openrouter", model="or-model",
        fallback_used=True, fallback_reason="primary:groq:LLMError",
        chain_path=("openrouter",),
    )
    monkeypatch.setattr(
        severity, "complete_response", lambda **_kw: fallback_resp
    )
    judgment = severity.judge_severity("Test headline")
    assert judgment.source == "fallback:openrouter:or-model"
