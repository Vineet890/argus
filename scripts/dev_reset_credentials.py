"""Idempotent dev credential reset — never commits secrets.

Reads the dev password from VERIDICT_DEV_PASSWORD (env only), hashes it with
the app's own hasher, and updates the seeded dev actors. Safe to re-run.

Usage: VERIDICT_DEV_PASSWORD=... uv run python scripts/dev_reset_credentials.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg

from packages.core.auth import hash_password

ACTORS = ("vineet", "Vineet", "ria", "smoke_analyst", "smoke_appr")


def main() -> None:
    pw = os.environ.get("VERIDICT_DEV_PASSWORD")
    if not pw:
        sys.exit("Set VERIDICT_DEV_PASSWORD (env only — never commit it).")
    url = os.environ.get(
        "DATABASE_URL", "postgresql://veridict_admin:veridict@localhost:5432/veridict"
    )
    h = hash_password(pw)
    with psycopg.connect(url) as conn:
        cur = conn.execute(
            "UPDATE users SET password_hash = %s WHERE username = ANY(%s)",
            (h, list(ACTORS)),
        )
        conn.commit()
        print(f"reset {cur.rowcount} actor(s)")


if __name__ == "__main__":
    main()
