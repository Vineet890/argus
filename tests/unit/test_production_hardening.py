"""Offline unit & security tests for P1/P2 production-hardening controls."""

from __future__ import annotations

import builtins
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from packages.core import auth, checkpoint_export
from packages.core.audit import AuditLog
from packages.core.auth import AuthService, SessionRecord
from packages.core.config import Settings
from packages.core.contracts import Role
from packages.core.net_security import (
    PinnedIpBackend,
    UnsafeURLError,
    resolve_and_validate_url,
)
from packages.core.service import InvestigationService
from packages.core.severity import SeverityJudgment
from packages.core import agents
from services.api.main import create_app


def test_argon2id_hashing_and_production_enforcement(monkeypatch):
    pw_hash = auth.hash_password("StrongPassw0rd!", require_argon2=True)
    assert pw_hash.startswith("$argon2id$")
    assert auth.verify_password("StrongPassw0rd!", pw_hash) is True
    assert auth.verify_password("WrongPassw0rd!", pw_hash) is False

    # Simulate argon2-cffi missing in production -> must fail closed!
    real_import = builtins.__import__

    def block_argon2(name, *args, **kwargs):
        if name == "argon2" or name.startswith("argon2."):
            raise ImportError("blocked for test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", block_argon2)
    with pytest.raises(RuntimeError, match="argon2-cffi is required"):
        auth.assert_argon2_available()
    with pytest.raises(RuntimeError, match="argon2-cffi is required"):
        AuthService(require_argon2=True)


def test_durable_session_store_expiration_and_revocation():
    class FakeSessionStore:
        def __init__(self) -> None:
            self.rows: dict[str, SessionRecord] = {}

        def save_session(self, session: SessionRecord) -> None:
            self.rows[session.token_hash] = session

        def get_session(self, token_hash: str) -> SessionRecord | None:
            return self.rows.get(token_hash)

        def revoke_session(self, token_hash: str) -> bool:
            row = self.rows.get(token_hash)
            if row is None:
                return False
            row.revoked = True
            return True

    shared_store = FakeSessionStore()
    auth_proc_1 = AuthService(session_ttl_seconds=60, session_store=shared_store)
    auth_proc_1.create_user(username="u1", password="Password!123", role=Role.ANALYST)
    token, session = auth_proc_1.authenticate("u1", "Password!123")

    # Plaintext token must NEVER be stored.
    assert token not in shared_store.rows
    assert session.token_hash in shared_store.rows

    # Simulated restart: fresh AuthService reads the same session store.
    auth_proc_2 = AuthService(session_ttl_seconds=60, session_store=shared_store)
    resolved = auth_proc_2.resolve_session(token)
    assert resolved is not None
    assert resolved.actor.username == "u1"
    assert auth_proc_2.verify_csrf(resolved, session.csrf_token) is True

    # Revocation immediately invalidates the session across instances.
    assert auth_proc_2.revoke_session(token) is True
    assert auth_proc_1.resolve_session(token) is None

    # Expired session is rejected and revoked.
    token2, sess2 = auth_proc_1.authenticate("u1", "Password!123")
    shared_store.rows[sess2.token_hash].expires_at = time.time() - 1
    assert auth_proc_2.resolve_session(token2) is None
    assert shared_store.rows[sess2.token_hash].revoked is True


def test_ssrf_dns_rebinding_pinning():
    # First DNS response is public, second (rebind!) would be loopback — must NEVER be called twice!
    calls = {"n": 0}

    def rebinding_dns(host: str, port: int | None):
        calls["n"] += 1
        if calls["n"] == 1:
            return [(2, 1, 6, "", ("93.184.216.34", port or 443))]
        return [(2, 1, 6, "", ("127.0.0.1", port or 443))]

    url, pinned_ip = resolve_and_validate_url(
        "https://data.sec.gov/submissions/CIK0000320193.json",
        {"data.sec.gov"},
        resolver=rebinding_dns,
    )
    assert url.startswith("https://data.sec.gov")
    assert pinned_ip == "93.184.216.34"
    assert calls["n"] == 1

    # Mixed DNS answer containing even one private IP must be rejected entirely.
    def mixed_dns(host: str, port: int | None):
        return [
            (2, 1, 6, "", ("93.184.216.34", port or 443)),
            (2, 1, 6, "", ("10.0.0.5", port or 443)),
        ]

    with pytest.raises(UnsafeURLError, match="forbidden"):
        resolve_and_validate_url(
            "https://data.sec.gov/x", {"data.sec.gov"}, resolver=mixed_dns
        )

    backend = PinnedIpBackend("93.184.216.34")
    assert backend._pinned_ip == "93.184.216.34"


