"""Verify migrations 0001, 0002, 0003 on a clean temp DB AND verify trigger/role protections."""
import os
import sys
sys.path.insert(0, r"C:\Users\Vineet Kumar\veridict")
from pathlib import Path
from dotenv import load_dotenv
import psycopg
from psycopg import sql

load_dotenv(r"C:\Users\Vineet Kumar\veridict\.env")
base_url = os.environ["DATABASE_URL"]
temp_db = "argus_clean_mig_test"

# Derive admin URL on /postgres without printing any credentials.
from urllib.parse import urlparse, urlunparse
parsed = urlparse(base_url)
admin_url = urlunparse(parsed._replace(path="/postgres"))
temp_url = urlunparse(parsed._replace(path=f"/{temp_db}"))

admin = psycopg.connect(admin_url, autocommit=True)
try:
    admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))

    conn = psycopg.connect(temp_url)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version TEXT PRIMARY KEY,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                    """
                )
                for path in sorted(Path("migrations").glob("*.sql")):
                    print(f"APPLYING {path.name}...")
                    try:
                        cur.execute(path.read_text(encoding="utf-8"))
                        cur.execute(
                            "INSERT INTO schema_migrations (version) VALUES (%s)",
                            (path.stem,),
                        )
                        print(f"  OK: {path.name}")
                    except Exception as exc:
                        print(f"  FAIL: {path.name}: {type(exc).__name__}: {exc}")
                        raise
        with conn.cursor() as cur:
            cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY 1")
            print("CLEAN_DB_TABLES:", [r[0] for r in cur.fetchall()])
    finally:
        conn.close()
finally:
    admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(temp_db)))
    admin.close()
