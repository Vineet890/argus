"""Idempotent SQL migration runner resolved relative to the repository root."""

from __future__ import annotations

import os

import psycopg
from dotenv import load_dotenv

from packages.core.config import MIGRATIONS_DIR

load_dotenv()


def migrate() -> list[str]:
    # Prefer dedicated migration/admin credentials when separated from runtime DATABASE_URL.
    url = os.getenv("MIGRATION_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL or DATABASE_URL is missing. Add it to your .env file."
        )

    applied: list[str] = []
    # Connect without register_vector so 0001 can create the extension on a clean DB.
    conn = psycopg.connect(url, connect_timeout=5)

    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version    TEXT PRIMARY KEY,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                    """
                )
                cur.execute("SELECT version FROM schema_migrations")
                done = {row[0] for row in cur.fetchall()}

                for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                    version = path.stem
                    if version in done:
                        continue
                    cur.execute(path.read_text(encoding="utf-8"))
                    cur.execute(
                        "INSERT INTO schema_migrations (version) VALUES (%s)",
                        (version,),
                    )
                    applied.append(version)
    finally:
        conn.close()
    return applied


if __name__ == "__main__":
    print("Applied migrations:", migrate())
