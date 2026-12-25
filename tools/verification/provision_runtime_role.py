"""Provision non-superuser veridict_runtime login role and update .env safely without printing secrets."""
from __future__ import annotations

import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse, urlunparse

REPO = Path(r"C:\Users\Vineet Kumar\veridict")
sys.path.insert(0, str(REPO))

import psycopg
from psycopg import sql
from dotenv import load_dotenv

env_path = REPO / ".env"
load_dotenv(env_path)

from packages.db.migrate import migrate

# 1. Read existing .env lines without printing any values.
lines = env_path.read_text(encoding="utf-8").splitlines()
env_map: dict[str, str] = {}
for line in lines:
    if line.strip() and not line.strip().startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        env_map[k.strip()] = v.strip()

mig_url = env_map.get("MIGRATION_DATABASE_URL") or env_map["DATABASE_URL"]
parsed = urlparse(mig_url)

# 2. Apply migrations (including 0004_sessions.sql) using admin/migration role.
import os
os.environ["MIGRATION_DATABASE_URL"] = mig_url
applied = migrate()
print("MIGRATIONS_APPLIED:", applied)

# 3. Create/rotate veridict_runtime with a CSPRNG password (never printed!).
runtime_user = "veridict_runtime"
runtime_pw = secrets.token_urlsafe(32)

with psycopg.connect(mig_url, autocommit=True) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (runtime_user,))
        exists = cur.fetchone() is not None
        if exists:
            cur.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(runtime_user), sql.Literal(runtime_pw))
            )
            print("ROLE_UPDATED: veridict_runtime")
        else:
            cur.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(runtime_user), sql.Literal(runtime_pw))
            )
            print("ROLE_CREATED: veridict_runtime")
        cur.execute(
            sql.SQL("GRANT veridict_app TO {}").format(sql.Identifier(runtime_user))
        )
        # Explicitly revoke CREATE on public schema from runtime/PUBLIC if needed.
        cur.execute(
            sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(
                sql.Identifier(runtime_user)
            )
        )

# 4. Build runtime DATABASE_URL pointing to 127.0.0.1 and write back to .env safely.
host = parsed.hostname or "127.0.0.1"
port = parsed.port or 5432
dbname = parsed.path or "/veridict"
runtime_netloc = f"{runtime_user}:{runtime_pw}@{host}:{port}"
runtime_url = urlunparse(parsed._replace(netloc=runtime_netloc))

new_lines: list[str] = []
saw_db = False
saw_mig = False
for line in lines:
    stripped = line.strip()
    if stripped.startswith("DATABASE_URL="):
        new_lines.append(f"DATABASE_URL={runtime_url}")
        saw_db = True
    elif stripped.startswith("MIGRATION_DATABASE_URL="):
        new_lines.append(f"MIGRATION_DATABASE_URL={mig_url}")
        saw_mig = True
    else:
        new_lines.append(line)
if not saw_db:
    new_lines.append(f"DATABASE_URL={runtime_url}")
if not saw_mig:
    new_lines.append(f"MIGRATION_DATABASE_URL={mig_url}")

env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
print("ENV_UPDATED_SAFELY: keys=DATABASE_URL(runtime),MIGRATION_DATABASE_URL(admin)")

# 5. Independently verify actual runtime permissions using the new veridict_runtime URL!
with psycopg.connect(runtime_url) as rconn:
    with rconn.cursor() as cur:
        cur.execute("SELECT session_user, current_user")
        print("RUNTIME_IDENTITY:", cur.fetchone())
        cur.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )
        print("RUNTIME_PRIV_FLAGS:", cur.fetchone())
        cur.execute("SELECT count(*) FROM documents")
        d = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM chunks")
        c = cur.fetchone()[0]
        print(f"RUNTIME_READ_OK: docs={d} chunks={c}")

        checks = [
            ("CREATE_ROLE", "CREATE ROLE argus_evil NOLOGIN"),
            ("CREATE_TABLE", "CREATE TABLE argus_evil_tbl (id INT)"),
            ("ALTER_SCHEMA", "ALTER TABLE documents ADD COLUMN argus_evil_col TEXT"),
            ("DELETE_AUDIT", "DELETE FROM audit_events WHERE sequence_number = -1"),
            ("UPDATE_AUDIT", "UPDATE audit_events SET actor_id = 'x' WHERE sequence_number = -1"),
            ("DELETE_INV", "DELETE FROM investigations WHERE investigation_id = 'none'"),
            ("TRUNCATE_AUDIT", "TRUNCATE TABLE audit_events"),
        ]
        for label, stmt in checks:
            cur.execute("SAVEPOINT sp_chk")
            try:
                cur.execute(stmt)
                print(f"FAIL_{label}_ALLOWED")
            except Exception as exc:
                print(f"BLOCKED_{label}: {type(exc).__name__}")
                cur.execute("ROLLBACK TO SAVEPOINT sp_chk")
        rconn.rollback()
