"""Real OS process termination & restart E2E test using non-superuser veridict_runtime."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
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
    sign_and_export_latest,
    verify_against_external_file,
)
from packages.core.contracts import Role
from packages.db.connection import close_pool
from packages.db.control_plane import PostgresControlPlaneStore
from packages.db.migrate import migrate


def wait_for_health(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.4)
    raise TimeoutError(f"Server did not become healthy at {url} within {timeout_s}s")


def get_proc_rss_mb(pid: int) -> float:
    out = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).WorkingSet64 / 1MB"],
        text=True,
    ).strip()
    return round(float(out), 2)


def get_system_ram_gb() -> str:
    out = subprocess.check_output(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "$os = Get-CimInstance Win32_OperatingSystem; "
            "$used = [math]::Round(($os.TotalVisibleMemorySize - $os.FreePhysicalMemory)/1MB, 2); "
            "$tot = [math]::Round($os.TotalVisibleMemorySize/1MB, 2); "
            "Write-Output \"$used / $tot GB\"",
        ],
        text=True,
    ).strip()
    return out


def spawn_uvicorn(env: dict[str, str], port: int) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "services.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def main() -> None:
    admin_base = os.environ["MIGRATION_DATABASE_URL"]
    runtime_base = os.environ["DATABASE_URL"]
    a_parsed = urlparse(admin_base)
    r_parsed = urlparse(runtime_base)

    temp_db = "argus_restart_e2e"
    pg_admin_url = urlunparse(a_parsed._replace(path="/postgres"))
    temp_admin_url = urlunparse(a_parsed._replace(path=f"/{temp_db}"))
    temp_runtime_url = urlunparse(r_parsed._replace(path=f"/{temp_db}"))
    port = 8765
    base_http = f"http://127.0.0.1:{port}"
    ext_key = "ext-restart-signing-key-placeholder"
    ext_key_id = "ext-restart-k1"

    admin = psycopg.connect(pg_admin_url, autocommit=True)
    proc: subprocess.Popen | None = None
    try:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))

        # Apply all 4 migrations via admin/migration role (never runtime!).
        os.environ["MIGRATION_DATABASE_URL"] = temp_admin_url
        os.environ["DATABASE_URL"] = temp_runtime_url
        applied = migrate()
        print("RESTART_E2E_MIGRATIONS:", applied)

        # Confirm veridict_runtime is non-superuser on the temp DB too.
        with psycopg.connect(temp_admin_url, autocommit=True) as tconn:
            with tconn.cursor() as cur:
                cur.execute("REVOKE CREATE ON SCHEMA public FROM veridict_runtime")
        with psycopg.connect(temp_runtime_url) as rconn:
            with rconn.cursor() as cur:
                cur.execute("SELECT session_user, current_user")
                print("TEMP_DB_RUNTIME_USER:", cur.fetchone())

        # Copy 2 real sec_10k docs read-only from main veridict DB using admin connection.
        with psycopg.connect(admin_base) as src, psycopg.connect(temp_admin_url) as dst:
            with src.cursor() as sc, dst.cursor() as dc:
                sc.execute(
                    "SELECT id, source_id, title, source_type, url, published_at, content_hash, raw_text, metadata "
                    "FROM documents WHERE source_type = 'sec_10k' ORDER BY id"
                )
                for row in sc.fetchall():
                    old_id = row[0]
                    dc.execute(
                        "INSERT INTO documents (source_id, title, source_type, url, published_at, content_hash, raw_text, metadata) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                        (row[1], row[2], row[3], row[4], row[5], row[6], row[7], Jsonb(row[8] or {})),
                    )
                    new_id = dc.fetchone()[0]
                    sc.execute(
                        "SELECT chunk_index, section, content, content_hash, token_count, embedding::text, embedding_model, metadata "
                        "FROM chunks WHERE document_id = %s ORDER BY chunk_index",
                        (old_id,),
                    )
                    dc.executemany(
                        "INSERT INTO chunks (document_id, chunk_index, section, content, content_hash, token_count, embedding, embedding_model, metadata) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s::vector, %s, %s)",
                        [
                            (new_id, c[0], c[1], c[2], c[3], c[4], c[5], c[6], Jsonb(c[7] or {}))
                            for c in sc.fetchall()
                        ],
                    )
                dst.commit()

        # Seed Argon2id users via runtime role!
        pg_store = PostgresControlPlaneStore()
        seeder_auth = AuthService(user_store=pg_store, session_store=pg_store, require_argon2=True)
        seeder_auth.create_user(username="analyst1", password="AnalystPassword!1", role=Role.ANALYST, tenant_id="t1")
        seeder_auth.create_user(username="approver1", password="ApproverPassword!1", role=Role.APPROVER, tenant_id="t1")
        seeder_auth.create_user(username="viewer2", password="ViewerPassword!2", role=Role.VIEWER, tenant_id="t2")
        close_pool()
        print("SEEDED_ARGON2ID_USERS_OK")

        # Subprocess env uses strictly NON-SUPERUSER runtime URL (no MIGRATION_DATABASE_URL!).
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
            ext_cp_file = Path(ext_dir) / "external_checkpoints.jsonl"

            # --- OS PROCESS #1 ---
            proc = spawn_uvicorn(sub_env, port)
            wait_for_health(f"{base_http}/health")
            pid1 = proc.pid
            print(f"PROC1_STARTED pid={pid1} rss_idle_mb={get_proc_rss_mb(pid1)} sys_ram={get_system_ram_gb()}")

            with httpx.Client(base_url=base_http, timeout=60.0) as client:
                assert client.get("/investigations").status_code == 401
                la = client.post("/auth/login", json={"username": "analyst1", "password": "AnalystPassword!1"})
                assert la.status_code == 200
                analyst_token = la.json()["access_token"]
                analyst_hdr = {"Authorization": f"Bearer {analyst_token}"}

                lap = client.post("/auth/login", json={"username": "approver1", "password": "ApproverPassword!1"})
                assert lap.status_code == 200
                approver_hdr = {"Authorization": f"Bearer {lap.json()['access_token']}"}

                t0 = time.perf_counter()
                inv_r = client.post(
                    "/investigations",
                    headers=analyst_hdr,
                    json={
                        "headline": "Apple faces new supply chain sanctions",
                        "portfolio_name": "Restart E2E Book",
                        "positions": [{"ticker": "AAPL", "quantity": 10, "unit_price": 200}],
                    },
                )
                elapsed = round(time.perf_counter() - t0, 2)
                assert inv_r.status_code == 200, inv_r.text
                inv = inv_r.json()
                inv_id = inv["investigation_id"]
                print(
                    f"PROC1_INV_OK time_s={elapsed} outcome={inv['outcome']} "
                    f"loss={inv['expected_loss']} src={inv['severity_source']} "
                    f"rss_after_ml_mb={get_proc_rss_mb(pid1)} sys_ram={get_system_ram_gb()}"
                )

                appr = client.post(
                    f"/investigations/{inv_id}/approvals",
                    headers=approver_hdr,
                    json={"decision": "approve", "reason": "Verified pre-restart.", "idempotency_key": "r-k1"},
                )
                assert appr.status_code == 200, appr.text
                assert appr.json()["resulting_outcome"] == "APPROVED"

            # Export signed checkpoint externally (outside Postgres!).
            cp = sign_and_export_latest(
                PostgresAuditStore(),
                export_path=ext_cp_file,
                key_id=ext_key_id,
                secret_key=ext_key,
            )
            close_pool()
            print(f"EXTERNAL_CHECKPOINT_EXPORTED seq={cp.sequence} key_id={cp.key_id}")

            # --- TERMINATE OS PROCESS #1 ---
            proc.terminate()
            proc.wait(timeout=10)
            print(f"PROC1_TERMINATED pid={pid1} rc={proc.returncode}")
            proc = None

            # --- OS PROCESS #2 (fresh uvicorn PID!) ---
            proc = spawn_uvicorn(sub_env, port)
            wait_for_health(f"{base_http}/health")
            pid2 = proc.pid
            assert pid2 != pid1
            print(f"PROC2_STARTED pid={pid2} rss_idle_mb={get_proc_rss_mb(pid2)}")

            with httpx.Client(base_url=base_http, timeout=30.0) as client:
                # CRITICAL: Pre-restart session token MUST STILL WORK without logging in again!
                me_r = client.get("/auth/me", headers=analyst_hdr)
                assert me_r.status_code == 200, f"Session did not survive restart: {me_r.status_code} {me_r.text}"
                assert me_r.json()["actor"]["username"] == "analyst1"
                print("SESSION_SURVIVED_REAL_PROCESS_RESTART: OK")

                persisted = client.get(f"/investigations/{inv_id}", headers=analyst_hdr)
                assert persisted.status_code == 200
                assert persisted.json()["outcome"] == "APPROVED"
                assert len(persisted.json()["approvals"]) == 1
                print("INVESTIGATION_AND_APPROVAL_SURVIVED_RESTART: OK")

                replay = client.post(f"/investigations/{inv_id}/replay", headers=analyst_hdr, json={"mode": "exact"})
                assert replay.status_code == 200
                assert replay.json()["exact_match"] is True
                print("EXACT_REPLAY_AFTER_RESTART: OK")

                # Logout revokes session in Postgres immediately.
                assert client.post("/auth/logout", headers=analyst_hdr).status_code == 200
                assert client.get("/auth/me", headers=analyst_hdr).status_code == 401
                print("SESSION_REVOCATION_AFTER_RESTART: OK")

            # Independently verify DB audit chain against EXTERNAL checkpoint file!
            ext_verify = verify_against_external_file(
                PostgresAuditStore(),
                export_path=ext_cp_file,
                keyring={ext_key_id: ext_key},
            )
            assert ext_verify.valid is True and ext_verify.checkpoint_verified is True
            print(f"EXTERNAL_CHECKPOINT_VERIFY: valid={ext_verify.valid} count={ext_verify.record_count} cp_verified={ext_verify.checkpoint_verified}")

            # Verify password hashes in Postgres are Argon2id.
            with psycopg.connect(temp_runtime_url) as rconn:
                with rconn.cursor() as cur:
                    cur.execute("SELECT username, left(password_hash, 10) FROM users ORDER BY username")
                    print("USER_HASH_PREFIXES:", cur.fetchall())
                    cur.execute("SELECT count(*) FROM auth_sessions WHERE revoked = TRUE")
                    print("REVOKED_SESSIONS_COUNT:", cur.fetchone()[0])
            close_pool()

            proc.terminate()
            proc.wait(timeout=10)
            proc = None
            print("PROC2_TERMINATED_CLEANLY")
    finally:
        if proc is not None:
            proc.kill()
            proc.wait(timeout=5)
        close_pool()
        os.environ["DATABASE_URL"] = runtime_base
        os.environ["MIGRATION_DATABASE_URL"] = admin_base
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
        admin.close()
        print("RESTART_E2E_TEMP_DB_DROPPED")


if __name__ == "__main__":
    main()
