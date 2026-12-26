"""DB-path integration test: per-actor rate limit enforced through the real API.

Drives 100+ authenticated requests against a Postgres-backed app and asserts
the token-bucket limiter returns 429 + Retry-After on the 101st, while a
second actor's bucket remains independent.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from packages.core.contracts import Role
from packages.core.config import Settings
from services.api.main import create_app

pytestmark = pytest.mark.integration


def _client() -> tuple[TestClient, str, str]:
    settings = Settings(
        env="development",
        rate_limit_per_min=1000,
        rate_limit_rpm=100,
        # DB-path requests are slow (~2.5s each); a huge window keeps refill
        # negligible so the 100/101 burst boundary stays deterministic.
        rate_limit_window_seconds=86400,
    )
    app = create_app(settings=settings)
    auth = app.state.auth_service
    suffix = uuid.uuid4().hex[:8]
    for name in ("rl_a", "rl_b"):
        try:
            auth.create_user(
                username=f"{name}_{suffix}",
                password="RateLimitPassword!1",
                role=Role.VIEWER,
                tenant_id="default",
            )
        except ValueError:
            pass
    client = TestClient(app)
    tokens = {}
    for name in ("rl_a", "rl_b"):
        client.cookies.clear()  # avoid login-time revocation of prior cookie session
        resp = client.post(
            "/auth/login",
            json={"username": f"{name}_{suffix}", "password": "RateLimitPassword!1"},
        )
        assert resp.status_code == 200
        tokens[name] = resp.json()["access_token"]
    return client, tokens["rl_a"], tokens["rl_b"]


def test_rate_limit_db_path_enforced() -> None:
    client, token_a, token_b = _client()
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    codes = [
        client.get("/investigations?limit=1", headers=headers_a).status_code
        for _ in range(101)
    ]
    assert codes[:100] == [200] * 100
    assert codes[100] == 429

    denied = client.get("/investigations?limit=1", headers=headers_a)
    assert denied.status_code == 429
    assert int(denied.headers["retry-after"]) >= 1

    # Second actor's bucket is untouched.
    assert client.get("/investigations?limit=1", headers=headers_b).status_code == 200
