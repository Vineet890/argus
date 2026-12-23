import pytest
from fastapi.testclient import TestClient

from packages.core import agents
from packages.core.auth import AuthService
from packages.core.config import Settings
from packages.core.contracts import Role
from packages.core.service import InvestigationService
from packages.core.severity import SeverityJudgment
from services.api.main import create_app


@pytest.fixture
def test_env(monkeypatch):
    auth = AuthService()
    auth.create_user(username="viewer", password="ViewerPassword!1", role=Role.VIEWER, tenant_id="t1")
    auth.create_user(username="analyst", password="AnalystPassword!1", role=Role.ANALYST, tenant_id="t1")
    auth.create_user(username="approver", password="ApproverPassword!1", role=Role.APPROVER, tenant_id="t1")
    auth.create_user(username="other_tenant", password="OtherPassword!1", role=Role.VIEWER, tenant_id="t2")
    auth.create_user(username="admin", password="AdminPassword!1", role=Role.ADMIN, tenant_id="t1")

    service = InvestigationService(signing_key_id="k1", signing_secret="test-signing-key")
    settings = Settings(env="test", rate_limit_per_min=50, max_body_bytes=16384)

    # Stub retrieval and LLM judgment so API unit tests stay 100% offline.
    monkeypatch.setattr(
        agents,
        "retrieve_evidence",
        lambda query, ticker=None, candidates=None, top_k=None: (
            [
                {
                    "id": 1,
                    "source_id": "sec:offline-test",
                    "title": "Test 10-K",
                    "section": "Item 1A",
                    "content": "Supply chain risk.",
                    "content_hash": "abc123",
                    "rerank_score": 1.0,
                }
            ],
            '<untrusted_evidence id="ev_01">Supply chain risk.</untrusted_evidence>',
            [],
        ),
    )
    monkeypatch.setattr(
        agents,
        "judge_severity",
        lambda *args, **kwargs: SeverityJudgment(
            drop_fraction=0.25,
            reason="Offline stub judgment",
            source="test:stub",
        ),
    )

    app = create_app(settings=settings, auth_service=auth, investigation_service=service)
    return TestClient(app), auth, service


def _login(client: TestClient, username: str, password: str) -> tuple[str, str]:
    client.cookies.clear()
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    data = resp.json()
    return data["access_token"], data["csrf_token"]


def test_health_endpoint(test_env):
    client, _, _ = test_env
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "veridict"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_anonymous_cannot_call_protected_endpoints(test_env):
    client, _, _ = test_env
    assert client.post("/investigations", json={"headline": "Apple sanctions"}).status_code == 401
    assert client.get("/investigations").status_code == 401
    assert client.get("/audit/verify").status_code == 401
    assert client.get("/policies").status_code == 401


def test_viewer_cannot_mutate(test_env):
    client, _, _ = test_env
    token, _ = _login(client, "viewer", "ViewerPassword!1")
    headers = {"Authorization": f"Bearer {token}"}
    assert (
        client.post(
            "/investigations",
            headers=headers,
            json={"headline": "Apple faces sanctions", "positions": []},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/policies",
            headers=headers,
            json={"version": "v-bad"},
        ).status_code
        == 403
    )


def test_investigation_and_separation_of_duties_flow(test_env):
    client, _, _ = test_env
    analyst_tok, _ = _login(client, "analyst", "AnalystPassword!1")
    analyst_headers = {"Authorization": f"Bearer {analyst_tok}"}

    resp = client.post(
        "/investigations",
        headers=analyst_headers,
        json={
            "headline": "Apple faces sanctions",
            "positions": [{"ticker": "AAPL", "quantity": 10, "unit_price": 200}],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["affected_tickers"] == ["AAPL"]
    assert data["expected_loss"] == "500.00"
    assert data["outcome"] == "REVIEW_REQUIRED"
    assert "Decision-support demonstration" in data["disclaimer"]
    inv_id = data["investigation_id"]

    # Cross-tenant viewer cannot read another tenant's investigation.
    other_tok, _ = _login(client, "other_tenant", "OtherPassword!1")
    assert (
        client.get(
            f"/investigations/{inv_id}",
            headers={"Authorization": f"Bearer {other_tok}"},
        ).status_code
        == 403
    )

    # Analyst cannot approve their own investigation (role + separation of duties).
    assert (
        client.post(
            f"/investigations/{inv_id}/approvals",
            headers=analyst_headers,
            json={"decision": "approve", "reason": "self approve", "idempotency_key": "k-self"},
        ).status_code
        == 403
    )

    # Approver approves with mandatory reason; idempotent replay returns same action.
    approver_tok, _ = _login(client, "approver", "ApproverPassword!1")
    approver_headers = {"Authorization": f"Bearer {approver_tok}"}
    app_resp = client.post(
        f"/investigations/{inv_id}/approvals",
        headers=approver_headers,
        json={"decision": "approve", "reason": "Reviewed filing.", "idempotency_key": "k-ok"},
    )
    assert app_resp.status_code == 200
    assert app_resp.json()["resulting_outcome"] == "APPROVED"

    replay_resp = client.post(
        f"/investigations/{inv_id}/replay",
        headers=analyst_headers,
        json={"mode": "exact"},
    )
    assert replay_resp.status_code == 200
    assert replay_resp.json()["exact_match"] is True


def test_investigation_rejects_bad_data(test_env):
    client, _, _ = test_env
    token, _ = _login(client, "analyst", "AnalystPassword!1")
    response = client.post(
        "/investigations",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert response.status_code == 422


def test_cookie_mutation_requires_csrf(test_env):
    client, _, _ = test_env
    _, csrf = _login(client, "analyst", "AnalystPassword!1")
    # Cookie is set by TestClient; missing X-CSRF-Token must return 403.
    blocked = client.post("/events", json={"headline": "Apple launches update"})
    assert blocked.status_code == 403
    allowed = client.post(
        "/events",
        headers={"X-CSRF-Token": csrf},
        json={"headline": "Apple launches update"},
    )
    assert allowed.status_code == 200


def test_oversized_body_rejected_with_413(test_env):
    client, _, _ = test_env
    token, _ = _login(client, "analyst", "AnalystPassword!1")
    huge = "A" * 20000
    resp = client.post(
        "/events",
        headers={"Authorization": f"Bearer {token}"},
        json={"headline": huge},
    )
    assert resp.status_code == 413
