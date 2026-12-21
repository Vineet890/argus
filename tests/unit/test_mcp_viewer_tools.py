"""Unit tests for scoped read-only MCP viewer tools."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from packages.core.contracts import Actor, Role, WorkflowOutcome
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, Position
from packages.core.severity import SeverityJudgment
from packages.core.service import InvestigationService
from packages.core.tools import (
    GetInvestigationArgs,
    ListOpenInvestigationsArgs,
    ToolAccessDenied,
    VerifyAuditChainArgs,
)
from services.mcp.server import handle_rpc_request


def _analyst(tenant: str = "default", actor_id: str = "analyst-1") -> Actor:
    return Actor(
        actor_id=actor_id,
        actor_type="mcp_client",
        role=Role.ANALYST,
        tenant_id=tenant,
    )


def _viewer(tenant: str = "default", actor_id: str = "viewer-1") -> Actor:
    return Actor(
        actor_id=actor_id,
        actor_type="mcp_client",
        role=Role.VIEWER,
        tenant_id=tenant,
    )


def _event(headline: str, key: str) -> MarketEvent:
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


def _judgment(drop: float | None) -> SeverityJudgment:
    return SeverityJudgment(
        drop_fraction=drop, reason="test", source="test:fixed"
    )


def _service_with_investigations(
    actor_id: str = "owner-1",
) -> tuple[InvestigationService, dict[str, str]]:
    svc = InvestigationService()
    analyst = _analyst(actor_id=actor_id)
    evidence = [
        {
            "id": 1,
            "source_id": "s1",
            "title": "T",
            "section": "A",
            "content": "c",
        }
    ]
    open_rec = svc.run_and_store_investigation(
        analyst,
        _event("Open risk event", "k-open"),
        _portfolio(),
        judgment=_judgment(0.10),
        evidence=evidence,
    )
    svc._investigations[open_rec["investigation_id"]]["status"] = (
        "PENDING_APPROVAL"
    )

    abstain_rec = svc.run_and_store_investigation(
        analyst,
        _event("Ambiguous event", "k-abstain"),
        _portfolio(),
        judgment=_judgment(None),
        evidence=[],
    )
    svc._investigations[abstain_rec["investigation_id"]]["status"] = (
        "MORE_EVIDENCE_REQUESTED"
    )

    closed_rec = svc.run_and_store_investigation(
        analyst,
        _event("Closed event", "k-closed"),
        _portfolio(),
        judgment=_judgment(0.20),
        evidence=evidence,
    )
    stored = svc._investigations[closed_rec["investigation_id"]]
    stored["status"] = "APPROVED"
    stored["outcome"] = WorkflowOutcome.APPROVED.value

    return svc, {
        "open": open_rec["investigation_id"],
        "abstain": abstain_rec["investigation_id"],
        "closed": closed_rec["investigation_id"],
    }


def test_list_open_investigations_returns_only_open_statuses():
    svc, ids = _service_with_investigations()
    registry = svc.build_tool_registry()
    actor = _analyst(actor_id="mcp-local-viewer")

    result = registry.call(
        "list_open_investigations",
        {"status_filter": "OPEN", "limit": 50},
        actor,
        scope_id="test-list-open",
    )
    returned = {i["investigation_id"] for i in result["investigations"]}
    assert returned == {ids["open"], ids["abstain"]}
    assert ids["closed"] not in returned
    assert result["count"] == 2
    # Summary fields only — no evidence/approvals payload.
    assert all("evidence" not in i for i in result["investigations"])


def test_list_open_investigations_specific_status_filter():
    svc, ids = _service_with_investigations()
    registry = svc.build_tool_registry()
    actor = _analyst(actor_id="mcp-local-viewer")

    result = registry.call(
        "list_open_investigations",
        {"status_filter": "MORE_EVIDENCE_REQUESTED", "limit": 50},
        actor,
        scope_id="test-list-filtered",
    )
    returned = {i["investigation_id"] for i in result["investigations"]}
    assert returned == {ids["abstain"]}


def test_list_open_investigations_viewer_owner_scoping():
    svc, ids = _service_with_investigations()
    registry = svc.build_tool_registry()
    # A viewer who did not create the records sees none of them.
    viewer = _viewer(actor_id="someone-else")
    result = registry.call(
        "list_open_investigations", {}, viewer, scope_id="test-viewer-scope"
    )
    assert result["count"] == 0


def test_get_investigation_by_id_tenant_and_owner_scoping():
    svc, ids = _service_with_investigations()
    registry = svc.build_tool_registry()
    owner = _analyst(actor_id="owner-1")
    other_tenant = _viewer(tenant="tenant-b", actor_id="viewer-b")
    own_viewer = _viewer(actor_id="owner-1")

    # Owner-analyst can read.
    got = registry.call(
        "get_investigation_by_id",
        {"investigation_id": ids["open"]},
        owner,
        scope_id="test-get-owner",
    )
    assert got["investigation_id"] == ids["open"]

    # Cross-tenant viewer is denied.
    with pytest.raises((PermissionError, KeyError)):
        registry.call(
            "get_investigation_by_id",
            {"investigation_id": ids["open"]},
            other_tenant,
            scope_id="test-get-xtenant",
        )

    # Viewer with same actor_id but VIEWER role can read own record.
    got2 = registry.call(
        "get_investigation_by_id",
        {"investigation_id": ids["open"]},
        own_viewer,
        scope_id="test-get-own-viewer",
    )
    assert got2["investigation_id"] == ids["open"]


def test_verify_audit_chain_viewer_allowed():
    svc = InvestigationService()
    registry = svc.build_tool_registry()
    viewer = _viewer()
    result = registry.call(
        "verify_audit_chain", {}, viewer, scope_id="test-audit-viewer"
    )
    assert result["valid"] is True
    assert result["record_count"] >= 0


def test_viewer_cannot_call_write_tools():
    svc = InvestigationService()
    registry = svc.build_tool_registry()
    viewer = _viewer()
    names = {t["name"] for t in registry.list_tools(viewer)}
    assert "list_open_investigations" in names
    assert "get_investigation_by_id" in names
    assert "verify_audit_chain" in names
    assert "submit_event" not in names
    assert "replay_historical_decision" not in names

    with pytest.raises(ToolAccessDenied):
        registry.call(
            "submit_event", {"headline": "x"}, viewer, scope_id="test-denied"
        )


def test_mcp_json_rpc_roundtrip_for_viewer_tools():
    svc = InvestigationService()
    analyst = _analyst(actor_id="mcp-analyst")
    inv = svc.run_and_store_investigation(
        analyst,
        _event("MCP roundtrip", "k-mcp"),
        _portfolio(),
        judgment=_judgment(0.05),
        evidence=[],
    )
    svc._investigations[inv["investigation_id"]]["status"] = "PENDING_APPROVAL"
    registry = svc.build_tool_registry()
    actor = _analyst(actor_id="mcp-analyst")

    list_reply = handle_rpc_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "list_open_investigations", "arguments": {}},
        },
        registry=registry,
        actor=actor,
    )
    assert list_reply["result"]["isError"] is False
    payload = json.loads(list_reply["result"]["content"][0]["text"])
    assert payload["count"] == 1

    get_reply = handle_rpc_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "get_investigation_by_id",
                "arguments": {"investigation_id": inv["investigation_id"]},
            },
        },
        registry=registry,
        actor=actor,
    )
    assert get_reply["result"]["isError"] is False
    got = json.loads(get_reply["result"]["content"][0]["text"])
    assert got["investigation_id"] == inv["investigation_id"]

    audit_reply = handle_rpc_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "verify_audit_chain", "arguments": {}},
        },
        registry=registry,
        actor=_viewer(),
    )
    assert audit_reply["result"]["isError"] is False
    audit = json.loads(audit_reply["result"]["content"][0]["text"])
    assert audit["valid"] is True


def test_tool_input_schemas_are_strict():
    for model in (GetInvestigationArgs, VerifyAuditChainArgs, ListOpenInvestigationsArgs):
        assert model.model_config.get("extra") == "forbid"
    # Unknown keys rejected.
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ListOpenInvestigationsArgs.model_validate(
            {"status_filter": "OPEN", "limit": 5, "evil": True}
        )
    # Bad status rejected.
    with pytest.raises(ValidationError, match="literal_error"):
        ListOpenInvestigationsArgs.model_validate({"status_filter": "COMPLETED"})
