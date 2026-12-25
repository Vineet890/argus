"""DB-path approval emit test — the shipped path, not the fallback.

Drives InvestigationService.record_approval with a real PostgresControlPlaneStore
(self.store is not None) and asserts a notification_events row with
event_type='approval' exists. Unit tests on the in-memory fallback proved
nothing about this path — approval emits were silently absent on the DB path
until the emit was moved after the store early-return.
"""

from __future__ import annotations

import json
import uuid

import pytest
from psycopg.types.json import Jsonb

from packages.core.contracts import Actor, Role
from packages.core.service import InvestigationService
from packages.db import notifications as notif
from packages.db.connection import pooled_connection

pytestmark = pytest.mark.integration

TENANT = f"ap-{uuid.uuid4().hex[:8]}"


def _actor(role=Role.VIEWER, actor_id="u1", tenant=TENANT) -> Actor:
    return Actor(actor_id=actor_id, username="u", role=role,
                 tenant_id=tenant, actor_type="user")


def _seed_pending_investigation(owner_id: str) -> str:
    inv = f"inv-{uuid.uuid4().hex[:10]}"
    mev = f"mev-{uuid.uuid4().hex[:8]}"
    state = {
        "investigation_id": inv,
        "event_id": mev,
        "owner_id": owner_id,
        "tenant_id": TENANT,
        "status": "OPEN",
        "outcome": "ABSTAIN",
        "policy_config": None,
    }
    with pooled_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO market_events (event_id, source_id, idempotency_key,"
            " headline, asset_class, sentiment_score, source_type, event_time,"
            " raw_content_hash, normalized_content_hash)"
            " VALUES (%s,'test',%s,'h','equity',0,'manual',now(),'h','h')",
            (mev, f"idem-{mev}"))
        cur.execute(
            "INSERT INTO investigations (investigation_id, event_id,"
            " idempotency_key, owner_id, tenant_id, status, outcome,"
            " graph_version, policy_version, state_json)"
            " VALUES (%s,%s,%s,%s,%s,'OPEN','ABSTAIN','g1','p1',%s)",
            (inv, mev, f"inv-idem-{inv}", owner_id, TENANT, Jsonb(state)))
        conn.commit()
    return inv


def _approval_events(inv: str) -> list[dict]:
    with pooled_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT event_id, actor_id, data FROM notification_events"
            " WHERE tenant_id=%s AND event_type='approval'"
            " AND data->>'investigation_id'=%s",
            (TENANT, inv))
        return [
            {"event_id": r[0], "actor_id": r[1],
             "data": r[2] if isinstance(r[2], dict) else json.loads(r[2])}
            for r in cur.fetchall()
        ]


def test_approval_emits_on_store_backed_path() -> None:
    owner = _actor(Role.ANALYST, "owner-ap1")
    approver = _actor(Role.APPROVER, "appr1")
    inv = _seed_pending_investigation(owner.actor_id)
    svc = InvestigationService.from_postgres()

    svc.record_approval(
        approver, inv, decision="approve", reason="db-path emit check",
        idempotency_key=f"{inv}-k1")

    events = _approval_events(inv)
    assert len(events) == 1, "exactly one approval event on DB path"
    ev = events[0]
    assert ev["data"]["investigation_id"] == inv
    assert ev["data"]["decision"] == "approve"

    # owner-scoped visibility: owner sees, stranger doesn't, admin does
    stranger = _actor(actor_id="stranger-ap")
    admin = _actor(Role.ADMIN, "admin-ap")
    owner_items = {i["event_id"] for i in notif.list_notifications(owner)}
    stranger_items = {i["event_id"] for i in notif.list_notifications(stranger)}
    admin_items = {i["event_id"] for i in notif.list_notifications(admin)}
    assert str(ev["event_id"]) in {str(x) for x in owner_items}
    assert str(ev["event_id"]) not in {str(x) for x in stranger_items}
    assert str(ev["event_id"]) in {str(x) for x in admin_items}


def test_approval_emit_dedupe_on_retry() -> None:
    owner = _actor(Role.ANALYST, "owner-ap2")
    approver = _actor(Role.APPROVER, "appr2")
    inv = _seed_pending_investigation(owner.actor_id)
    svc = InvestigationService.from_postgres()

    svc.record_approval(
        approver, inv, decision="approve", reason="first",
        idempotency_key=f"{inv}-k1")
    # Same idempotency key returns the stored action before reaching emit.
    svc.record_approval(
        approver, inv, decision="approve", reason="retry",
        idempotency_key=f"{inv}-k1")
    # Different key, same decision: dedupe_key collides -> still one row.
    try:
        svc.record_approval(
            approver, inv, decision="approve", reason="second",
            idempotency_key=f"{inv}-k2")
    except (ValueError, KeyError, PermissionError, RuntimeError):
        pass  # outcome may already be APPROVED; emit dedupe is what matters

    assert len(_approval_events(inv)) == 1
