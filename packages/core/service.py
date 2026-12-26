"""Application service owning idempotency, RBAC, durable state, HITL approvals, and audit."""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from packages.core.agents import GRAPH_VERSION
from packages.core.audit import (
    AuditCheckpoint,
    AuditLog,
    AuditStore,
    AuditVerificationResult,
    PostgresAuditStore,
    sign_checkpoint,
)
from packages.core.auth import require_role, require_tenant_access
from packages.core.checkpointer import (
    InMemoryWorkflowCheckpointer,
    PostgresWorkflowCheckpointer,
)
from packages.core.config import DEMO_DISCLAIMER
from packages.core.contracts import (
    Actor,
    ApprovalAction,
    PolicyVersion,
    ReplayRun,
    Role,
    WorkflowOutcome,
    utc_now,
)
from packages.core.events import MarketEvent
from packages.core.investigation import RiskReport, run_investigation
from packages.core.jobs import JobManager
from packages.core.policy import DEFAULT_POLICY
from packages.core.portfolio import Portfolio
from packages.core.replay import exact_replay, re_evaluate
from packages.core.severity import SeverityJudgment
from packages.core import tracing
from packages.core.logging_utils import get_logger, log_event
from packages.core.tools import (
    GetDecisionSummaryArgs,
    GetInvestigationArgs,
    ListOpenInvestigationsArgs,
    ReplayDecisionArgs,
    SearchEvidenceArgs,
    SubmitEventArgs,
    ToolRegistry,
    ToolSpec,
    VerifyAuditChainArgs,
)


