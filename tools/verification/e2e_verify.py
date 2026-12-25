"""Full end-to-end durable Postgres verification against an isolated temp DB.

Never pollutes the real `veridict` database's append-only audit ledger!
Measures real process RSS memory and request latencies at each stage.
"""
from __future__ import annotations

import concurrent.futures
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse, urlunparse

REPO = Path(r"C:\Users\Vineet Kumar\veridict")
sys.path.insert(0, str(REPO))

from dotenv import load_dotenv
load_dotenv(REPO / ".env")

import psycopg
from psycopg import sql
from fastapi.testclient import TestClient

from packages.core.config import Settings
from packages.core.contracts import Role
from packages.core.auth import AuthService
from packages.core.service import InvestigationService
from packages.db.connection import close_pool
from packages.db.migrate import migrate
from services.api.main import create_app


def get_rss_mb() -> float:
    pid = os.getpid()
    out = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).WorkingSet64 / 1MB"],
        text=True,
    ).strip()
    return round(float(out), 2)


def main() -> None:
    base_url = os.environ["DATABASE_URL"]
    parsed = urlparse(base_url)
    admin_url = urlunparse(parsed._replace(path="/postgres"))
    e2e_db = "argus_e2e_verify"
    e2e_url = urlunparse(parsed._replace(path=f"/{e2e_db}"))

    # Check if Groq key is set without printing its value!
    groq_configured = bool(os.getenv("GROQ_API_KEY"))
    print(f"GROQ_API_KEY_CONFIGURED: {groq_configured}")
    print(f"RSS_START_MB: {get_rss_mb()}")

    admin = psycopg.connect(admin_url, autocommit=True)
    try:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(e2e_db)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(e2e_db)))

        # Point DATABASE_URL strictly at the isolated temp database.
        os.environ["DATABASE_URL"] = e2e_url
        os.environ["ARGUS_AUDIT_SIGNING_KEY"] = "e2e-external-signing-key-placeholder"
        os.environ["ARGUS_AUDIT_SIGNING_KEY_ID"] = "e2e-key-1"

        applied = migrate()
        print(f"E2E_MIGRATIONS_APPLIED: {applied}")

        # Seed the two real sec_10k documents & chunks from the main DB (read-only copy).
        with psycopg.connect(base_url) as src, psycopg.connect(e2e_url) as dst:
            with src.cursor() as sc, dst.cursor() as dc:
                sc.execute(
                    "SELECT id, source_id, title, source_type, url, published_at, content_hash, raw_text, metadata "
                    "FROM documents WHERE source_type = 'sec_10k' ORDER BY id"
                )
                doc_rows = sc.fetchall()
                id_map = {}
                for row in doc_rows:
                    old_id = row[0]
                    from psycopg.types.json import Jsonb
                    dc.execute(
                        "INSERT INTO documents (source_id, title, source_type, url, published_at, content_hash, raw_text, metadata) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                        (row[1], row[2], row[3], row[4], row[5], row[6], row[7], Jsonb(row[8] or {})),
                    )
                    new_id = dc.fetchone()[0]
                    id_map[old_id] = new_id
                    sc.execute(
                        "SELECT chunk_index, section, content, content_hash, token_count, embedding::text, embedding_model, metadata "
                        "FROM chunks WHERE document_id = %s ORDER BY chunk_index",
                        (old_id,),
                    )
                    chunk_rows = sc.fetchall()
                    dc.executemany(
                        "INSERT INTO chunks (document_id, chunk_index, section, content, content_hash, token_count, embedding, embedding_model, metadata) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s::vector, %s, %s)",
                        [
                            (new_id, c[0], c[1], c[2], c[3], c[4], c[5], c[6], Jsonb(c[7] or {}))
                            for c in chunk_rows
                        ],
                    )
                dst.commit()
        print(f"E2E_CORPUS_COPIED_DOCS: {len(doc_rows)}")

        # --- Phase A: Server instance #1 (real Postgres storage, NO mocks!) ---
        settings = Settings(env="development", rate_limit_per_min=100, max_body_bytes=32768)
        app1 = create_app(settings=settings)
        # Verify runtime wired Postgres (NOT in-memory!).
        assert app1.state.investigation_service.store is not None, "Expected PostgresControlPlaneStore!"
        assert type(app1.state.investigation_service.audit_log).__name__ == "PostgresAuditStore"
        assert type(app1.state.investigation_service.checkpointer).__name__ == "PostgresWorkflowCheckpointer"
        print("RUNTIME_WIRING_CONFIRMED: PostgresControlPlaneStore + PostgresAuditStore + PostgresWorkflowCheckpointer")

        # Seed users directly in Postgres users table.
        auth1: AuthService = app1.state.auth_service
        auth1.create_user(username="viewer1", password="ViewerPassword!1", role=Role.VIEWER, tenant_id="tenant-a")
        auth1.create_user(username="analyst1", password="AnalystPassword!1", role=Role.ANALYST, tenant_id="tenant-a")
        auth1.create_user(username="approver1", password="ApproverPassword!1", role=Role.APPROVER, tenant_id="tenant-a")
        auth1.create_user(username="admin1", password="AdminPassword!1", role=Role.ADMIN, tenant_id="tenant-a")
        auth1.create_user(username="other1", password="OtherPassword!1", role=Role.VIEWER, tenant_id="tenant-b")

        client1 = TestClient(app1)
        h = client1.get("/health")
        assert h.status_code == 200
        print(f"RSS_AFTER_HEALTH_NO_MODELS_MB: {get_rss_mb()}")

        def login(client, user, pw):
            r = client.post("/auth/login", json={"username": user, "password": pw})
            assert r.status_code == 200, f"Login failed: {r.status_code} {r.text}"
            d = r.json()
            return d["access_token"], d["csrf_token"]

        # Verify cookie flags directly.
        login_resp = client1.post("/auth/login", json={"username": "analyst1", "password": "AnalystPassword!1"})
        set_cookie = login_resp.headers.get("set-cookie", "")
        print(f"SET_COOKIE_FLAGS: {set_cookie.split(';', 1)[1].strip() if ';' in set_cookie else set_cookie}")
        a_tok, a_csrf = login_resp.json()["access_token"], login_resp.json()["csrf_token"]
        a_hdr = {"Authorization": f"Bearer {a_tok}"}

        v_tok, _ = login(client1, "viewer1", "ViewerPassword!1")
        v_hdr = {"Authorization": f"Bearer {v_tok}"}
        ap_tok, _ = login(client1, "approver1", "ApproverPassword!1")
        ap_hdr = {"Authorization": f"Bearer {ap_tok}"}
        ad_tok, _ = login(client1, "admin1", "AdminPassword!1")
        ad_hdr = {"Authorization": f"Bearer {ad_tok}"}
        o_tok, _ = login(client1, "other1", "OtherPassword!1")
        o_hdr = {"Authorization": f"Bearer {o_tok}"}

        # Security checks against live server (use fresh anonymous client without cookies!).
        anon_client = TestClient(app1)
        assert anon_client.get("/investigations").status_code == 401
        assert client1.post("/events", headers=v_hdr, json={"headline": "Apple test"}).status_code == 403
        assert client1.get("/audit/events", headers=v_hdr).status_code == 403
        # Cookie-only client (no Bearer header, no X-CSRF-Token) must be blocked with 403.
        cookie_only = TestClient(app1)
        cookie_only.post("/auth/login", json={"username": "analyst1", "password": "AnalystPassword!1"})
        assert cookie_only.post("/events", json={"headline": "CSRF missing"}).status_code == 403

        # Full E2E investigation (real Postgres hybrid retrieval + real reranker + real LLM gateway!).
        t0 = time.perf_counter()
        inv_resp = client1.post(
            "/investigations",
            headers=a_hdr,
            json={
                "headline": "Apple faces new supply chain sanctions",
                "portfolio_name": "E2E Verification Book",
                "positions": [
                    {"ticker": "AAPL", "quantity": 10, "unit_price": 200},
                    {"ticker": "TSLA", "quantity": 5, "unit_price": 100},
                ],
                "idempotency_key": "e2e-shared-key",
            },
        )
        inv_elapsed = round(time.perf_counter() - t0, 2)
        assert inv_resp.status_code == 200, inv_resp.text
        inv = inv_resp.json()
        inv_id = inv["investigation_id"]
        print(f"E2E_INVESTIGATION_TIME_S: {inv_elapsed}")
        print(f"E2E_OUTCOME: {inv['outcome']}")
        print(f"E2E_SEVERITY_SOURCE: {inv['severity_source']}")
        print(f"E2E_FALLBACK_USED: {inv['fallback_used']}")
        print(f"E2E_DROP_FRACTION: {inv['drop_fraction']}")
        print(f"E2E_EXPECTED_LOSS: {inv['expected_loss']}")
        print(f"E2E_EVIDENCE_COUNT: {len(inv['evidence_provenance'])}")
        print(f"RSS_AFTER_FULL_INVESTIGATION_MB: {get_rss_mb()}")

        # Cross-tenant IDOR check + idempotency key scoping check.
        assert client1.get(f"/investigations/{inv_id}", headers=o_hdr).status_code == 403
        assert client1.post(
            f"/investigations/{inv_id}/approvals",
            headers=a_hdr,
            json={"decision": "approve", "reason": "self", "idempotency_key": "k-self"},
        ).status_code == 403

        # Approver approves (human decision appended to Postgres approval_actions + audit_events).
        appr = client1.post(
            f"/investigations/{inv_id}/approvals",
            headers=ap_hdr,
            json={"decision": "approve", "reason": "E2E verified filing & math.", "idempotency_key": "k-appr-1"},
        )
        assert appr.status_code == 200, appr.text
        assert appr.json()["resulting_outcome"] == "APPROVED"

        # Sign an external checkpoint over the Postgres audit chain.
        cp = app1.state.investigation_service.create_signed_checkpoint()
        assert cp is not None
        print(f"CHECKPOINT_SIGNED: seq={cp.sequence} key_id={cp.key_id}")

        # --- Simulate full server restart (close pool & drop app1 objects) ---
        close_pool()
        del client1, app1, auth1

        # --- Phase B: Server instance #2 (fresh process state reading purely from Postgres!) ---
        app2 = create_app(settings=settings)
        client2 = TestClient(app2)

        a_tok2, _ = login(client2, "analyst1", "AnalystPassword!1")
        a_hdr2 = {"Authorization": f"Bearer {a_tok2}"}
        ad_tok2, _ = login(client2, "admin1", "AdminPassword!1")
        ad_hdr2 = {"Authorization": f"Bearer {ad_tok2}"}

        persisted = client2.get(f"/investigations/{inv_id}", headers=a_hdr2)
        assert persisted.status_code == 200, persisted.text
        pdata = persisted.json()
        assert pdata["outcome"] == "APPROVED"
        assert pdata["machine_outcome"] == inv["outcome"]
        assert len(pdata["approvals"]) == 1
        print("RESTART_PERSISTENCE_OK: investigation + approvals + machine_outcome preserved")

        replay_r = client2.post(
            f"/investigations/{inv_id}/replay",
            headers=a_hdr2,
            json={"mode": "exact"},
        )
        assert replay_r.status_code == 200, replay_r.text
        rdata = replay_r.json()
        print(f"REPLAY_EXACT_MATCH: {rdata['exact_match']} diffs={rdata['diffs']}")
        assert rdata["exact_match"] is True

        audit_v = client2.get("/audit/verify", headers=a_hdr2)
        assert audit_v.status_code == 200, audit_v.text
        vdata = audit_v.json()
        print(f"AUDIT_VERIFY: valid={vdata['valid']} count={vdata['record_count']} cp_verified={vdata['checkpoint_verified']}")
        assert vdata["valid"] is True
        assert vdata["checkpoint_verified"] is True

        admin_events = client2.get("/audit/events?limit=20", headers=ad_hdr2)
        assert admin_events.status_code == 200
        print(f"ADMIN_AUDIT_EVENTS_COUNT: {admin_events.json()['count']}")

        # Concurrent lightweight request benchmark (4 threads x 3 calls).
        def _hit(_i: int) -> int:
            return client2.get("/health").status_code

        t_conc = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            codes = list(ex.map(_hit, range(12)))
        conc_ms = round((time.perf_counter() - t_conc) * 1000, 1)
        assert all(c == 200 for c in codes)
        print(f"CONCURRENT_HEALTH_12_REQS_MS: {conc_ms} RSS_MB: {get_rss_mb()}")

        # Verify Postgres tables row counts.
        with psycopg.connect(e2e_url) as conn:
            with conn.cursor() as cur:
                for tbl in ("market_events", "investigations", "evidence_sets", "model_assessments", "calculation_runs", "approval_actions", "replay_runs", "workflow_checkpoints", "audit_events", "audit_checkpoints", "users"):
                    cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tbl)))
                    print(f"TABLE_COUNT {tbl}: {cur.fetchone()[0]}")

        close_pool()
    finally:
        close_pool()
        os.environ["DATABASE_URL"] = base_url
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(e2e_db)))
        admin.close()
        print("E2E_TEMP_DB_DROPPED_CLEANLY")


if __name__ == "__main__":
    main()
