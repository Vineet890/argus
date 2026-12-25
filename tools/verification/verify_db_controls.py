"""Verify existing data intact, immutability triggers, and veridict_app least-privilege."""
import os
import sys
from uuid import uuid4
sys.path.insert(0, r"C:\Users\Vineet Kumar\veridict")
from dotenv import load_dotenv
import psycopg

load_dotenv(r"C:\Users\Vineet Kumar\veridict\.env")
url = os.environ["DATABASE_URL"]

with psycopg.connect(url) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM documents")
        print("DOCS_AFTER_MIG:", cur.fetchone()[0])
        cur.execute("SELECT count(*) FROM chunks")
        print("CHUNKS_AFTER_MIG:", cur.fetchone()[0])
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY 1")
        print("ALL_TABLES:", [r[0] for r in cur.fetchall()])
        cur.execute("SELECT version FROM schema_migrations ORDER BY 1")
        print("SCHEMA_MIGRATIONS:", [r[0] for r in cur.fetchall()])

        # Test trigger immutability inside a SAVEPOINT so nothing persists.
        ev_id = str(uuid4())
        cur.execute("SAVEPOINT sp_test")
        cur.execute(
            """
            INSERT INTO audit_events (
                sequence_number, event_id, occurred_at, actor_type, actor_id,
                event_type, schema_version, payload_json, payload_hash, previous_hash, event_hash
            ) VALUES (%s, %s, now(), 'system', 'test', 'test.evt', '2.0', '{}'::jsonb, 'h', 'p', 'e')
            """,
            (999999, ev_id),
        )
        try:
            cur.execute("SAVEPOINT sp_upd")
            cur.execute("UPDATE audit_events SET actor_id = 'hacked' WHERE sequence_number = 999999")
            print("FAIL: UPDATE audit_events succeeded!")
        except Exception as exc:
            print("TRIGGER_UPDATE_BLOCKED:", type(exc).__name__, str(exc).splitlines()[0])
            cur.execute("ROLLBACK TO SAVEPOINT sp_upd")

        try:
            cur.execute("SAVEPOINT sp_del")
            cur.execute("DELETE FROM audit_events WHERE sequence_number = 999999")
            print("FAIL: DELETE audit_events succeeded!")
        except Exception as exc:
            print("TRIGGER_DELETE_BLOCKED:", type(exc).__name__, str(exc).splitlines()[0])
            cur.execute("ROLLBACK TO SAVEPOINT sp_del")

        # Verify veridict_app role privileges strictly.
        cur.execute("SET LOCAL ROLE veridict_app")
        try:
            cur.execute("SAVEPOINT sp_role_del")
            cur.execute("DELETE FROM audit_events WHERE sequence_number = 999999")
            print("FAIL: veridict_app DELETE audit_events succeeded!")
        except Exception as exc:
            print("ROLE_DELETE_AUDIT_BLOCKED:", type(exc).__name__, str(exc).splitlines()[0])
            cur.execute("ROLLBACK TO SAVEPOINT sp_role_del")
        try:
            cur.execute("SAVEPOINT sp_role_del_inv")
            cur.execute("DELETE FROM investigations WHERE investigation_id = 'nope'")
            print("FAIL: veridict_app DELETE investigations succeeded!")
        except Exception as exc:
            print("ROLE_DELETE_INV_BLOCKED:", type(exc).__name__, str(exc).splitlines()[0])
            cur.execute("ROLLBACK TO SAVEPOINT sp_role_del_inv")
        cur.execute("RESET ROLE")
        cur.execute("ROLLBACK TO SAVEPOINT sp_test")
        print("CLEAN_ROLLBACK_OK")
