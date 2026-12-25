"""Live Postgres verification of migration 0005, Ed25519 checkpoints, atomic approval/replay bundles, jobs, and restart."""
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
from packages.core.checkpoint_export import (
    generate_ed25519_keypair_pem,
    sign_and_export_ed25519,
    verify_checkpoint_ed25519,
)
from packages.core.contracts import Role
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
    temp_db = "argus_left4_e2e"
    pg_admin_url = urlunparse(a_parsed._replace(path="/postgres"))
    temp_admin_url = urlunparse(a_parsed._replace(path=f"/{temp_db}"))
    temp_runtime_url = urlunparse(r_parsed._replace(path=f"/{temp_db}"))
    port = 8768
    base_http = f"http://127.0.0.1:{port}"
    priv_pem, pub_pem = generate_ed25519_keypair_pem()

    admin = psycopg.connect(pg_admin_url, autocommit=True)
    proc: subprocess.Popen | None = None
    try:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
        os.environ["MIGRATION_DATABASE_URL"] = temp_admin_url
        os.environ["DATABASE_URL"] = temp_runtime_url
        applied = migrate()
        assert "0005_security_hardening" in applied
        print("MIGRATIONS_0001_TO_0005_OK:", applied)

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

        # Verify veridict_runtime cannot DELETE from investigation_jobs.
        with psycopg.connect(temp_runtime_url) as rc:
            with rc.cursor() as cur:
                cur.execute("SAVEPOINT sp")
                try:
                    cur.execute("DELETE FROM investigation_jobs WHERE job_id = 'none'")
                    raise AssertionError("veridict_runtime should not DELETE investigation_jobs")
                except psycopg.errors.InsufficientPrivilege:
                    cur.execute("ROLLBACK TO SAVEPOINT sp")
                    print("DENIED_DELETE_JOBS: InsufficientPrivilege")

        pg_store = PostgresControlPlaneStore()
        auth_svc = AuthService(user_store=pg_store, session_store=pg_store, require_argon2=True)
        auth_svc.create_user(username="analyst1", password="AnalystPassword!1", role=Role.ANALYST, tenant_id="t1")
        auth_svc.create_user(username="approver1", password="ApproverPassword!1", role=Role.APPROVER, tenant_id="t1")
        auth_svc.create_user(username="admin1", password="AdminPassword!1", role=Role.ADMIN, tenant_id="t1")
        close_pool()

        sub_env = {
            **os.environ,
            "ARGUS_ENV": "development",
            "DATABASE_URL": temp_runtime_url,
            "HF_HUB_OFFLINE": "1",
        }
        sub_env.pop("MIGRATION_DATABASE_URL", None)

        with tempfile.TemporaryDirectory() as ext_dir:
            ed_file = Path(ext_dir) / "ed25519_checkpoints.jsonl"
            proc = spawn_uvicorn(sub_env, port)
            wait_health(f"{base_http}/health")

            with httpx.Client(base_url=base_http, timeout=150.0) as client:
                ready = client.get("/ready")
                assert ready.status_code == 200 and ready.json()["storage"] == "postgres"
                print("READY_ENDPOINT_OK:", ready.json())

                client.cookies.clear()
                tok_a = client.post("/v1/auth/login", json={"username": "analyst1", "password": "AnalystPassword!1"}).json()["access_token"]
                hdr_a = {"Authorization": f"Bearer {tok_a}"}
                client.cookies.clear()
                tok_ap = client.post("/v1/auth/login", json={"username": "approver1", "password": "ApproverPassword!1"}).json()["access_token"]
                hdr_ap = {"Authorization": f"Bearer {tok_ap}"}
                client.cookies.clear()
                tok_ad = client.post("/v1/auth/login", json={"username": "admin1", "password": "AdminPassword!1"}).json()["access_token"]
                hdr_ad = {"Authorization": f"Bearer {tok_ad}"}
                client.cookies.clear()

                # Async durable job submission -> poll until SUCCEEDED.
                job_r = client.post(
                    "/v1/investigations/jobs",
                    headers=hdr_a,
                    json={"headline": "Apple faces new supply chain sanctions", "portfolio_name": "Async Book", "positions": [{"ticker": "AAPL", "quantity": 10, "unit_price": 200}]},
                )
                assert job_r.status_code == 202, job_r.text
                job_id = job_r.json()["job_id"]
                inv_id = None
                for _ in range(180):
                    st = client.get(f"/v1/investigations/jobs/{job_id}", headers=hdr_a).json()
                    if st["status"] in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                        print("ASYNC_JOB_DONE:", st["status"], "attempts=", st["attempts"], "err=", st["error_code"])
                        assert st["status"] == "SUCCEEDED", st
                        inv_id = st["result_investigation_id"]
                        break
                    time.sleep(0.5)
                assert inv_id is not None

                # Atomic approval bundle.
                appr = client.post(
                    f"/v1/investigations/{inv_id}/approvals",
                    headers=hdr_ap,
                    json={"decision": "approve", "reason": "Atomic verified.", "idempotency_key": "l4-k1"},
                )
                assert appr.status_code == 200 and appr.json()["resulting_outcome"] == "APPROVED"

                # Admin metrics endpoint.
                met = client.get("/v1/system/metrics", headers=hdr_ad)
                assert met.status_code == 200 and met.json()["counters"].get("jobs.succeeded", 0) >= 1
                print("METRICS_OK:", {k: v for k, v in met.json()["counters"].items() if k.startswith(("jobs.", "llm."))})

            # Sign Ed25519 checkpoint externally (public-key-only verification!).
            cp = sign_and_export_ed25519(
                PostgresAuditStore(),
                export_path=ed_file,
                key_id="ed-live-1",
                private_key_pem=priv_pem,
            )
            close_pool()
            proc.terminate()
            proc.wait(timeout=10)
            proc = None

            # Restart fresh uvicorn PID and verify session + approval + replay + Ed25519 public verification.
            proc = spawn_uvicorn(sub_env, port)
            wait_health(f"{base_http}/health")
            with httpx.Client(base_url=base_http, timeout=30.0) as client:
                assert client.get("/v1/auth/me", headers=hdr_a).status_code == 200
                assert client.get(f"/v1/investigations/{inv_id}", headers=hdr_a).json()["outcome"] == "APPROVED"
                rep = client.post(f"/v1/investigations/{inv_id}/replay", headers=hdr_a, json={"mode": "exact"})
                assert rep.status_code == 200 and rep.json()["exact_match"] is True
                assert client.post("/v1/auth/logout", headers=hdr_a).status_code == 200
                assert client.get("/v1/auth/me", headers=hdr_a).status_code == 401
            ev = verify_checkpoint_ed25519(cp, PostgresAuditStore(), public_keyring={"ed-live-1": pub_pem})
            assert ev.valid and ev.checkpoint_verified
            print(f"ED25519_AND_RESTART_OK: valid={ev.valid} count={ev.record_count} cp_verified={ev.checkpoint_verified}")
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
