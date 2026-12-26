"""Unit tests for ActorRateLimitMiddleware (token bucket, per-actor)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from packages.core.auth import AuthService
from packages.core.config import Settings
from packages.core.contracts import Role
from packages.core.service import InvestigationService
from services.api.main import create_app


def _app(rpm: int = 100) -> TestClient:
    auth = AuthService()
    auth.create_user(username="alice", password="AlicePassword!1", role=Role.ANALYST, tenant_id="t1")
    auth.create_user(username="bob", password="BobPassword!1", role=Role.ANALYST, tenant_id="t1")
    settings = Settings(
        env="test",
        rate_limit_per_min=1000,
        rate_limit_rpm=rpm,
        rate_limit_window_seconds=3600,  # negligible refill: deterministic burst math
        max_body_bytes=16384,
    )
    app = create_app(
        settings=settings,
        auth_service=auth,
        investigation_service=InvestigationService(signing_key_id="k1", signing_secret="s"),
    )
    return TestClient(app)


def _token(client: TestClient, username: str, password: str) -> str:
    client.cookies.clear()  # avoid login-time revocation of prior cookie session
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_anonymous_ip_bucket_100_pass_101st_429() -> None:
    client = _app(rpm=100)
    codes = [client.get("/docs").status_code for _ in range(101)]
    assert codes[:100] == [200] * 100
    assert codes[100] == 429


def test_429_includes_retry_after() -> None:
    client = _app(rpm=5)
    for _ in range(5):
        assert client.get("/docs").status_code == 200
    resp = client.get("/docs")
    assert resp.status_code == 429
    retry_after = resp.headers.get("retry-after")
    assert retry_after is not None
    assert int(retry_after) >= 1


def test_actor_bucket_is_per_user() -> None:
    client = _app(rpm=10)
    alice = _token(client, "alice", "AlicePassword!1")
    bob = _token(client, "bob", "BobPassword!1")
    headers_a = {"Authorization": f"Bearer {alice}"}
    headers_b = {"Authorization": f"Bearer {bob}"}
    for _ in range(10):
        assert client.get("/investigations", headers=headers_a).status_code == 200
    assert client.get("/investigations", headers=headers_a).status_code == 429
    # Bob's bucket is independent — still has full allowance.
    assert client.get("/investigations", headers=headers_b).status_code == 200


def test_health_is_exempt() -> None:
    client = _app(rpm=2)
    for _ in range(5):
        assert client.get("/health").status_code == 200
