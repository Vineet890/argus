"""Verify REAL PostgreSQL atomic rollback on fault injection + M-4 metadata + full restart E2E."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse

REPO = Path(r"C:\Users\Vineet Kumar\veridict")
sys.path.insert(0, str(REPO))

import httpx
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from dotenv import load_dotenv

load_dotenv(REPO / ".env")

from packages.core.audit import PostgresAuditStore
from packages.core.auth import AuthService
from packages.core.checkpoint_export import sign_and_export_latest, verify_against_external_file
from packages.core.checkpointer import PostgresWorkflowCheckpointer
from packages.core.contracts import Role
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, Position
from packages.core.service import InvestigationService
from packages.core.severity import SeverityJudgment
from packages.db.connection import close_pool
from packages.db.control_plane import PostgresControlPlaneStore
from packages.db.migrate import migrate


def wait_health(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2.0).status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise TimeoutError(f"Unhealthy: {url}")


def spawn_uvicorn(env: dict[str, str], port: int) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "services.api.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def main() -> None:
    admin_url = os.environ["MIGRATION_DATABASE_URL"]
    runtime_url = os.environ["DATABASE_URL"]
    a_parsed = urlparse(admin_url)
    r_parsed = urlparse(runtime_url)
    temp_db = "argus_targeted_e2e"
    pg_admin_url = urlunparse(a_parsed._replace(path="/postgres"))
    temp_admin_url = urlunparse(a_parsed._replace(path=f"/{temp_db}"))
    temp_runtime_url = urlunparse(r_parsed._replace(path=f"/{temp_db}"))
    port = 8767
    base_http = f"http://127.0.0.1:{port}"
    ext_key = "targeted-ext-key-placeholder"
    ext_key_id = "targeted-k1"

    admin = psycopg.connect(pg_admin_url, autocommit=True)
    proc: subprocess.Popen | None = None
    try:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
        os.environ["MIGRATION_DATABASE_URL"] = temp_admin_url
        os.environ["DATABASE_URL"] = temp_runtime_url
        migrate()
        with psycopg.connect(temp_admin_url, autocommit=True) as tc:
            tc.execute("REVOKE CREATE ON SCHEMA public FROM veridict_runtime")
        with psycopg.connect(admin_url) as src, psycopg.connect(temp_admin_url) as dst:
            with src.cursor() as sc, dst.cursor() as dc:
                sc.execute("SELECT id, source_id, title, source_type, url, published_at, content_hash, raw_text, metadata FROM documents WHERE source_type='sec_10k' ORDER BY id")
                for row in sc.fetchall():
                    dc.execute(
                        "INSERT INTO documents (source_id, title, source_type, url, published_at, content_hash, raw_text, metadata) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                        (row[1], row[2], row[3], row[4], row[5], row[6], row[7], Jsonb(row[8] or {})),
                    )
                    nid = dc.fetchone()[0]
                    sc.execute("SELECT chunk_index, section, content, content_hash, token_count, embedding::text, embedding_model, metadata FROM chunks WHERE document_id=%s ORDER BY chunk_index", (row[0],))
                    dc.executemany(
                        "INSERT INTO chunks (document_id, chunk_index, section, content, content_hash, token_count, embedding, embedding_model, metadata) VALUES (%s,%s,%s,%s,%s,%s,%s::vector,%s,%s)",
                        [(nid, c[0], c[1], c[2], c[3], c[4], c[5], c[6], Jsonb(c[7] or {})) for c in sc.fetchall()],
                    )
                dst.commit()

        # --- 1. REAL POSTGRES FAULT-INJECTION ATOMIC ROLLBACK TEST (M-3) ---
        pg_store = PostgresControlPlaneStore()
        auth_svc = AuthService(user_store=pg_store, session_store=pg_store, require_argon2=True)
        analyst = auth_svc.create_user(username="analyst1", password="AnalystPassword!1", role=Role.ANALYST, tenant_id="t1")
        auth_svc.create_user(username="approver1", password="ApproverPassword!1", role=Role.APPROVER, tenant_id="t1")

        class FailingPgAudit:
            def append(self, *args, **kwargs):
                raise RuntimeError("simulated postgres audit write failure")

        faulty_svc = InvestigationService(
            store=pg_store,
            audit_log=FailingPgAudit(),
            checkpointer=PostgresWorkflowCheckpointer(),
        )
        try:
            faulty_svc.run_and_store_investigation(
                analyst.to_actor(),
                MarketEvent(headline="Apple sanctions", timestamp=datetime.now(timezone.utc), asset_class="Equities", sentiment_score=-0.5),
                Portfolio(name="P", positions=[Position(ticker="AAPL", quantity=10, unit_price=200)]),
                judgment=SeverityJudgment(drop_fraction=0.1, reason="fault", source="test:f"),
                evidence=[{"id": 1, "source_id": "s1", "title": "T", "section": "A", "content": "c"}],
            )
            raise AssertionError("Expected RuntimeError from FailingPgAudit")
        except RuntimeError as exc:
            assert "simulated postgres audit write failure" in str(exc)

        with psycopg.connect(temp_runtime_url) as rconn:
            with rconn.cursor() as cur:
                for tbl in ("investigations", "evidence_sets", "model_assessments", "calculation_runs", "workflow_checkpoints", "audit_events"):
                    cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tbl)))
                    cnt = cur.fetchone()[0]
                    assert cnt == 0, f"Expected 0 rows in {tbl} after atomic rollback, got {cnt}!"
        print("PG_ATOMIC_ROLLBACK_OK: all 6 tables rolled back to 0 rows on audit fault")
        close_pool()

        # --- 2. REAL PROCESS RESTART E2E + M-4 METADATA CHECK ---
        sub_env = {
            **os.environ,
            "ARGUS_ENV": "development",
            "DATABASE_URL": temp_runtime_url,
            "ARGUS_AUDIT_SIGNING_KEY": ext_key,
            "ARGUS_AUDIT_SIGNING_KEY_ID": ext_key_id,
            "HF_HUB_OFFLINE": "1",
        }
        sub_env.pop("MIGRATION_DATABASE_URL", None)

        with tempfile.TemporaryDirectory() as ext_dir:
            ext_cp = Path(ext_dir) / "ext_cp.jsonl"
            proc = spawn_uvicorn(sub_env, port)
            wait_health(f"{base_http}/health")

            with httpx.Client(base_url=base_http, timeout=150.0) as client:
                tok_a = client.post("/auth/login", json={"username": "analyst1", "password": "AnalystPassword!1"}).json()["access_token"]
                hdr_a = {"Authorization": f"Bearer {tok_a}"}
                tok_ap = client.post("/auth/login", json={"username": "approver1", "password": "ApproverPassword!1"}).json()["access_token"]
                hdr_ap = {"Authorization": f"Bearer {tok_ap}"}

                inv_r = client.post(
                    "/investigations",
                    headers=hdr_a,
                    json={"headline": "Apple faces new supply chain sanctions", "portfolio_name": "E2E Book", "positions": [{"ticker": "AAPL", "quantity": 10, "unit_price": 200}]},
                )
                assert inv_r.status_code == 200, inv_r.text
                inv = inv_r.json()
                inv_id = inv["investigation_id"]
                assert inv["model_provider"] == "groq"
                assert inv["model_id"] == "openai/gpt-oss-20b"
                assert inv["request_hash"] and inv["response_hash"]

                appr = client.post(
                    f"/investigations/{inv_id}/approvals",
                    headers=hdr_ap,
                    json={"decision": "approve", "reason": "Verified.", "idempotency_key": "t-k1"},
                )
                assert appr.status_code == 200

            with psycopg.connect(temp_runtime_url) as rconn:
                with rconn.cursor() as cur:
                    cur.execute("SELECT provider, model_id, prompt_version, schema_version, request_hash IS NOT NULL, response_hash IS NOT NULL, fallback_used FROM model_assessments")
                    row = cur.fetchone()
                    print("MODEL_ASSESSMENTS_ROW:", row)
                    assert row[0] == "groq" and row[1] == "openai/gpt-oss-20b" and row[4] and row[5]

            sign_and_export_latest(PostgresAuditStore(), export_path=ext_cp, key_id=ext_key_id, secret_key=ext_key)
            close_pool()
            proc.terminate()
            proc.wait(timeout=10)
            proc = None

            proc = spawn_uvicorn(sub_env, port)
            wait_health(f"{base_http}/health")
            with httpx.Client(base_url=base_http, timeout=30.0) as client:
                assert client.get("/auth/me", headers=hdr_a).status_code == 200
                assert client.get(f"/investigations/{inv_id}", headers=hdr_a).json()["outcome"] == "APPROVED"
                assert client.post(f"/investigations/{inv_id}/replay", headers=hdr_a, json={"mode": "exact"}).json()["exact_match"] is True
                assert client.post("/auth/logout", headers=hdr_a).status_code == 200
                assert client.get("/auth/me", headers=hdr_a).status_code == 401
            ev = verify_against_external_file(PostgresAuditStore(), export_path=ext_cp, keyring={ext_key_id: ext_key})
            assert ev.valid and ev.checkpoint_verified
            print(f"RESTART_E2E_OK: ext_cp_valid={ev.valid} count={ev.record_count}")
            close_pool()
            proc.terminate()
            proc.wait(timeout=10)
            proc = None
    finally:
        if proc is not None:
            proc.kill()
            proc.wait(timeout=5)
        close_pool()
        os.environ["DATABASE_URL"] = runtime_url
        os.environ["MIGRATION_DATABASE_URL"] = admin_url
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
        admin.close()
        print("CLEANUP_DONE")


if __name__ == "__main__":
    main()
