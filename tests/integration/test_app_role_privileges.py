"""App-role privilege integration tests — the blind spot that hid 0007.

Connects as veridict_app (the runtime role), NOT the privileged migration role,
and asserts the surfaces the UI depends on do not raise InsufficientPrivilege.
Also asserts WORM writes still fail (least-privilege both directions).
"""

from __future__ import annotations

import os

import psycopg
import pytest
from dotenv import load_dotenv

load_dotenv()

pytestmark = pytest.mark.integration

APP_DSN = os.environ.get(
    "DATABASE_URL", "postgresql://veridict_runtime:veridict_runtime@localhost:5432/veridict"
)


def _app_conn():
    return psycopg.connect(APP_DSN)


def test_app_role_reads_cost_summary_source_table() -> None:
    with _app_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM traces")
            assert cur.fetchone() is not None
            cur.execute("SELECT count(*) FROM spans")
            assert cur.fetchone() is not None


def test_app_role_investigations_list_path() -> None:
    with _app_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT investigation_id FROM investigations LIMIT 1"
            )
            cur.fetchone()  # may be empty; privilege is what matters


def test_app_role_worm_write_still_forbidden() -> None:
    with _app_conn() as conn:
        with conn.cursor() as cur:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute("DELETE FROM traces WHERE false")
            conn.rollback()


def test_app_role_cannot_update_traces() -> None:
    with _app_conn() as conn:
        with conn.cursor() as cur:
            with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.RaiseException)):
                cur.execute("UPDATE traces SET status = status WHERE false")
            conn.rollback()