class InvestigationService:
    """Modular-monolith control-plane service (in-memory for tests, PostgreSQL for runtime)."""

    def __init__(
        self,
        *,
        store: Any | None = None,
        audit_log: AuditStore | AuditLog | None = None,
        checkpointer: InMemoryWorkflowCheckpointer | PostgresWorkflowCheckpointer | None = None,
        default_policy: PolicyVersion = DEFAULT_POLICY,
        signing_key_id: str | None = None,
        signing_secret: str | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.store = store
        self.audit_log: Any = audit_log or AuditLog()
        self.checkpointer: Any = checkpointer or InMemoryWorkflowCheckpointer()
        self._policies: dict[str, PolicyVersion] = {
            default_policy.version: default_policy
        }
        self._active_policy_version = default_policy.version
        self._events_by_key: dict[str, MarketEvent] = {}
        self._events_by_id: dict[str, MarketEvent] = {}
        self._investigations: dict[str, dict[str, Any]] = {}
        self._investigations_by_key: dict[str, str] = {}
        self._approvals_by_key: dict[str, ApprovalAction] = {}
        self._replays: dict[str, list[ReplayRun]] = {}
        self._notes: dict[str, list[dict[str, Any]]] = {}
        self._traces: dict[str, dict[str, Any]] = {}
        self._signing_key_id = signing_key_id or os.getenv("VERIDICT_AUDIT_SIGNING_KEY_ID") or None
        self._signing_secret = signing_secret or os.getenv("VERIDICT_AUDIT_SIGNING_KEY") or None
        self._checkpoints: list[AuditCheckpoint] = []
        self.jobs = JobManager(store=self.store, max_workers=1)
        from packages.core.llm import register_llm_audit_hook

        register_llm_audit_hook(self._record_llm_audit_event)

    _AUDIT_SINK_ERRORS: tuple[type[BaseException], ...] = (
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        OSError,
    )
    try:
        from psycopg import Error as _PsycopgError

        _AUDIT_SINK_ERRORS += (_PsycopgError,)
    except ImportError:
        pass

    def _record_llm_audit_event(self, entry: dict[str, Any]) -> None:
        """Append LLM gateway chain events to the tamper-evident audit log."""
        try:
            self.audit_log.append(
                dict(entry),
                actor_type="service",
                actor_id="llm-gateway",
                event_type=str(entry.get("event_type", "llm.event")),
            )
        except self._AUDIT_SINK_ERRORS:
            # Audit sink failure must never break the LLM request path.
            pass

    @classmethod
    def from_postgres(
        cls,
        *,
        default_policy: PolicyVersion = DEFAULT_POLICY,
        signing_key_id: str | None = None,
        signing_secret: str | None = None,
    ) -> "InvestigationService":
        """Construct a durable PostgreSQL-backed control-plane service."""
        from packages.db.control_plane import PostgresControlPlaneStore

        return cls(
            store=PostgresControlPlaneStore(),
            audit_log=PostgresAuditStore(),
            checkpointer=PostgresWorkflowCheckpointer(),
            default_policy=default_policy,
            signing_key_id=signing_key_id or os.getenv("VERIDICT_AUDIT_SIGNING_KEY_ID") or "env-key-1",
            signing_secret=signing_secret,
        )

    @property
    def active_policy(self) -> PolicyVersion:
        with self._lock:
            return self._policies.get(self._active_policy_version, DEFAULT_POLICY)

    def _ensure_default_policy_persisted(self) -> None:
        if self.store is not None:
            self.store.ensure_policy(self.active_policy)

    def list_policies(self, actor: Actor) -> list[PolicyVersion]:
        require_role(actor, Role.VIEWER)
        if self.store is not None:
            self._ensure_default_policy_persisted()
            return self.store.list_policies()
        with self._lock:
            return list(self._policies.values())

    def register_policy(self, actor: Actor, policy: PolicyVersion) -> PolicyVersion:
        require_role(actor, Role.ADMIN)
        if self.store is not None:
            self.store.insert_policy(policy)
        with self._lock:
            if self.store is None and policy.version in self._policies:
                raise ValueError(
                    f"Policy version {policy.version!r} is immutable and already exists"
                )
            self._policies[policy.version] = policy
            self._active_policy_version = policy.version
        self.audit_log.append(
            {
                "policy_version": policy.version,
                "policy_hash": policy.content_hash(),
                "author": actor.actor_id,
            },
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            event_type="policy.registered",
        )
        return policy

    def submit_event(self, actor: Actor, event: MarketEvent) -> tuple[MarketEvent, bool]:
        """Idempotent event intake; returns (event, created)."""
        require_role(actor, Role.ANALYST)
        if self.store is not None:
            stored, created = self.store.upsert_event(event)
            if not created:
                return stored, False
        else:
            with self._lock:
                existing = self._events_by_key.get(event.idempotency_key)
                if existing is not None:
                    return existing, False
                self._events_by_key[event.idempotency_key] = event
                self._events_by_id[event.event_id] = event
            stored = event

        self.audit_log.append(
            {
                "event_id": stored.event_id,
                "idempotency_key": stored.idempotency_key,
                "source_type": stored.source_type.value,
                "is_fixture": stored.is_fixture,
                "raw_content_hash": stored.raw_content_hash,
                "normalized_content_hash": stored.normalized_content_hash,
            },
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            event_type="event.submitted",
        )
        return stored, True

    def run_and_store_investigation(
        self,
        actor: Actor,
        event: MarketEvent,
        portfolio: Portfolio,
        *,
        judgment: SeverityJudgment | None = None,
        evidence: list[dict] | None = None,
        idempotency_key: str | None = None,
        policy_version: str | None = None,
        correlation_id: str | None = None,
        price_snapshots: list[Any] | None = None,
        fx_snapshots: list[Any] | None = None,
        allow_fixture_prices: bool = False,
    ) -> dict[str, Any]:
        from packages.core.structured_logging import set_log_context

        set_log_context(actor.actor_id, actor.tenant_id)
        require_role(actor, Role.ANALYST)
        stored_event, _ = self.submit_event(actor, event)
        # Always namespace idempotency keys by tenant to prevent cross-tenant IDOR collisions.
        if idempotency_key:
            dedupe_key = f"{actor.tenant_id}:user:{idempotency_key}"
        else:
            dedupe_key = (
                f"{actor.tenant_id}|{stored_event.idempotency_key}|"
                f"{portfolio.name}|{policy_version or self._active_policy_version}"
            )

        if self.store is not None:
            self._ensure_default_policy_persisted()
            existing_rec = self.store.get_investigation_by_key(dedupe_key)
            if existing_rec is not None:
                return existing_rec
            policy = (
                self.store.get_policy(policy_version)
                if policy_version
                else self.active_policy
            )
            if policy is None:
                raise KeyError(f"Policy version {policy_version!r} not found")
        else:
            with self._lock:
                existing_id = self._investigations_by_key.get(dedupe_key)
                if existing_id is not None:
                    return dict(self._investigations[existing_id])
                policy = (
                    self._policies[policy_version]
                    if policy_version
                    else self._policies[self._active_policy_version]
                )

        with tracing.trace_scope() as collector:
            report: RiskReport = run_investigation(
                stored_event,
                portfolio,
                audit_log=None,
                judgment=judgment,
                evidence=evidence,
                policy=policy,
                price_snapshots=price_snapshots,
                fx_snapshots=fx_snapshots,
                allow_fixture_prices=allow_fixture_prices,
                actor_id=actor.actor_id,
                correlation_id=correlation_id,
            )

        inv_id = str(uuid4())
        status = (
            "PENDING_APPROVAL"
            if report.outcome in {WorkflowOutcome.REVIEW_REQUIRED, WorkflowOutcome.ABSTAIN}
            else "COMPLETED"
        )
        now_iso = utc_now().isoformat()
        model_meta = {
            "provider": report.model_provider,
            "model_id": report.model_id,
            "prompt_version": report.prompt_version,
            "schema_version": report.schema_version,
            "request_hash": report.request_hash,
            "response_hash": report.response_hash,
            "fallback_used": report.fallback_used,
            "fallback_reason": report.fallback_reason,
        }
        record: dict[str, Any] = {
            "investigation_id": inv_id,
            "idempotency_key": dedupe_key,
            "event_id": stored_event.event_id,
            "headline": stored_event.headline,
            "owner_id": actor.actor_id,
            "tenant_id": actor.tenant_id,
            "status": status,
            "outcome": report.outcome.value,
            "machine_outcome": report.outcome.value,
            "graph_version": GRAPH_VERSION,
            "policy_version": policy.version,
            "policy_config": policy.model_dump(mode="json"),
            "affected_tickers": report.affected_tickers,
            "resolution_status": report.resolution_status,
            "drop_fraction": report.drop_fraction,
            "expected_loss": format(report.expected_loss, "f"),
            "loss_pct_of_portfolio": format(report.loss_pct_of_portfolio, "f"),
            "severity_source": report.severity_source,
            "model_assessment": model_meta,
            "model_abstained": report.drop_fraction is None,
            "fallback_used": report.fallback_used,
            "fallback_reason": report.fallback_reason,
            "used_fixture_data": report.used_fixture_data,
            "policy_reasons": report.policy_reasons,
            "policy_flags": report.policy_flags,
            "evidence": report.evidence_provenance,
            "portfolio": portfolio.model_dump(mode="json"),
            "report": report.model_dump(mode="json"),
            "disclaimer": DEMO_DISCLAIMER,
            "approvals": [],
            "notes": [],
            "replays": [],
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        audit_payload = {
            "inputs": {
                "event": stored_event.model_dump(mode="json"),
                "portfolio": portfolio.model_dump(mode="json"),
            },
            "assumptions": {
                "drop_fraction": report.drop_fraction,
                "severity_source": report.severity_source,
                "fallback_used": report.fallback_used,
                "fallback_reason": report.fallback_reason,
                "model_provider": report.model_provider,
                "model_id": report.model_id,
                "prompt_version": report.prompt_version,
                "schema_version": report.schema_version,
                "request_hash": report.request_hash,
                "response_hash": report.response_hash,
                "policy_version": report.policy_version,
                "policy_hash": policy.content_hash(),
                "evidence": report.evidence_provenance,
            },
            "output": report.model_dump(mode="json"),
            "agent_report": report.agent_report,
        }
        collector.investigation_id = inv_id
        collector.finish(status="ok")
        trace_payload = collector.to_payload()

        cp_payload = {
            "investigation_id": inv_id,
            "status": status,
            "outcome": report.outcome.value,
            "policy_version": policy.version,
        }

        if self.store is not None:
            record = self.store.save_investigation_bundle(
                record,
                audit_log=self.audit_log,
                audit_payload=audit_payload,
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                correlation_id=correlation_id,
                checkpointer=self.checkpointer,
                checkpoint_payload=cp_payload,
            )
            self._persist_trace(actor, inv_id, trace_payload)
            return dict(record)

        # In-memory atomic commit with explicit rollback on audit/checkpoint failure.
        with self._lock:
            self._investigations[inv_id] = record
            self._investigations_by_key[dedupe_key] = inv_id
        try:
            self.audit_log.append(
                audit_payload,
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                investigation_id=inv_id,
                correlation_id=correlation_id,
                event_type="investigation.completed",
            )
            self.checkpointer.save(
                thread_id=inv_id,
                checkpoint_id=f"cp-{inv_id}-0",
                graph_version=GRAPH_VERSION,
                payload=cp_payload,
            )
        except Exception:
            with self._lock:
                self._investigations.pop(inv_id, None)
                self._investigations_by_key.pop(dedupe_key, None)
            raise
        self._persist_trace(actor, inv_id, trace_payload)
        return dict(record)

    def _persist_trace(
        self,
        actor: Actor,
        investigation_id: str,
        trace_payload: tuple[dict[str, Any], list[dict[str, Any]]],
    ) -> None:
        """Fail-open trace persistence: write errors are logged, never raised.

        The tracing boundary is pure telemetry; a bug here must never crash the
        investigation path. Broad Exception is justified at this single point
        because any exception — including AttributeError/NameError from typos in
        new code — must be swallowed. Narrow exceptions everywhere else; only
        this persistence sink uses the wide catch with a scoped noqa.
        """
        trace, spans = trace_payload
        try:
            if self.store is not None:
                self.store.save_trace(trace, spans)
            else:
                with self._lock:
                    self._traces[trace["trace_id"]] = {
                        "trace": trace,
                        "spans": spans,
                        "investigation_id": investigation_id,
                        "owner_id": actor.actor_id,
                        "tenant_id": actor.tenant_id,
                    }
        except Exception as exc:  # noqa: BLE001
            log_event(
                get_logger(__name__),
                "trace.persist.failed",
                investigation_id=investigation_id,
                error=type(exc).__name__,
            )

    def get_trace(self, actor: Actor, investigation_id: str) -> dict[str, Any]:
        """Return the trace for an investigation; viewer-scoped like get_investigation."""
        self.get_investigation(actor, investigation_id)  # enforces scoping
        if self.store is not None:
            result = self.store.get_trace(investigation_id)
        else:
            with self._lock:
                entry = next(
                    (
                        v
                        for v in self._traces.values()
                        if v["investigation_id"] == investigation_id
                    ),
                    None,
                )
            result = (
                {"trace": entry["trace"], "spans": entry["spans"]}
                if entry is not None
                else None
            )
        if result is None:
            raise KeyError(f"Trace for investigation {investigation_id!r} not found")
        return result

    def get_cost_summary(self, actor: Actor) -> dict[str, Any]:
        """Estimated-cost aggregate scoped by the same ownership predicate as
        list_investigations: admin sees all, analyst/approver see their tenant,
        viewer sees only their own investigations."""
        require_role(actor, Role.VIEWER)
        if self.store is not None:
            tenant_scope = None if actor.role == Role.ADMIN else actor.tenant_id
            owner_scope = actor.actor_id if actor.role == Role.VIEWER else None
            return self.store.trace_cost_summary(
                tenant_id=tenant_scope, owner_id=owner_scope
            )
        with self._lock:
            visible = [
                v
                for v in self._traces.values()
                if actor.role == Role.ADMIN
                or (
                    v["tenant_id"] == actor.tenant_id
                    and (actor.role != Role.VIEWER or v["owner_id"] == actor.actor_id)
                )
            ]
        return {
            "investigation_count": len(visible),
            "total_tokens_in": sum(
                int(v["trace"].get("total_tokens_in") or 0) for v in visible
            ),
            "total_tokens_out": sum(
                int(v["trace"].get("total_tokens_out") or 0) for v in visible
            ),
            "total_cost_usd": round(
                sum(float(v["trace"].get("total_cost_usd") or 0.0) for v in visible),
                6,
            ),
        }

    def get_investigation(self, actor: Actor, investigation_id: str) -> dict[str, Any]:
        require_role(actor, Role.VIEWER)
        if self.store is not None:
            record = self.store.get_investigation(investigation_id)
        else:
            with self._lock:
                record = self._investigations.get(investigation_id)
        if record is None:
            raise KeyError(f"Investigation {investigation_id!r} not found")
        require_tenant_access(
            actor,
            resource_tenant_id=record["tenant_id"],
            resource_owner_id=record["owner_id"],
        )
        if self.store is not None:
            return record
        return {
            **record,
            "notes": list(self._notes.get(investigation_id, [])),
            "replays": [
                r.model_dump(mode="json") for r in self._replays.get(investigation_id, [])
            ],
        }

    def list_investigations(
        self, actor: Actor, *, offset: int = 0, limit: int = 50
    ) -> list[dict[str, Any]]:
        require_role(actor, Role.VIEWER)
        bounded = max(1, min(limit, 100))
        if self.store is not None:
            tenant_scope = None if actor.role == Role.ADMIN else actor.tenant_id
            owner_scope = actor.actor_id if actor.role == Role.VIEWER else None
            return self.store.list_investigations(
                tenant_id=tenant_scope,
                owner_id=owner_scope,
                offset=offset,
                limit=bounded,
            )
        with self._lock:
            items = [
                r
                for r in self._investigations.values()
                if actor.role == Role.ADMIN
                or (
                    r["tenant_id"] == actor.tenant_id
                    and (actor.role != Role.VIEWER or r["owner_id"] == actor.actor_id)
                )
            ]
        items.sort(key=lambda r: r["created_at"], reverse=True)
        return items[max(0, offset) : max(0, offset) + bounded]

    def add_note(self, actor: Actor, investigation_id: str, text: str) -> dict[str, Any]:
        require_role(actor, Role.ANALYST)
        record = self.get_investigation(actor, investigation_id)
        clean = text.strip()
        if not clean or len(clean) > 2000:
            raise ValueError("Note must be between 1 and 2000 characters")
        note = {
            "note_id": str(uuid4()),
            "actor_id": actor.actor_id,
            "text": clean,
            "created_at": utc_now().isoformat(),
        }
        if self.store is not None:
            self.store.append_note(record["investigation_id"], note)
        else:
            with self._lock:
                self._notes.setdefault(record["investigation_id"], []).append(note)
        self.audit_log.append(
            {"investigation_id": investigation_id, "note_id": note["note_id"]},
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            investigation_id=investigation_id,
            event_type="investigation.note_added",
        )
        return note

    def record_approval(
        self,
        actor: Actor,
        investigation_id: str,
        *,
        decision: Literal["approve", "reject", "request_more_evidence"],
        reason: str,
        idempotency_key: str,
    ) -> ApprovalAction:
        from packages.core.structured_logging import set_log_context

        set_log_context(actor.actor_id, actor.tenant_id)
        require_role(actor, Role.APPROVER)
        scoped_key = f"{actor.tenant_id}:{investigation_id}:{idempotency_key}"
        if self.store is not None:
            existing = self.store.get_approval_by_key(scoped_key)
            if existing is not None:
                return existing
        else:
            with self._lock:
                existing = self._approvals_by_key.get(scoped_key)
                if existing is not None:
                    return existing

        record = self.get_investigation(actor, investigation_id)
        policy = (
            PolicyVersion.model_validate(record["policy_config"])
            if record.get("policy_config")
            else self.active_policy
        )
        if policy.separation_of_duties and record["owner_id"] == actor.actor_id:
            self.audit_log.append(
                {
                    "investigation_id": investigation_id,
                    "actor_id": actor.actor_id,
                    "reason": "separation_of_duties_violation",
                },
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                investigation_id=investigation_id,
                event_type="approval.denied",
            )
            raise PermissionError(
                "Separation of duties: analyst cannot approve their own investigation"
            )

        prior_outcome = WorkflowOutcome(record["outcome"])
        if decision == "approve":
            resulting = WorkflowOutcome.APPROVED
            new_status = "APPROVED"
        elif decision == "reject":
            resulting = WorkflowOutcome.REJECTED
            new_status = "REJECTED"
        else:
            resulting = WorkflowOutcome.REVIEW_REQUIRED
            new_status = "MORE_EVIDENCE_REQUESTED"

        action = ApprovalAction(
            investigation_id=investigation_id,
            actor_id=actor.actor_id,
            actor_role=actor.role,
            decision=decision,
            reason=reason,
            prior_outcome=prior_outcome,
            resulting_outcome=resulting,
            idempotency_key=scoped_key,
        )

        if self.store is not None:
            action = self.store.save_approval_bundle(
                action,
                new_status=new_status,
                audit_log=self.audit_log,
                checkpointer=self.checkpointer,
                graph_version=GRAPH_VERSION,
                actor_type=actor.actor_type,
            )
        else:
            with self._lock:
                stored = self._investigations[investigation_id]
                prev_outcome_str = stored["outcome"]
                prev_status = stored["status"]
                prev_updated = stored["updated_at"]
                stored["approvals"].append(action.model_dump(mode="json"))
                stored["outcome"] = resulting.value
                stored["status"] = new_status
                stored["updated_at"] = utc_now().isoformat()
                self._approvals_by_key[scoped_key] = action
            try:
                self.checkpointer.save(
                    thread_id=investigation_id,
                    checkpoint_id=f"cp-{investigation_id}-{action.action_id}",
                    graph_version=GRAPH_VERSION,
                    payload={
                        "investigation_id": investigation_id,
                        "status": new_status,
                        "outcome": resulting.value,
                        "approval_action_id": action.action_id,
                    },
                )
                self.audit_log.append(
                    action.model_dump(mode="json"),
                    actor_type=actor.actor_type,
                    actor_id=actor.actor_id,
                    investigation_id=investigation_id,
                    event_type=f"approval.{decision}",
                )
            except Exception:
                with self._lock:
                    stored["approvals"].pop()
                    stored["outcome"] = prev_outcome_str
                    stored["status"] = prev_status
                    stored["updated_at"] = prev_updated
                    self._approvals_by_key.pop(scoped_key, None)
                raise
        _emit_notification(
            actor, "approval",
            f"Approval {decision} recorded",
            {"investigation_id": investigation_id, "decision": decision},
        )
        return action

    def replay_investigation(
        self,
        actor: Actor,
        investigation_id: str,
        *,
        mode: Literal["exact", "re_evaluate"] = "exact",
        policy_version: str | None = None,
    ) -> ReplayRun:
        require_role(actor, Role.ANALYST)
        record = self.get_investigation(actor, investigation_id)
        if mode == "exact":
            run = exact_replay(record)
        else:
            if policy_version and self.store is not None:
                policy = self.store.get_policy(policy_version) or self.active_policy
            else:
                policy = (
                    self._policies[policy_version]
                    if policy_version
                    else self.active_policy
                )
            run = re_evaluate(record, policy=policy)

        if self.store is not None:
            self.store.save_replay_bundle(
                run,
                audit_log=self.audit_log,
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
            )
            return run

        with self._lock:
            self._replays.setdefault(investigation_id, []).append(run)
        try:
            self.audit_log.append(
                run.model_dump(mode="json"),
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                investigation_id=investigation_id,
                event_type=f"replay.{mode}",
            )
            _emit_notification(
                actor, "replay",
                f"Replay ({mode}) appended",
                {"investigation_id": investigation_id, "mode": mode},
            )
        except Exception:
            with self._lock:
                items = self._replays.get(investigation_id, [])
                if items and items[-1].replay_id == run.replay_id:
                    items.pop()
            raise
        return run

    def create_signed_checkpoint(self) -> AuditCheckpoint | None:
        if not self._signing_key_id or not self._signing_secret:
            return None
        verification = self.audit_log.verify_detailed()
        if (
            not verification.valid
            or verification.head_sequence is None
            or verification.head_hash is None
        ):
            return None
        cp = sign_checkpoint(
            sequence=verification.head_sequence,
            record_hash=verification.head_hash,
            key_id=self._signing_key_id,
            secret_key=self._signing_secret,
        )
        if self.store is not None:
            self.store.save_checkpoint(cp)
        else:
            with self._lock:
                self._checkpoints.append(cp)
        return cp

    def verify_audit(self, actor: Actor) -> AuditVerificationResult:
        require_role(actor, Role.VIEWER)
        if self.store is not None:
            cp = self.store.get_latest_checkpoint()
        else:
            with self._lock:
                cp = self._checkpoints[-1] if self._checkpoints else None
        keyring = (
            {self._signing_key_id: self._signing_secret}
            if self._signing_key_id and self._signing_secret
            else {}
        )
        result = self.audit_log.verify_detailed(checkpoint=cp, keyring=keyring)
        _emit_notification(
            actor, "chain_verify",
            f"Audit chain verify: {'valid' if result.valid else 'FAILED'}",
            {"valid": bool(result.valid),
             "head_sequence": result.head_sequence},
            severity="info" if result.valid else "error",
        )
        return result

    def build_tool_registry(self) -> ToolRegistry:
        """Build the static least-privilege tool registry shared by agents and MCP."""

        def _audit(payload: dict[str, Any]) -> None:
            self.audit_log.append(
                payload,
                actor_type="service",
                actor_id=str(payload.get("actor_id", "tool")),
                event_type=str(payload.get("event_type", "tool.event")),
            )

        registry = ToolRegistry(audit_hook=_audit)

        def _search_evidence(actor: Actor, args: SearchEvidenceArgs) -> dict[str, Any]:
            from packages.core.retrieve import retrieve_evidence

            hits, _, citations = retrieve_evidence(
                args.query, ticker=args.ticker, top_k=args.top_k
            )
            return {
                "untrusted_evidence": True,
                "results": [
                    {
                        "evidence_id": c.evidence_id,
                        "source_id": c.source_id,
                        "title": c.title,
                        "section": c.section,
                        "locator": c.locator,
                        "content_hash": c.content_hash,
                        "content": hit["content"],
                        "rerank_score": hit.get("rerank_score"),
                    }
                    for hit, c in zip(hits, citations)
                ],
            }

        def _get_investigation(actor: Actor, args: GetInvestigationArgs) -> dict[str, Any]:
            return self.get_investigation(actor, args.investigation_id)

        def _get_summary(actor: Actor, args: GetDecisionSummaryArgs) -> dict[str, Any]:
            rec = self.get_investigation(actor, args.investigation_id)
            return {
                "investigation_id": rec["investigation_id"],
                "outcome": rec["outcome"],
                "policy_version": rec["policy_version"],
                "affected_tickers": rec["affected_tickers"],
                "expected_loss": rec["expected_loss"],
                "loss_pct_of_portfolio": rec["loss_pct_of_portfolio"],
                "used_fixture_data": rec["used_fixture_data"],
                "fallback_used": rec["fallback_used"],
                "disclaimer": DEMO_DISCLAIMER,
            }

        def _list_open_investigations(
            actor: Actor, args: ListOpenInvestigationsArgs
        ) -> dict[str, Any]:
            open_statuses = {"PENDING_APPROVAL", "MORE_EVIDENCE_REQUESTED"}
            wanted = (
                open_statuses
                if args.status_filter == "OPEN"
                else {args.status_filter}
            )
            records = self.list_investigations(actor, limit=args.limit * 2)
            items = [
                {
                    "investigation_id": r["investigation_id"],
                    "headline": r["headline"],
                    "outcome": r["outcome"],
                    "status": r["status"],
                    "affected_tickers": r["affected_tickers"],
                    "expected_loss": r["expected_loss"],
                    "loss_pct_of_portfolio": r["loss_pct_of_portfolio"],
                    "created_at": r["created_at"],
                }
                for r in records
                if r.get("status") in wanted
            ][: args.limit]
            return {"investigations": items, "count": len(items)}

        def _verify_audit(actor: Actor, args: VerifyAuditChainArgs) -> dict[str, Any]:
            return self.verify_audit(actor).model_dump(mode="json")

        def _replay(actor: Actor, args: ReplayDecisionArgs) -> dict[str, Any]:
            run = self.replay_investigation(
                actor,
                args.investigation_id,
                mode=args.mode,  # type: ignore[arg-type]
            )
            return run.model_dump(mode="json")

        def _submit_event(actor: Actor, args: SubmitEventArgs) -> dict[str, Any]:
            event = MarketEvent(
                headline=args.headline,
                timestamp=datetime.now(timezone.utc),
                asset_class=args.asset_class,
                sentiment_score=args.sentiment_score,
                source_id=args.source_id,
            )
            saved, created = self.submit_event(actor, event)
            return {
                "event_id": saved.event_id,
                "created": created,
                "idempotency_key": saved.idempotency_key,
            }

        registry.register(
            ToolSpec(
                name="search_evidence",
                description="Read-only hybrid evidence search over approved documents.",
                input_model=SearchEvidenceArgs,
                min_role=Role.VIEWER,
                read_only=True,
                timeout_seconds=15.0,
                handler=_search_evidence,
            )
        )
        registry.register(
            ToolSpec(
                name="get_investigation",
                description="Fetch a tenant-scoped investigation record by ID.",
                input_model=GetInvestigationArgs,
                min_role=Role.VIEWER,
                read_only=True,
                timeout_seconds=5.0,
                handler=_get_investigation,
            )
        )
        registry.register(
            ToolSpec(
                name="get_investigation_by_id",
                description=(
                    "Fetch a tenant-scoped investigation record by ID "
                    "(viewer-scoped alias of get_investigation)."
                ),
                input_model=GetInvestigationArgs,
                min_role=Role.VIEWER,
                read_only=True,
                timeout_seconds=5.0,
                handler=_get_investigation,
            )
        )
        registry.register(
            ToolSpec(
                name="get_decision_summary",
                description="Fetch concise decision lineage and disclaimer summary.",
                input_model=GetDecisionSummaryArgs,
                min_role=Role.VIEWER,
                read_only=True,
                timeout_seconds=5.0,
                handler=_get_summary,
            )
        )
        registry.register(
            ToolSpec(
                name="list_open_investigations",
                description=(
                    "List investigations still awaiting review "
                    "(PENDING_APPROVAL or MORE_EVIDENCE_REQUESTED), "
                    "scoped to the caller's tenant and owned resources."
                ),
                input_model=ListOpenInvestigationsArgs,
                min_role=Role.VIEWER,
                read_only=True,
                timeout_seconds=5.0,
                handler=_list_open_investigations,
            )
        )
        registry.register(
            ToolSpec(
                name="verify_audit_chain",
                description="Verify tamper-evident SHA-256 audit chain integrity.",
                input_model=VerifyAuditChainArgs,
                min_role=Role.VIEWER,
                read_only=True,
                timeout_seconds=5.0,
                handler=_verify_audit,
            )
        )
        registry.register(
            ToolSpec(
                name="replay_historical_decision",
                description="Create a separate replay artifact without overwriting history.",
                input_model=ReplayDecisionArgs,
                min_role=Role.ANALYST,
                read_only=False,
                timeout_seconds=10.0,
                handler=_replay,
            )
        )
        registry.register(
            ToolSpec(
                name="submit_event",
                description="Idempotently submit a validated market event.",
                input_model=SubmitEventArgs,
                min_role=Role.ANALYST,
                read_only=False,
                timeout_seconds=5.0,
                handler=_submit_event,
            )
        )
        return registry


def _emit_notification(
    actor: Actor, event_type: str, title: str, data: dict,
    severity: str = "info",
) -> None:
    """Fail-open notification emit — delivery never affects investigations."""
    try:
        from packages.db import notifications as notif

        seq = data.get("audit_chain_seq")
        notif.emit_notification(
            tenant_id=actor.tenant_id, actor_id=actor.actor_id,
            event_type=event_type, severity=severity, title=title,
            data=data, audit_chain_seq=seq,
            dedupe_key=f"{event_type}:{actor.tenant_id}:"
                       f"{data.get('investigation_id') or data.get('head_sequence') or title}",
        )
    except Exception:  # noqa: BLE001 -- fail-open notification boundary
        pass
