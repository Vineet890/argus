"""Independent review script:
1. Verifies veridict_runtime least-privilege & prohibited ops on live veridict DB (rolled back).
2. Spawns real uvicorn child process (finds ACTUAL Python worker PID, not trampoline!).
3. Measures app RSS/CPU + docker stats veridict-db + host RAM under:
   - Idle (/health, no ML loaded)
   - Normal investigation (real retrieval + cached models + real Groq)
   - Bounded concurrent load (4 threads x 16 requests)
4. Runs full process-restart verification (session, investigation, approval, replay, external checkpoint).
"""
from __future__ import annotations

import concurrent.futures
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
from packages.core.checkpoint_export import sign_and_export_latest, verify_against_external_file
from packages.core.contracts import Role
from packages.db.connection import close_pool
from packages.db.control_plane import PostgresControlPlaneStore
from packages.db.migrate import migrate


def find_tree_metrics(root_pid: int) -> tuple[int, float, float]:
    """Sum WorkingSet64 (MB) and CPU (s) across root_pid and all descendant processes."""
    ps = (
        f"$all = Get-CimInstance Win32_Process; "
        f"$ids = @({root_pid}); "
        f"$queue = @({root_pid}); "
        f"while ($queue.Count -gt 0) {{ "
        f"  $cur = $queue[0]; $queue = $queue | Select-Object -Skip 1; "
        f"  $kids = $all | Where-Object {{ $_.ParentProcessId -eq $cur }} | Select-Object -ExpandProperty ProcessId; "
        f"  foreach ($k in $kids) {{ if ($ids -notcontains $k) {{ $ids += $k; $queue += $k }} }} "
        f"}}; "
        f"$procs = Get-Process -Id $ids -ErrorAction SilentlyContinue; "
        f"$rss = ($procs | Measure-Object -Property WorkingSet64 -Sum).Sum / 1MB; "
        f"$cpu = ($procs | Measure-Object -Property CPU -Sum).Sum; "
        f"$deepest = ($procs | Sort-Object WorkingSet64 -Descending | Select-Object -First 1).Id; "
        f"Write-Output \"$deepest|$([math]::Round($rss,2))|$([math]::Round($cpu,2))\""
    )
    out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps], text=True).strip()
    pid_s, rss_s, cpu_s = out.split("|")
    return int(pid_s), float(rss_s), float(cpu_s)


def docker_db_stats() -> str:
    return subprocess.check_output(
        ["docker", "stats", "veridict-db", "--no-stream", "--format", "cpu={{.CPUPerc}} mem={{.MemUsage}} pids={{.PIDs}}"],
        text=True,
    ).strip()