def test_external_checkpoint_export_and_tamper_detection(tmp_path: Path):
    export_path = tmp_path / "external_checkpoints.jsonl"
    log = AuditLog()
    log.append({"step": 1})
    log.append({"step": 2})

    cp = checkpoint_export.sign_and_export_latest(
        log,
        export_path=export_path,
        key_id="ext-1",
        secret_key="external-only-secret",
    )
    # Private signing key must never appear in the exported file.
    raw_file = export_path.read_text(encoding="utf-8")
    assert "external-only-secret" not in raw_file
    assert cp.record_hash in raw_file

    ok = checkpoint_export.verify_against_external_file(
        log, export_path=export_path, keyring={"ext-1": "external-only-secret"}
    )
    assert ok.valid is True
    assert ok.checkpoint_verified is True

    # Simulate privileged attacker tampering with the DB log AND keeping old external checkpoint.
    log.records[0].payload["step"] = 999
    tampered = checkpoint_export.verify_against_external_file(
        log, export_path=export_path, keyring={"ext-1": "external-only-secret"}
    )
    assert tampered.valid is False

    # Wrong signing key also fails verification.
    wrong_key = checkpoint_export.verify_against_external_file(
        log, export_path=export_path, keyring={"ext-1": "different-secret"}
    )
    assert wrong_key.valid is False


def test_idor_across_all_sensitive_routes_and_rate_limit_exhaustion(monkeypatch):
    monkeypatch.setattr(
        agents,
        "retrieve_evidence",
        lambda query, ticker=None, candidates=None, top_k=None: (
            [
                {
                    "id": 1,
                    "source_id": "sec:t",
                    "title": "Filing",
                    "section": "1A",
                    "content": "Risk text.",
                    "content_hash": "h1",
                    "rerank_score": 1.0,
                }
            ],
            '<untrusted_evidence id="ev_01">Risk text.</untrusted_evidence>',
            [],
        ),
    )
    monkeypatch.setattr(
        agents,
        "judge_severity",
        lambda *a, **k: SeverityJudgment(drop_fraction=0.25, reason="stub", source="test:stub"),
    )

    auth_svc = AuthService()
    auth_svc.create_user(username="a1", password="Password!A1", role=Role.ANALYST, tenant_id="t1")
    auth_svc.create_user(username="ap2", password="Password!A2", role=Role.APPROVER, tenant_id="t2")
    auth_svc.create_user(username="a2", password="Password!A3", role=Role.ANALYST, tenant_id="t2")
    auth_svc.create_user(username="v1", password="Password!V1", role=Role.VIEWER, tenant_id="t1")

    svc = InvestigationService()
    settings = Settings(env="test", rate_limit_per_min=8, max_body_bytes=32768)
    app = create_app(settings=settings, auth_service=auth_svc, investigation_service=svc)
    client = TestClient(app)

    def tok(user, pw):
        client.cookies.clear()
        r = client.post("/auth/login", json={"username": user, "password": pw})
        assert r.status_code == 200
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    h_a1 = tok("a1", "Password!A1")
    h_ap2 = tok("ap2", "Password!A2")
    h_a2 = tok("a2", "Password!A3")
    h_v1 = tok("v1", "Password!V1")

    created = client.post(
        "/investigations",
        headers=h_a1,
        json={
            "headline": "Apple sanctions risk",
            "positions": [{"ticker": "AAPL", "quantity": 10, "unit_price": 200}],
            "idempotency_key": "shared-key",
        },
    )
    assert created.status_code == 200
    inv_id = created.json()["investigation_id"]

    # Same idempotency_key from tenant t2 must NOT return tenant t1's investigation!
    other_created = client.post(
        "/investigations",
        headers=h_a2,
        json={
            "headline": "Tesla logistics update",
            "positions": [{"ticker": "TSLA", "quantity": 5, "unit_price": 100}],
            "idempotency_key": "shared-key",
        },
    )
    assert other_created.status_code == 200
    assert other_created.json()["investigation_id"] != inv_id

    # Cross-tenant IDOR must return 403 across EVERY sensitive investigation endpoint.
    assert client.get(f"/investigations/{inv_id}", headers=h_ap2).status_code == 403
    assert client.get(f"/investigations/{inv_id}/evidence", headers=h_ap2).status_code == 403
    assert client.post(f"/investigations/{inv_id}/notes", headers=h_ap2, json={"text": "x"}).status_code == 403
    assert (
        client.post(
            f"/investigations/{inv_id}/approvals",
            headers=h_ap2,
            json={"decision": "approve", "reason": "cross tenant", "idempotency_key": "k-x"},
        ).status_code
        == 403
    )
    assert client.post(f"/investigations/{inv_id}/replay", headers=h_a2, json={"mode": "exact"}).status_code == 403
    assert client.get("/audit/events", headers=h_v1).status_code == 403

    # Session logout revokes the bearer token immediately.
    assert client.post("/auth/logout", headers=h_v1).status_code == 200
    assert client.get("/auth/me", headers=h_v1).status_code == 401

    # Rate limit exhaustion must return 429 on repeated calls to the same route.
    statuses = [client.get("/policies", headers=h_a1).status_code for _ in range(12)]
    assert 429 in statuses
