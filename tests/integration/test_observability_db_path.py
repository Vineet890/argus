"""DB-path observability test: metrics endpoint + structured logs/traces.

Drives an investigation (scout/quant/critic graph) and an approval through
the real API, then asserts:
- /metrics exposes http_requests_total, the DB pool gauge, and Redis
  cache counters
- captured log output contains JSON lines with trace_id/span_id
- OTel console export (dev default) emits node spans with stage/token
  attributes for scout/quant/critic
"""

from __future__ import annotations

import json
import logging
import uuid

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from packages.core.contracts import Role
from packages.core.config import Settings
from packages.db.connection import pooled_connection
from services.api.main import create_app

pytestmark = pytest.mark.integration

TENANT = f"obs-{uuid.uuid4().hex[:8]}"


def _client() -> tuple[TestClient, dict[str, str]]:
    settings = Settings(
        env="development",
        rate_limit_per_min=1000,
        rate_limit_rpm=1000,
        rate_limit_window_seconds=86400,
    )
    app = create_app(settings=settings)
    auth = app.state.auth_service
    suffix = uuid.uuid4().hex[:8]
    tokens: dict[str, str] = {}
    for name, role in (("obs_an", Role.ANALYST), ("obs_ap", Role.APPROVER)):
        try:
            auth.create_user(
                username=f"{name}_{suffix}", password="ObsPass!234",
                role=role, tenant_id=TENANT,
            )
        except ValueError:
            pass
    client = TestClient(app)
    for name in ("obs_an", "obs_ap"):
        client.cookies.clear()
        resp = client.post(
            "/auth/login",
            json={"username": f"{name}_{suffix}", "password": "ObsPass!234"},
        )
        assert resp.status_code == 200, resp.text
        tokens[name] = resp.json()["access_token"]
    return client, tokens


def _seed_investigation(owner_id: str) -> str:
    inv = f"inv-{uuid.uuid4().hex[:10]}"
    mev = f"mev-{uuid.uuid4().hex[:8]}"
    state = {
        "investigation_id": inv, "event_id": mev, "owner_id": owner_id,
        "tenant_id": TENANT, "status": "OPEN", "outcome": "ABSTAIN",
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


class _RecordCapture(logging.Handler):
    """Captures formatter output at emit time (contextvars still live)."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.lines.append(self.format(record))
        except Exception:  # noqa: BLE001
            pass


def test_observability_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    from opentelemetry import trace as _otel_trace
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from packages.core import otel as _otel
    from packages.core import structured_logging as sl

    monkeypatch.setenv("VERIDICT_LOG_FORMAT", "json")
    _otel.setup_tracing("development")  # ensure real provider before attach

    # Attach an in-memory exporter to the already-configured provider so
    # span names/attributes are assertable regardless of stdout capture.
    span_exporter = InMemorySpanExporter()
    provider = _otel_trace.get_tracer_provider()
    provider.add_span_processor(SimpleSpanProcessor(span_exporter))

    capture = _RecordCapture()
    capture.setFormatter(sl.StructuredJsonFormatter())
    llm_logger = logging.getLogger("veridict.llm")
    llm_logger.addHandler(capture)
    try:
        _run_observability_flow(capture, span_exporter)
    finally:
        llm_logger.removeHandler(capture)


def _run_observability_flow(capture, span_exporter) -> None:
    client, tokens = _client()
    h_an = {"Authorization": f"Bearer {tokens['obs_an']}"}
    h_ap = {"Authorization": f"Bearer {tokens['obs_ap']}"}

    # Investigation through the API -> scout/quant/critic graph + LLM logs.
    resp = client.post(
        "/investigations",
        headers=h_an,
        json={"headline": "Observability probe: tariff shock hits semis",
              "asset_class": "Equities",
              "idempotency_key": f"obs-{uuid.uuid4().hex[:8]}"},
    )
    assert resp.status_code == 200, resp.text[:500]

    # Warm the Redis unread cache so hits/misses counters move.
    for _ in range(3):
        assert client.get("/events/unread-count", headers=h_an).status_code == 200

    inv = _seed_investigation("obs-owner")
    resp = client.post(
        f"/investigations/{inv}/approvals",
        headers=h_ap,
        json={"decision": "approve", "reason": "observability check",
              "idempotency_key": f"{inv}-k1"},
    )
    assert resp.status_code == 200, resp.text

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    body = metrics.text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body
    assert "db_pool_active_connections" in body
    assert "redis_cache_hits_total" in body or "redis_cache_misses_total" in body

    # Structured JSON log lines carry trace/span/actor fields (formatted
    # at emit time while the request context was still active).
    lines = [json.loads(line) for line in capture.lines]
    assert lines, "expected structured log records from veridict.llm"
    assert all("trace_id" in ln and "span_id" in ln for ln in lines)
    assert any(ln.get("trace_id") for ln in lines), (
        "expected at least one request-scoped log line with a trace_id"
    )
    assert any(ln.get("actor_id") for ln in lines), (
        "expected actor_id injected on service-scoped log lines"
    )

    # OTel spans: scout/quant/critic stage spans with token/latency attrs.
    spans = span_exporter.get_finished_spans()
    by_name = {}
    for s in spans:
        by_name.setdefault(s.name, []).append(s)
    for stage in ("veridict.node.scout", "veridict.node.quant",
                  "veridict.node.critic"):
        assert stage in by_name, f"missing OTel span {stage}"
        attrs = by_name[stage][0].attributes
        assert "latency_ms" in attrs
        assert "stage" in attrs
    # token attributes are populated when the node ran an LLM call
    quant_attrs = by_name["veridict.node.quant"][0].attributes
    assert ("prompt_tokens" in quant_attrs
            or "completion_tokens" in quant_attrs
            or "model_name" in quant_attrs)
