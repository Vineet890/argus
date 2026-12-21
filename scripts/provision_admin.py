"""First-run administrator provisioning.

Provisioning is an administrative operation, so it prefers MIGRATION_DATABASE_URL
and falls back to DATABASE_URL for local development. The password is read
interactively and is never printed, logged, or stored in plaintext.
"""

import getpass
import os
import uuid

import psycopg
from dotenv import load_dotenv

from packages.core.auth import hash_password

load_dotenv()


def main() -> None:
    url = os.getenv("MIGRATION_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("Set MIGRATION_DATABASE_URL or DATABASE_URL in .env")

    username = input("Admin username: ").strip()
    if not username:
        raise SystemExit("Username is required.")

    password = getpass.getpass("Admin password: ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match.")
    if len(password) < 12:
        raise SystemExit("Use at least 12 characters.")

    password_hash = hash_password(password, require_argon2=True)

    conn = psycopg.connect(url)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM users WHERE username = %s", (username,))
                if cur.fetchone():
                    print(f"User '{username}' already exists. No changes made.")
                    return
                cur.execute(
                    """
                    INSERT INTO users (id, username, password_hash, role, tenant_id, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (str(uuid.uuid4()), username, password_hash, "admin", "default", True),
                )
        print(f"Created admin '{username}' in tenant 'default'.")
    finally:
        conn.close()

if __name__ == "__main__":
    main()