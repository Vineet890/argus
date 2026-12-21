"""Targeted regression tests for every finding fixed from FINAL_ARCHITECTURE_REVIEW.md."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from packages.core import llm, severity
from packages.core.auth import AuthService
from packages.core.config import Settings
from packages.core.contracts import Role
from packages.core.events import MarketEvent
from packages.core.net_security import (
    UnsafeURLError,
    post_allowlisted_json,
    resolve_and_validate_url,
)
from packages.core.portfolio import Portfolio, Position
from packages.core.service import InvestigationService
from packages.core.severity import SeverityJudgment
from packages.data.news import SafeRssNewsProvider
from services.api.main import create_app


@pytest.mark.parametrize(
    "bad_ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.10",
        "169.254.169.254",
        "100.64.0.1",       # CGNAT RFC 6598
        "100.127.255.254",  # CGNAT upper bound
        "198.18.0.1",       # RFC 2544 benchmarking
        "192.0.2.1",        # TEST-NET-1
        "0.0.0.0",
        "::1",
        "fc00::1",
        "fe80::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "::ffff:100.64.0.1",
    ],
)
def test_ssrf_blocks_all_special_ipv4_and_ipv6_addresses(bad_ip: str):
    def fake_dns(host: str, port: int | None):
        return [(2, 1, 6, "", (bad_ip, port or 443))]

    with pytest.raises(UnsafeURLError, match="forbidden"):
        resolve_and_validate_url(
            "https://api.example.com/v1/chat/completions",
            {"api.example.com"},
            resolver=fake_dns,
        )


def test_ssrf_blocks_ipv6_zone_id_and_invalid_ip():
    with pytest.raises(UnsafeURLError):
        resolve_and_validate_url(
            "https://[fe80::1%25eth0]/x", {"fe80::1%25eth0"}, check_dns=True
        )
    with pytest.raises(UnsafeURLError):
        resolve_and_validate_url(
            "https://api.example.com/x",
            {"api.example.com"},
            resolver=lambda h, p: [(2, 1, 6, "", ("fe80::1%eth0", 443))],
        )


def test_llm_fallback_url_startup_and_redirect_ssrf_protection(monkeypatch):
    # Startup config rejects missing allowlist, wrong host, http, and loopback literal IP.
    with pytest.raises(ValueError, match="llm_fallback_allowed_hosts"):
        Settings(llm_fallback_url="https://fb.example.com/v1/chat/completions")
    with pytest.raises(ValueError, match="Unsafe llm_fallback_url"):
        Settings(
            llm_fallback_url="https://evil.example.com/v1/chat/completions",
            llm_fallback_allowed_hosts=["fb.example.com"],
        )
    with pytest.raises(ValueError, match="Unsafe llm_fallback_url"):
        Settings(
            llm_fallback_url="http://fb.example.com/v1/chat/completions",
            llm_fallback_allowed_hosts=["fb.example.com"],
        )
    with pytest.raises(ValueError, match="Unsafe llm_fallback_url"):
        Settings(
            llm_fallback_url="https://127.0.0.1/v1/chat/completions",
            llm_fallback_allowed_hosts=["127.0.0.1"],
        )
    with pytest.raises(ValueError, match="Unsafe llm_fallback_url"):
        Settings(
            llm_fallback_url="https://100.64.0.1/v1/chat/completions",
            llm_fallback_allowed_hosts=["100.64.0.1"],
        )

    # POST refuses redirects so Authorization bearer tokens are never forwarded.
    seen_hosts: list[str] = []

    def redirect_transport(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host)
        return httpx.Response(302, headers={"location": "https://127.0.0.1/steal"})

    with pytest.raises(UnsafeURLError):
        post_allowlisted_json(
            "https://api.example.com/v1/chat/completions",
            payload_bytes=b'{"x":1}',
            allowed_hosts={"api.example.com"},
            headers={"Authorization": "Bearer secret"},
            transport=httpx.MockTransport(redirect_transport),
            check_dns=False,
        )
    assert seen_hosts == ["api.example.com"]

    # Primary failure -> fallback host allowlist violation raises LLMError without calling it.
    llm.reset_gateway_state()
    monkeypatch.setenv("LLM_FALLBACK_URL", "https://evil.example.com/v1")
    monkeypatch.setenv("LLM_FALLBACK_ALLOWED_HOSTS", "trusted-fb.example.com")
    monkeypatch.setenv("LLM_FALLBACK_API_KEY", "fb-secret")
    with pytest.raises(llm.LLMError, match="rejected"):
        llm._provider_config("fallback_openai_compat")


def test_list_models_enforces_response_byte_cap(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "placeholder")
    oversized = b'{"data":[' + b'{"id":"m"},' * 500 + b'{"id":"z"}]}'
    client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, content=oversized))
    )
    try:
        with pytest.raises(llm.LLMError, match="exceeds|exceeded"):
            llm.list_models(max_bytes=256, client=client)
    finally:
        client.close()


@pytest.mark.parametrize(
    "xml_payload",
    [
        b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss><channel><item><title>&xxe;</title></item></channel></rss>',
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]><rss><channel><item><title>&lol2;</title></item></channel></rss>',
        b'<!DOCTYPE rss PUBLIC "-//W3C//DTD RSS 2.0//EN" "http://evil.example/a.dtd"><rss/>',
    ],
)
def test_news_rss_rejects_xxe_doctype_and_entity_expansion(monkeypatch, xml_payload: bytes):
    provider = SafeRssNewsProvider("https://feeds.example.com/rss", allowed_hosts={"feeds.example.com"})
    monkeypatch.setattr(
        "packages.data.news.fetch_allowlisted_bytes",
        lambda *a, **k: (xml_payload, "https://feeds.example.com/rss", {}),
    )
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY|Unsafe XML"):
        provider.fetch_events()


def test_news_rss_rejects_oversized_xml():
    provider = SafeRssNewsProvider(
        "https://feeds.example.com/rss",
        allowed_hosts={"feeds.example.com"},
        max_bytes=64,
    )
    big = b"<rss><channel>" + b"<item><title>news</title></item>" * 20 + b"</channel></rss>"
    # Directly verify via fetch_allowlisted_bytes cap using injected httpx.Client mock.
    from packages.core.net_security import fetch_allowlisted_bytes

    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=big)))
    try:
        with pytest.raises(ValueError, match="exceeds|exceeded"):
            fetch_allowlisted_bytes(
                "https://feeds.example.com/rss",
                allowed_hosts={"feeds.example.com"},
                max_bytes=provider._max_bytes,
                client=client,
                check_dns=False,
            )
    finally:
        client.close()


def test_cookie_logout_requires_csrf_and_viewer_owner_scoping():
    auth_svc = AuthService()
    auth_svc.create_user(username="analyst1", password="Password!1", role=Role.ANALYST, tenant_id="t1")
    auth_svc.create_user(username="viewer1", password="Password!2", role=Role.VIEWER, tenant_id="t1")
    svc = InvestigationService()
    app = create_app(settings=Settings(env="test"), auth_service=auth_svc, investigation_service=svc)
    client = TestClient(app)

    login_v = client.post("/auth/login", json={"username": "viewer1", "password": "Password!2"})
    assert login_v.status_code == 200
    csrf_v = login_v.json()["csrf_token"]

    # Cookie logout without CSRF must be blocked (403) and keep session active.
    assert client.post("/auth/logout").status_code == 403
    assert client.get("/auth/me").status_code == 200

    # Cookie logout with valid CSRF succeeds (200) and revokes session.
    assert client.post("/auth/logout", headers={"X-CSRF-Token": csrf_v}).status_code == 200
    assert client.get("/auth/me").status_code == 401

    # Viewer owner scoping: viewer1 cannot read analyst1's investigation inside the same tenant.
    client.cookies.clear()
    a_login = client.post("/auth/login", json={"username": "analyst1", "password": "Password!1"}).json()
    client.cookies.clear()
    v_login = client.post("/auth/login", json={"username": "viewer1", "password": "Password!2"}).json()
    a_actor = auth_svc.resolve_session(a_login["access_token"]).actor
    rec = svc.run_and_store_investigation(
        a_actor,
        MarketEvent(headline="Apple sanctions", timestamp=datetime.now(timezone.utc), asset_class="Equities", sentiment_score=-0.5),
        Portfolio(name="P", positions=[Position(ticker="AAPL", quantity=10, unit_price=200)]),
        judgment=SeverityJudgment(drop_fraction=0.1, reason="t", source="test:f"),
        evidence=[{"id": 1, "source_id": "s1", "title": "T", "section": "A", "content": "c"}],
    )
    inv_id = rec["investigation_id"]
    assert client.get(f"/investigations/{inv_id}", headers={"Authorization": f"Bearer {v_login['access_token']}"}).status_code == 403
    viewer_list = client.get("/investigations", headers={"Authorization": f"Bearer {v_login['access_token']}"}).json()
    assert viewer_list["count"] == 0


def test_severity_preserves_fallback_provider_model_and_hashes(monkeypatch):
    def fake_complete_response(**kwargs):
        return llm.LLMResponse(
            text=json.dumps({"drop_fraction": 0.07, "reason": "fallback ok"}),
            provider="fallback_openai_compat",
            model="fb-model-x",
            prompt_version="severity-v1.0",
            schema_version="1.0",
            fallback_used=True,
            fallback_reason="primary:groq:LLMError",
        )

    monkeypatch.setattr(severity, "complete_response", fake_complete_response)
    result = severity.judge_severity("Apple sanctions", evidence=["Supply chain risk"])
    assert result.provider == "fallback_openai_compat"
    assert result.model == "fb-model-x"
    assert result.fallback_used is True
    assert result.fallback_reason == "primary:groq:LLMError"
    assert result.source == "fallback:fallback_openai_compat:fb-model-x"
    assert result.request_hash is not None
    assert result.response_hash is not None


def test_fault_injection_rolls_back_state_if_audit_fails():
    svc = InvestigationService()
    auth_svc = AuthService()
    user = auth_svc.create_user(username="a1", password="Password!1", role=Role.ANALYST, tenant_id="t1")
    actor = user.to_actor()

    class FailingAudit:
        def append(self, *args, **kwargs):
            raise RuntimeError("simulated audit DB failure")

    svc.audit_log = FailingAudit()
    with pytest.raises(RuntimeError, match="simulated audit DB failure"):
        svc.run_and_store_investigation(
            actor,
            MarketEvent(headline="Apple sanctions", timestamp=datetime.now(timezone.utc), asset_class="Equities", sentiment_score=-0.5),
            Portfolio(name="P", positions=[Position(ticker="AAPL", quantity=10, unit_price=200)]),
            judgment=SeverityJudgment(drop_fraction=0.1, reason="t", source="test:f"),
            evidence=[{"id": 1, "source_id": "s1", "title": "T", "section": "A", "content": "c"}],
        )

    # No orphan investigation record may remain after audit persistence failure!
    assert svc.list_investigations(actor) == []


def test_docker_compose_requires_postgres_password():
    text = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "${POSTGRES_PASSWORD:?" in text
    assert "${POSTGRES_PASSWORD:-}" not in text
