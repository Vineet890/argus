"""Agent-run tracing: span parentage, redaction, scoping, costs, determinism."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from packages.core import tracing
from packages.core.contracts import Actor, Role
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, Position
from packages.core.severity import SeverityJudgment
from packages.core.service import InvestigationService


def _service() -> InvestigationService:
    return InvestigationService()


def _actor(role: Role = Role.ANALYST, actor_id: str = "u1") -> Actor:
    return Actor(actor_id=actor_id, actor_type="user", role=role)


def _event(headline: str = "Apple faces new supply chain sanctions", key: str = "k") -> MarketEvent:
    return MarketEvent(
        headline=headline,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        asset_class="Equities",
        sentiment_score=-0.5,
        source_id="test",
        idempotency_key=key,
    )


def _portfolio() -> Portfolio:
    return Portfolio(
        name="Test Book",
        positions=[Position(ticker="AAPL", quantity=10, unit_price=200)],
    )


def _judgment() -> SeverityJudgment:
    return SeverityJudgment(drop_fraction=0.05, reason="test", source="test:fixed")


def _run(service: InvestigationService, actor: Actor, key: str):
    return service.run_and_store_investigation(
        actor,
        _event(key=key),
        _portfolio(),
        judgment=_judgment(),
        evidence=[{"id": 1, "source_id": "s1", "title": "T", "section": "A", "content": "c"}],
    )


def test_span_parentage_and_cost_aggregation() -> None:
    service = _service()
    actor = _actor()
    rec = _run(service, actor, "k1")
    result = service.get_trace(actor, rec["investigation_id"])
    spans = result["spans"]
    assert spans, "expected spans"
    by_id = {s["span_id"]: s for s in spans}
    for span in spans:
        if span["parent_span_id"] is not None:
            assert span["parent_span_id"] in by_id
    names = [s["name"] for s in spans]
    assert "scout" in names and "quant" in names and "critic" in names
    assert result["trace"]["total_cost_usd"] >= 0


def test_trace_viewer_scoping() -> None:
    service = _service()
    owner = _actor(Role.ANALYST, "owner")
    other = _actor(Role.VIEWER, "other")
    rec = _run(service, owner, "k2")
    with pytest.raises(PermissionError):
        service.get_trace(other, rec["investigation_id"])
    assert service.get_trace(owner, rec["investigation_id"])["trace"]


def test_cost_summary_no_cross_owner_leak() -> None:
    service = _service()
    _run(service, _actor(Role.ANALYST, "alice"), "ka")
    _run(service, _actor(Role.ANALYST, "bob"), "kb")
    viewer_a = _actor(Role.VIEWER, "alice")
    summary_a = service.get_cost_summary(viewer_a)
    assert summary_a["investigation_count"] == 1
    admin = _actor(Role.ADMIN, "root")
    assert service.get_cost_summary(admin)["investigation_count"] == 2


def test_secret_redaction_in_span_attributes() -> None:
    collector = tracing.TraceCollector()
    collector.gateway_event(
        name="llm.provider_skipped",
        fields={
            "provider": "groq",
            "reason": "missing GROQ_API_KEY",
            "api_key": "sk-secretvalue123",
            "nested": {"authorization": "Bearer abc.def", "ok": "fine"},
        },
    )
    attrs = collector.spans[-1]["attributes"]
    assert "api_key" not in attrs
    assert "authorization" not in attrs["nested"]
    assert attrs["nested"]["ok"] == "fine"


def test_tracing_fail_open() -> None:
    """A trace-persistence failure must be swallowed, never raised."""
    service = _service()
    actor = _actor()
    rec = _run(service, actor, "k3")
    trace, spans = tracing.TraceCollector().to_payload()

    class BrokenStore:
        def save_trace(self, *_a, **_k):
            raise RuntimeError("store down")

    service.store = BrokenStore()  # type: ignore[assignment]
    # Must not raise.
    service._persist_trace(actor, rec["investigation_id"], (trace, spans))
    service.store = None  # type: ignore[assignment]
    # Investigation outcome is unaffected.
    assert service.get_investigation(actor, rec["investigation_id"])[
        "investigation_id"
    ] == rec["investigation_id"]


def test_tracing_fail_open_attribute_error() -> None:
    """AttributeError from tracing code (e.g., typo) must also be swallowed."""
    service = _service()
    actor = _actor()
    rec = _run(service, actor, "k4")
    trace, spans = tracing.TraceCollector().to_payload()

    class BrokenStore:
        def save_trace(self, *_a, **_k):
            raise AttributeError("typo in tracing code")

    service.store = BrokenStore()  # type: ignore[assignment]
    service._persist_trace(actor, rec["investigation_id"], (trace, spans))
    service.store = None  # type: ignore[assignment]
    assert service.get_investigation(actor, rec["investigation_id"])[
        "investigation_id"
    ] == rec["investigation_id"]


def test_cassette_span_sequence_deterministic() -> None:
    service = _service()
    actor = _actor()
    sigs = []
    for i in range(2):
        rec = _run(service, actor, f"kd{i}")
        result = service.get_trace(actor, rec["investigation_id"])
        sigs.append(
            [
                (
                    s["name"],
                    s["kind"],
                    s["status"],
                    s["provider"],
                    s["model"],
                    s["trigger"],
                )
                for s in result["spans"]
            ]
        )
    assert sigs[0] == sigs[1]
