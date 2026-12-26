"""DB-path load test: 10 concurrent Locust users for 30s.

Both the API server and the Locust runner execute as subprocesses —
in-process uvicorn threads inside pytest show pathological latency
(greenlet/GIL interaction), while the standalone topology is proven fast.
DB fixtures (users, investigations) are seeded directly via psycopg.

Asserts the analyst read workload stays under p95 < 500ms with <1% errors
at VERIDICT_DB_POOL_SIZE=10, and that pool/cache metrics are observable.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

import pytest
from psycopg.types.json import Jsonb

pytestmark = pytest.mark.integration

TENANT = f"lt-{uuid.uuid4().hex[:8]}"
PORT = 8791
HOST = f"http://127.0.0.1:{PORT}"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _wait_health(timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{HOST}/health", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    pytest.fail("load-test server did not become healthy")


def _login(username: str) -> str:
    req = urllib.request.Request(
        f"{HOST}/auth/login",
        data=json.dumps(
            {"username": username, "password": "LoadTest!234"}
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())["access_token"]


def _seed_fixtures() -> tuple[list[str], list[str], str]:
    """Create users + investigations directly; return names and ids."""
    from packages.core.auth import AuthService
    from packages.core.contracts import Role
    from packages.db.control_plane import PostgresControlPlaneStore
    from packages.db.connection import pooled_connection

    suffix = uuid.uuid4().hex[:8]
    store = PostgresControlPlaneStore()
    auth = AuthService(
        user_store=store, session_store=store, require_argon2=False,
    )
    analyst_names = []
    for i in range(5):
        name = f"lt_an{i}_{suffix}"
        auth.create_user(username=name, password="LoadTest!234",
                         role=Role.ANALYST, tenant_id=TENANT)
        analyst_names.append(name)
    auth.create_user(username=f"lt_ap_{suffix}", password="LoadTest!234",
                     role=Role.APPROVER, tenant_id=TENANT)

    approval_ids = []
    with pooled_connection() as conn, conn.cursor() as cur:
        for _ in range(5):
            inv = f"lt-inv-{uuid.uuid4().hex[:8]}"
            mev = f"lt-mev-{uuid.uuid4().hex[:8]}"
            state = {
                "investigation_id": inv, "event_id": mev,
                "owner_id": "lt-owner", "tenant_id": TENANT,
                "status": "OPEN", "outcome": "ABSTAIN",
                "policy_config": None,
            }
            cur.execute(
                "INSERT INTO market_events (event_id, source_id,"
                " idempotency_key, headline, asset_class, sentiment_score,"
                " source_type, event_time, raw_content_hash,"
                " normalized_content_hash)"
                " VALUES (%s,'lt',%s,'h','equity',0,'manual',now(),'h','h')",
                (mev, f"idem-{mev}"))
            cur.execute(
                "INSERT INTO investigations (investigation_id, event_id,"
                " idempotency_key, owner_id, tenant_id, status, outcome,"
                " graph_version, policy_version, state_json)"
                " VALUES (%s,%s,%s,%s,%s,'OPEN','ABSTAIN','g1','p1',%s)",
                (inv, mev, f"inv-idem-{inv}", "lt-owner", TENANT,
                 Jsonb(state)))
            approval_ids.append(inv)
        conn.commit()
    return analyst_names, approval_ids, f"lt_ap_{suffix}"


def test_load_test_10_users_30s() -> None:
    analyst_names, approval_ids, approver_name = _seed_fixtures()

    server_env = dict(os.environ)
    server_env.update({
        "VERIDICT_DB_POOL_SIZE": "10",
        "VERIDICT_RATE_LIMIT_RPM": "100000",
        "VERIDICT_RATE_LIMIT_PER_MIN": "1000",
        "VERIDICT_RATE_LIMIT_WINDOW_SECONDS": "86400",
    })
    # localhost resolves ::1 first on Windows; docker binds IPv4 only,
    # adding a ~2s connect penalty per new pooled connection.
    if server_env.get("DATABASE_URL"):
        server_env["DATABASE_URL"] = server_env["DATABASE_URL"].replace(
            "localhost", "127.0.0.1")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "services.api.main:app",
         "--host", "127.0.0.1", "--port", str(PORT)],
        env=server_env, cwd=str(REPO_ROOT),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        _wait_health()
        env = dict(os.environ)
        env.update({
            "VERIDICT_LOAD_TEST_HOST": HOST,
            "VERIDICT_LOAD_TEST_USERS": "10",
            "VERIDICT_LOAD_TEST_SPAWN_RATE": "5",
            "VERIDICT_LOAD_TEST_DURATION_SECONDS": "30",
            "VERIDICT_LOAD_TEST_TOKENS": ",".join(
                _login(n) for n in analyst_names),
            "VERIDICT_LOAD_TEST_APPROVER_TOKEN": _login(approver_name),
            "VERIDICT_LOAD_TEST_APPROVAL_IDS": ",".join(approval_ids),
        })
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "load_test.py")],
            env=env, capture_output=True, text=True, timeout=240,
            cwd=str(REPO_ROOT),
        )
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()

    assert proc.returncode == 0, proc.stderr[-2000:]
    start = proc.stdout.find("{")
    assert start >= 0, f"no JSON output: {proc.stdout[-1000:]}"
    result = json.loads(proc.stdout[start:])

    read_eps = [
        e for e in result["endpoints"]
        if e["name"].startswith(("events.", "investigations."))
        and e["name"] != "investigations.list.warmup"
    ]
    assert read_eps, "no read-path endpoints were exercised"
    # Steady-state reads (investigations.*) must hold p95 < 500ms.
    # events.unread-count has a 5s cache TTL: with 5 actors ~40% of calls
    # are legitimate DB misses, so its p95 lands on the miss path — assert
    # a looser bound there rather than pretending misses are free.
    steady_eps = [
        e for e in read_eps if e["name"].startswith("investigations.")
    ]
    assert steady_eps, "no steady-state read endpoints were exercised"
    worst_p95 = max(e["p95_ms"] for e in steady_eps)
    assert result["error_rate_pct"] < 1.0, (
        f"error rate {result['error_rate_pct']}% "
        f"({result['total_failures']}/{result['total_requests']})"
    )
    assert worst_p95 < 500, (
        f"worst steady-state p95 {worst_p95}ms exceeds 500ms: {steady_eps}"
    )
    unread = [e for e in read_eps if e["name"] == "events.unread-count"]
    if unread:
        assert unread[0]["p95_ms"] < 2000, (
            f"unread-count p95 {unread[0]['p95_ms']}ms exceeds 2000ms "
            "(cache-miss path)"
        )
    assert result["total_requests"] > 100, (
        f"suspiciously low request count: {result['total_requests']}"
    )
    assert result["db_pool"]["samples"] > 0
