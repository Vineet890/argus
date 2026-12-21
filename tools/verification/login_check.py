"""Verify a user exists and their password hash is valid Argon2id."""

import getpass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from argon2 import PasswordHasher
from packages.db.connection import get_connection

ph = PasswordHasher()


def main() -> None:
    username = input("username: ").strip()
    password = getpass.getpass("password: ")

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT username, role, password_hash FROM users WHERE username = %s",
                (username,),
            )
            row = cur.fetchone()
    finally:
        conn.close()

    if row is None:
        print(f"✗ User '{username}' not found.")
        return

    user, role, stored_hash = row
    print(f"  Found: {user} ({role})")
    print(f"  Hash prefix: {stored_hash[:30]}...")

    if not stored_hash.startswith("$argon2id$"):
        print("  ⚠ Hash is NOT Argon2id — login will fail.")
        return

    try:
        ph.verify(stored_hash, password)
        print("  ✓ Password is correct. You can log in at http://127.0.0.1:5173")
    except Exception as e:
        print(f"  ✗ Password does not match: {type(e).__name__}")


if __name__ == "__main__":
    main()