def host_ram() -> str:
    return subprocess.check_output(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "$os = Get-CimInstance Win32_OperatingSystem; "
            "$u = [math]::Round(($os.TotalVisibleMemorySize - $os.FreePhysicalMemory)/1MB,2); "
            "$t = [math]::Round($os.TotalVisibleMemorySize/1MB,2); "
            "Write-Output \"$u/$t GB\"",
        ],
        text=True,
    ).strip()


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
    runtime_url = os.environ["DATABASE_URL"]
    admin_url = os.environ["MIGRATION_DATABASE_URL"]

    print("=== 1. LIVE RUNTIME ROLE VERIFICATION (main veridict DB, rolled back) ===")
    with psycopg.connect(runtime_url) as rconn:
        with rconn.cursor() as cur:
            cur.execute("SELECT session_user, current_user")
            print("IDENTITY:", cur.fetchone())
            cur.execute("SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            print("PRIV_FLAGS:", cur.fetchone())
            cur.execute("SELECT count(*) FROM documents")
            docs = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM chunks")
            chunks = cur.fetchone()[0]
            print(f"READ_MAIN_DB: docs={docs} chunks={chunks}")
            for label, stmt in [
                ("CREATE_ROLE", "CREATE ROLE argus_tmp_evil NOLOGIN"),
                ("CREATE_TABLE", "CREATE TABLE argus_tmp_evil (x INT)"),
                ("ALTER_TABLE", "ALTER TABLE documents ADD COLUMN argus_tmp_x TEXT"),
                ("DELETE_AUDIT", "DELETE FROM audit_events WHERE sequence_number = -1"),
                ("UPDATE_AUDIT", "UPDATE audit_events SET actor_id='x' WHERE sequence_number = -1"),
                ("TRUNCATE_AUDIT", "TRUNCATE TABLE audit_events"),
                ("DELETE_INV", "DELETE FROM investigations WHERE investigation_id='x'"),
                ("UPDATE_POLICY", "UPDATE policy_versions SET author='x' WHERE version='x'"),
                ("DELETE_APPROVAL", "DELETE FROM approval_actions WHERE action_id='x'"),
            ]:
                cur.execute("SAVEPOINT sp")
                try:
                    cur.execute(stmt)
                    print(f"FAIL_{label}")
                except Exception as exc:
                    print(f"DENIED_{label}: {type(exc).__name__}")
                    cur.execute("ROLLBACK TO SAVEPOINT sp")
            rconn.rollback()

    print("\n=== 2. COMBINED APP + DB MEASUREMENTS & REAL RESTART E2E ===")
    a_parsed = urlparse(admin_url)
    r_parsed = urlparse(runtime_url)
    temp_db = "argus_review_e2e"
    pg_admin_url = urlunparse(a_parsed._replace(path="/postgres"))
    temp_admin_url = urlunparse(a_parsed._replace(path=f"/{temp_db}"))
    temp_runtime_url = urlunparse(r_parsed._replace(path=f"/{temp_db}"))
    port = 8766
    base_http = f"http://127.0.0.1:{port}"
    ext_key = "review-ext-key-placeholder"
    ext_key_id = "review-k1"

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

        pg_store = PostgresControlPlaneStore()
        seeder = AuthService(user_store=pg_store, session_store=pg_store, require_argon2=True)
        seeder.create_user(username="analyst1", password="AnalystPassword!1", role=Role.ANALYST, tenant_id="t1")
        seeder.create_user(username="approver1", password="ApproverPassword!1", role=Role.APPROVER, tenant_id="t1")
        close_pool()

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
            ext_cp = Path(ext_dir) / "external_cp.jsonl"
            proc = spawn_uvicorn(sub_env, port)
            wait_health(f"{base_http}/health")
            worker_pid, rss_mb, cpu_s = find_tree_metrics(proc.pid)
            print(f"STAGE_IDLE: worker_pid={worker_pid} app_tree_rss_mb={rss_mb} app_cpu_s={cpu_s} db=({docker_db_stats()}) host_ram={host_ram()}")

            with httpx.Client(base_url=base_http, timeout=150.0) as client:
                tok_a = client.post("/auth/login", json={"username": "analyst1", "password": "AnalystPassword!1"}).json()["access_token"]
                hdr_a = {"Authorization": f"Bearer {tok_a}"}
                tok_ap = client.post("/auth/login", json={"username": "approver1", "password": "ApproverPassword!1"}).json()["access_token"]
                hdr_ap = {"Authorization": f"Bearer {tok_ap}"}

                t0 = time.perf_counter()
                inv = client.post(
                    "/investigations",
                    headers=hdr_a,
                    json={"headline": "Apple faces new supply chain sanctions", "portfolio_name": "Review Book", "positions": [{"ticker": "AAPL", "quantity": 10, "unit_price": 200}]},
                )
                inv_s = round(time.perf_counter() - t0, 2)
                assert inv.status_code == 200, inv.text
                inv_data = inv.json()
                inv_id = inv_data["investigation_id"]
                worker_pid, rss_mb, cpu_s = find_tree_metrics(proc.pid)
                print(f"STAGE_AFTER_INVESTIGATION: latency_s={inv_s} outcome={inv_data['outcome']} loss={inv_data['expected_loss']} worker_pid={worker_pid} app_tree_rss_mb={rss_mb} app_cpu_s={cpu_s} db=({docker_db_stats()}) host_ram={host_ram()}")

                appr = client.post(
                    f"/investigations/{inv_id}/approvals",
                    headers=hdr_ap,
                    json={"decision": "approve", "reason": "Review verified.", "idempotency_key": "rv-k1"},
                )
                assert appr.status_code == 200

                # Bounded concurrent load (4 threads x 16 mixed read requests).
                def _mixed(i: int) -> int:
                    with httpx.Client(base_url=base_http, timeout=15.0) as c:
                        if i % 3 == 0:
                            return c.get("/health").status_code
                        if i % 3 == 1:
                            return c.get("/auth/me", headers=hdr_a).status_code
                        return c.get(f"/investigations/{inv_id}", headers=hdr_a).status_code

                t_c = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                    codes = list(ex.map(_mixed, range(16)))
                conc_ms = round((time.perf_counter() - t_c) * 1000, 1)
                assert all(c == 200 for c in codes), codes
                worker_pid, rss_mb, cpu_s = find_tree_metrics(proc.pid)
                print(f"STAGE_CONCURRENT_16x4: total_ms={conc_ms} all_200=True worker_pid={worker_pid} app_tree_rss_mb={rss_mb} app_cpu_s={cpu_s} db=({docker_db_stats()}) host_ram={host_ram()}")

            cp = sign_and_export_latest(PostgresAuditStore(), export_path=ext_cp, key_id=ext_key_id, secret_key=ext_key)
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
            print(f"RESTART_VERIFY: session_survived=True approval_survived=True replay_exact=True logout_revoked=True ext_cp_valid={ev.valid} count={ev.record_count}")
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
