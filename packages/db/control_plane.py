"""PostgreSQL-backed durable control-plane store for VERIDICT."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from psycopg.types.json import Jsonb

from packages.core.audit import AuditCheckpoint
from packages.core.auth import SessionRecord, UserRecord
from packages.core.contracts import (
    Actor,
    ApprovalAction,
    PolicyVersion,
    ReplayRun,
    Role,
)
from packages.core.events import MarketEvent
from packages.db.connection import pooled_connection


class PostgresControlPlaneStore:
    """Durable PostgreSQL persistence for events, investigations, approvals, policies, replays, and users."""

    # --- Users ---

    def create_user(self, user: UserRecord) -> UserRecord:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO users (id, username, password_hash, role, tenant_id, is_active)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            user.user_id,
                            user.username,
                            user.password_hash,
                            user.role.value,
                            user.tenant_id,
                            user.is_active,
                        ),
                    )
        return user

    def get_user_by_username(self, username: str) -> UserRecord | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, username, password_hash, role, tenant_id, is_active
                    FROM users WHERE username = %s
                    """,
                    (username.strip().lower(),),
                )
                row = cur.fetchone()
        if row is None:
            return None
        return UserRecord(
            user_id=row[0],
            username=row[1],
            password_hash=row[2],
            role=Role(row[3]),
            tenant_id=row[4],
            is_active=row[5],
        )

    # --- Sessions (hashed tokens only, idle + absolute expiry + concurrency cap) ---

    def save_session(self, session: SessionRecord) -> None:
        expires_dt = datetime.fromtimestamp(session.expires_at, tz=timezone.utc)
        last_seen_dt = datetime.fromtimestamp(
            session.last_seen_at or session.expires_at, tz=timezone.utc
        )
        max_exp_dt = (
            datetime.fromtimestamp(session.max_expires_at, tz=timezone.utc)
            if session.max_expires_at is not None
            else expires_dt
        )
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO auth_sessions (
                            token_hash, user_id, username, role, tenant_id,
                            csrf_token, expires_at, revoked, last_seen_at, max_expires_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            session.token_hash,
                            session.actor.actor_id,
                            session.actor.username,
                            session.actor.role.value,
                            session.actor.tenant_id,
                            session.csrf_token,
                            expires_dt,
                            session.revoked,
                            last_seen_dt,
                            max_exp_dt,
                        ),
                    )

    def get_session(self, token_hash: str) -> SessionRecord | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT token_hash, user_id, username, role, tenant_id,
                           csrf_token, expires_at, revoked, last_seen_at, max_expires_at
                    FROM auth_sessions WHERE token_hash = %s
                    """,
                    (token_hash,),
                )
                row = cur.fetchone()
        if row is None:
            return None
        expires_at = (
            row[6].timestamp()
            if isinstance(row[6], datetime)
            else datetime.fromisoformat(str(row[6])).timestamp()
        )
        last_seen_at = (
            row[8].timestamp()
            if row[8] is not None and isinstance(row[8], datetime)
            else None
        )
        max_expires_at = (
            row[9].timestamp()
            if row[9] is not None and isinstance(row[9], datetime)
            else expires_at
        )
        return SessionRecord(
            token_hash=row[0],
            actor=Actor(
                actor_id=row[1],
                actor_type="user",
                username=row[2],
                role=Role(row[3]),
                tenant_id=row[4],
            ),
            csrf_token=row[5],
            expires_at=expires_at,
            revoked=bool(row[7]),
            last_seen_at=last_seen_at,
            max_expires_at=max_expires_at,
        )

    def touch_session(self, token_hash: str) -> None:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE auth_sessions SET last_seen_at = now() WHERE token_hash = %s AND revoked = FALSE",
                        (token_hash,),
                    )

    def enforce_concurrent_session_limit(self, user_id: str, max_sessions: int) -> int:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE auth_sessions
                        SET revoked = TRUE
                        WHERE token_hash IN (
                            SELECT token_hash FROM auth_sessions
                            WHERE user_id = %s AND revoked = FALSE
                            ORDER BY last_seen_at DESC, created_at DESC
                            OFFSET %s
                        )
                        """,
                        (user_id, max(1, max_sessions)),
                    )
                    return cur.rowcount

    def revoke_session(self, token_hash: str) -> bool:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE auth_sessions SET revoked = TRUE WHERE token_hash = %s",
                        (token_hash,),
                    )
                    return cur.rowcount > 0

    def prune_expired_sessions(self) -> int:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM auth_sessions WHERE expires_at < now() OR revoked = TRUE"
                    )
                    return cur.rowcount

    # --- Policies ---

    def ensure_policy(self, policy: PolicyVersion) -> None:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO policy_versions (version, config_json, content_hash, author, effective_at)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (version) DO NOTHING
                        """,
                        (
                            policy.version,
                            Jsonb(policy.model_dump(mode="json")),
                            policy.content_hash(),
                            policy.author,
                            policy.effective_at,
                        ),
                    )

    def insert_policy(self, policy: PolicyVersion) -> PolicyVersion:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT 1 FROM policy_versions WHERE version = %s",
                        (policy.version,),
                    )
                    if cur.fetchone() is not None:
                        raise ValueError(
                            f"Policy version {policy.version!r} is immutable and already exists"
                        )
                    cur.execute(
                        """
                        INSERT INTO policy_versions (version, config_json, content_hash, author, effective_at)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            policy.version,
                            Jsonb(policy.model_dump(mode="json")),
                            policy.content_hash(),
                            policy.author,
                            policy.effective_at,
                        ),
                    )
        return policy

    def list_policies(self) -> list[PolicyVersion]:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT config_json FROM policy_versions ORDER BY effective_at ASC"
                )
                return [PolicyVersion.model_validate(row[0]) for row in cur.fetchall()]

    def get_policy(self, version: str) -> PolicyVersion | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT config_json FROM policy_versions WHERE version = %s",
                    (version,),
                )
                row = cur.fetchone()
        return PolicyVersion.model_validate(row[0]) if row else None

    # --- Events ---

    def upsert_event(self, event: MarketEvent) -> tuple[MarketEvent, bool]:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT raw_payload FROM market_events WHERE idempotency_key = %s",
                        (event.idempotency_key,),
                    )
                    existing = cur.fetchone()
                    if existing is not None:
                        return MarketEvent.model_validate(existing[0]), False
                    cur.execute(
                        """
                        INSERT INTO market_events (
                            event_id, source_id, idempotency_key, headline, asset_class,
                            sentiment_score, source_type, source_url, event_time, observed_at,
                            raw_content_hash, normalized_content_hash, is_fixture, data_origin, raw_payload
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (idempotency_key) DO NOTHING
                        """,
                        (
                            event.event_id,
                            event.source_id,
                            event.idempotency_key,
                            event.headline,
                            event.asset_class,
                            event.sentiment_score,
                            event.source_type.value,
                            event.source_url,
                            event.timestamp,
                            event.observed_at,
                            event.raw_content_hash,
                            event.normalized_content_hash,
                            event.is_fixture,
                            event.data_origin,
                            Jsonb(event.model_dump(mode="json")),
                        ),
                    )
                    if cur.rowcount == 0:
                        cur.execute(
                            "SELECT raw_payload FROM market_events WHERE idempotency_key = %s",
                            (event.idempotency_key,),
                        )
                        row = cur.fetchone()
                        return MarketEvent.model_validate(row[0]), False
                    return event, True

    # --- Investigations ---

    def get_investigation_by_key(self, idempotency_key: str) -> dict[str, Any] | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT state_json FROM investigations WHERE idempotency_key = %s",
                    (idempotency_key,),
                )
                row = cur.fetchone()
        return dict(row[0]) if row else None

    def _insert_investigation_rows(
        self,
        cur: Any,
        record: dict[str, Any],
        *,
        calculation_id: str | None = None,
    ) -> dict[str, Any] | None:
        cur.execute(
            """
            INSERT INTO investigations (
                investigation_id, event_id, idempotency_key, owner_id, tenant_id,
                status, outcome, graph_version, schema_version, policy_version,
                state_json, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (idempotency_key) DO NOTHING
            """,
            (
                record["investigation_id"],
                record["event_id"],
                record["idempotency_key"],
                record["owner_id"],
                record["tenant_id"],
                record["status"],
                record["outcome"],
                record["graph_version"],
                "1.0",
                record["policy_version"],
                Jsonb(record),
                record["created_at"],
                record["updated_at"],
            ),
        )
        if cur.rowcount == 0:
            cur.execute(
                "SELECT state_json FROM investigations WHERE idempotency_key = %s",
                (record["idempotency_key"],),
            )
            return dict(cur.fetchone()[0])

        cur.execute(
            """
            INSERT INTO evidence_sets (investigation_id, items_json, retrieval_config)
            VALUES (%s, %s, %s)
            """,
            (
                record["investigation_id"],
                Jsonb(record.get("evidence", [])),
                Jsonb({"retriever": "pgvector-hybrid-rrf-crossencoder-v1"}),
            ),
        )
        meta = record.get("model_assessment") or {}
        cur.execute(
            """
            INSERT INTO model_assessments (
                investigation_id, provider, model_id, prompt_version, schema_version,
                request_hash, response_hash, output_json, fallback_used, fallback_reason
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                record["investigation_id"],
                str(meta.get("provider") or "unknown"),
                str(meta.get("model_id") or record.get("severity_source", "unknown")),
                str(meta.get("prompt_version") or "severity-v1.0"),
                str(meta.get("schema_version") or "1.0"),
                meta.get("request_hash"),
                meta.get("response_hash"),
                Jsonb(
                    {
                        "drop_fraction": record.get("drop_fraction"),
                        "severity_source": record.get("severity_source"),
                        "model_abstained": record.get("model_abstained"),
                        "provider": meta.get("provider"),
                        "model_id": meta.get("model_id"),
                    }
                ),
                bool(record.get("fallback_used", False)),
                meta.get("fallback_reason"),
            ),
        )
        cur.execute(
            """
            INSERT INTO calculation_runs (
                calculation_id, investigation_id, formula_version, rounding_mode, result_json
            ) VALUES (%s, %s, %s, %s, %s)
            """,
            (
                calculation_id or f"calc-{record['investigation_id']}",
                record["investigation_id"],
                "consequence-decimal-v1.0",
                "ROUND_HALF_EVEN",
                Jsonb(
                    {
                        "expected_loss": record.get("expected_loss"),
                        "loss_pct_of_portfolio": record.get("loss_pct_of_portfolio"),
                        "affected_tickers": record.get("affected_tickers"),
                        "used_fixture_data": record.get("used_fixture_data"),
                    }
                ),
            ),
        )
        return None

    def save_investigation(self, record: dict[str, Any], *, calculation_id: str | None = None) -> dict[str, Any]:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    existing = self._insert_investigation_rows(
                        cur, record, calculation_id=calculation_id
                    )
                    if existing is not None:
                        return existing
        return record

    def save_investigation_bundle(
        self,
        record: dict[str, Any],
        *,
        audit_log: Any,
        audit_payload: dict[str, Any],
        actor_type: str,
        actor_id: str,
        correlation_id: str | None,
        checkpointer: Any,
        checkpoint_payload: dict[str, Any],
        calculation_id: str | None = None,
    ) -> dict[str, Any]:
        """Atomically persist investigation, evidence, model metadata, math, checkpoint, and audit event."""
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    existing = self._insert_investigation_rows(
                        cur, record, calculation_id=calculation_id
                    )
                    if existing is not None:
                        return existing
                checkpointer.save(
                    thread_id=record["investigation_id"],
                    checkpoint_id=f"cp-{record['investigation_id']}-0",
                    graph_version=record["graph_version"],
                    payload=checkpoint_payload,
                    conn=conn,
                )
                audit_log.append(
                    audit_payload,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    investigation_id=record["investigation_id"],
                    correlation_id=correlation_id,
                    event_type="investigation.completed",
                    conn=conn,
                )
        return record

    def get_investigation(self, investigation_id: str) -> dict[str, Any] | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT state_json FROM investigations WHERE investigation_id = %s",
                    (investigation_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                record = dict(row[0])
                cur.execute(
                    """
                    SELECT action_id, investigation_id, actor_id, actor_role, decision,
                           reason, prior_outcome, resulting_outcome, idempotency_key, created_at
                    FROM approval_actions
                    WHERE investigation_id = %s
                    ORDER BY created_at ASC
                    """,
                    (investigation_id,),
                )
                record["approvals"] = [
                    {
                        "action_id": r[0],
                        "investigation_id": r[1],
                        "actor_id": r[2],
                        "actor_role": r[3],
                        "decision": r[4],
                        "reason": r[5],
                        "prior_outcome": r[6],
                        "resulting_outcome": r[7],
                        "idempotency_key": r[8],
                        "created_at": r[9].isoformat() if isinstance(r[9], datetime) else str(r[9]),
                    }
                    for r in cur.fetchall()
                ]
                cur.execute(
                    """
                    SELECT replay_id, mode, exact_match, versions_json, comparison_json, created_at
                    FROM replay_runs
                    WHERE original_investigation_id = %s
                    ORDER BY created_at ASC
                    """,
                    (investigation_id,),
                )
                replays = []
                for r in cur.fetchall():
                    comp = r[4] or {}
                    vers = r[3] or {}
                    replays.append(
                        {
                            "replay_id": r[0],
                            "original_investigation_id": investigation_id,
                            "mode": r[1],
                            "exact_match": r[2],
                            "code_version": vers.get("code_version", "0.2.0"),
                            "policy_version": vers.get("policy_version", ""),
                            "model_id": vers.get("model_id"),
                            "prompt_version": vers.get("prompt_version"),
                            "original_outcome": comp.get("original_outcome"),
                            "replay_outcome": comp.get("replay_outcome"),
                            "original_expected_loss": comp.get("original_expected_loss"),
                            "replay_expected_loss": comp.get("replay_expected_loss"),
                            "diffs": comp.get("diffs", []),
                            "created_at": r[5].isoformat() if isinstance(r[5], datetime) else str(r[5]),
                        }
                    )
                record["replays"] = replays
        return record

    def list_investigations(
        self,
        *,
        tenant_id: str | None,
        owner_id: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(limit, 100))
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                if tenant_id is None:
                    cur.execute(
                        "SELECT state_json FROM investigations ORDER BY created_at DESC OFFSET %s LIMIT %s",
                        (max(0, offset), bounded),
                    )
                elif owner_id is not None:
                    cur.execute(
                        "SELECT state_json FROM investigations WHERE tenant_id = %s AND owner_id = %s ORDER BY created_at DESC OFFSET %s LIMIT %s",
                        (tenant_id, owner_id, max(0, offset), bounded),
                    )
                else:
                    cur.execute(
                        "SELECT state_json FROM investigations WHERE tenant_id = %s ORDER BY created_at DESC OFFSET %s LIMIT %s",
                        (tenant_id, max(0, offset), bounded),
                    )
                return [dict(r[0]) for r in cur.fetchall()]

    def append_note(self, investigation_id: str, note: dict[str, Any]) -> None:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT state_json FROM investigations WHERE investigation_id = %s FOR UPDATE",
                        (investigation_id,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise KeyError(f"Investigation {investigation_id!r} not found")
                    record = dict(row[0])
                    notes = list(record.get("notes") or [])
                    notes.append(note)
                    record["notes"] = notes
                    record["updated_at"] = note["created_at"]
                    cur.execute(
                        "UPDATE investigations SET state_json = %s, updated_at = now() WHERE investigation_id = %s",
                        (Jsonb(record), investigation_id),
                    )

    # --- Approvals ---

    def get_approval_by_key(self, idempotency_key: str) -> ApprovalAction | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT action_id, investigation_id, actor_id, actor_role, decision,
                           reason, prior_outcome, resulting_outcome, idempotency_key, created_at
                    FROM approval_actions WHERE idempotency_key = %s
                    """,
                    (idempotency_key,),
                )
                r = cur.fetchone()
        if r is None:
            return None
        return ApprovalAction(
            action_id=r[0],
            investigation_id=r[1],
            actor_id=r[2],
            actor_role=Role(r[3]),
            decision=r[4],
            reason=r[5],
            prior_outcome=r[6],
            resulting_outcome=r[7],
            idempotency_key=r[8],
            created_at=r[9],
        )

    def save_approval(self, action: ApprovalAction, *, new_status: str) -> ApprovalAction:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO approval_actions (
                            action_id, investigation_id, actor_id, actor_role, decision,
                            reason, prior_outcome, resulting_outcome, idempotency_key, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (idempotency_key) DO NOTHING
                        """,
                        (
                            action.action_id,
                            action.investigation_id,
                            action.actor_id,
                            action.actor_role.value,
                            action.decision,
                            action.reason,
                            action.prior_outcome.value,
                            action.resulting_outcome.value,
                            action.idempotency_key,
                            action.created_at,
                        ),
                    )
                    if cur.rowcount == 0:
                        existing = self.get_approval_by_key(action.idempotency_key)
                        if existing is not None:
                            return existing
                    cur.execute(
                        "SELECT state_json FROM investigations WHERE investigation_id = %s FOR UPDATE",
                        (action.investigation_id,),
                    )
                    row = cur.fetchone()
                    if row is not None:
                        record = dict(row[0])
                        record["outcome"] = action.resulting_outcome.value
                        record["status"] = new_status
                        record["updated_at"] = action.created_at.isoformat()
                        approvals = list(record.get("approvals") or [])
                        approvals.append(action.model_dump(mode="json"))
                        record["approvals"] = approvals
                        cur.execute(
                            """
                            UPDATE investigations
                            SET outcome = %s, status = %s, state_json = %s, updated_at = now()
                            WHERE investigation_id = %s
                            """,
                            (
                                action.resulting_outcome.value,
                                new_status,
                                Jsonb(record),
                                action.investigation_id,
                            ),
                        )
        return action

    def save_approval_bundle(
        self,
        action: ApprovalAction,
        *,
        new_status: str,
        audit_log: Any,
        checkpointer: Any,
        graph_version: str,
        actor_type: str,
    ) -> ApprovalAction:
        """Atomically persist approval_actions + investigation update + checkpoint + audit event."""
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO approval_actions (
                            action_id, investigation_id, actor_id, actor_role, decision,
                            reason, prior_outcome, resulting_outcome, idempotency_key, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (idempotency_key) DO NOTHING
                        """,
                        (
                            action.action_id,
                            action.investigation_id,
                            action.actor_id,
                            action.actor_role.value,
                            action.decision,
                            action.reason,
                            action.prior_outcome.value,
                            action.resulting_outcome.value,
                            action.idempotency_key,
                            action.created_at,
                        ),
                    )
                    if cur.rowcount == 0:
                        cur.execute(
                            """
                            SELECT action_id, investigation_id, actor_id, actor_role, decision,
                                   reason, prior_outcome, resulting_outcome, idempotency_key, created_at
                            FROM approval_actions WHERE idempotency_key = %s
                            """,
                            (action.idempotency_key,),
                        )
                        r = cur.fetchone()
                        return ApprovalAction(
                            action_id=r[0],
                            investigation_id=r[1],
                            actor_id=r[2],
                            actor_role=Role(r[3]),
                            decision=r[4],
                            reason=r[5],
                            prior_outcome=r[6],
                            resulting_outcome=r[7],
                            idempotency_key=r[8],
                            created_at=r[9],
                        )
                    cur.execute(
                        "SELECT state_json FROM investigations WHERE investigation_id = %s FOR UPDATE",
                        (action.investigation_id,),
                    )
                    row = cur.fetchone()
                    if row is not None:
                        record = dict(row[0])
                        record["outcome"] = action.resulting_outcome.value
                        record["status"] = new_status
                        record["updated_at"] = action.created_at.isoformat()
                        approvals = list(record.get("approvals") or [])
                        approvals.append(action.model_dump(mode="json"))
                        record["approvals"] = approvals
                        cur.execute(
                            """
                            UPDATE investigations
                            SET outcome = %s, status = %s, state_json = %s, updated_at = now()
                            WHERE investigation_id = %s
                            """,
                            (
                                action.resulting_outcome.value,
                                new_status,
                                Jsonb(record),
                                action.investigation_id,
                            ),
                        )
                checkpointer.save(
                    thread_id=action.investigation_id,
                    checkpoint_id=f"cp-{action.investigation_id}-{action.action_id}",
                    graph_version=graph_version,
                    payload={
                        "investigation_id": action.investigation_id,
                        "status": new_status,
                        "outcome": action.resulting_outcome.value,
                        "approval_action_id": action.action_id,
                    },
                    conn=conn,
                )
                audit_log.append(
                    action.model_dump(mode="json"),
                    actor_type=actor_type,
                    actor_id=action.actor_id,
                    investigation_id=action.investigation_id,
                    event_type=f"approval.{action.decision}",
                    conn=conn,
                )
        return action

    def save_replay_bundle(
        self,
        run: ReplayRun,
        *,
        audit_log: Any,
        actor_type: str,
        actor_id: str,
    ) -> None:
        """Atomically persist replay_runs + audit event."""
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO replay_runs (
                            replay_id, original_investigation_id, mode, exact_match,
                            versions_json, comparison_json, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            run.replay_id,
                            run.original_investigation_id,
                            run.mode,
                            run.exact_match,
                            Jsonb(
                                {
                                    "code_version": run.code_version,
                                    "policy_version": run.policy_version,
                                    "model_id": run.model_id,
                                    "prompt_version": run.prompt_version,
                                }
                            ),
                            Jsonb(
                                {
                                    "original_outcome": run.original_outcome.value,
                                    "replay_outcome": run.replay_outcome.value,
                                    "original_expected_loss": format(run.original_expected_loss, "f")
                                    if run.original_expected_loss is not None
                                    else None,
                                    "replay_expected_loss": format(run.replay_expected_loss, "f")
                                    if run.replay_expected_loss is not None
                                    else None,
                                    "diffs": run.diffs,
                                }
                            ),
                            run.created_at,
                        ),
                    )
                audit_log.append(
                    run.model_dump(mode="json"),
                    actor_type=actor_type,
                    actor_id=actor_id,
                    investigation_id=run.original_investigation_id,
                    event_type=f"replay.{run.mode}",
                    conn=conn,
                )

    # --- Durable async investigation jobs ---

    def create_job(self, job: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO investigation_jobs (
                            job_id, idempotency_key, owner_id, tenant_id, status,
                            attempts, max_attempts, request_json, cancel_requested,
                            created_at, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (idempotency_key) DO NOTHING
                        """,
                        (
                            job["job_id"],
                            job["idempotency_key"],
                            job["owner_id"],
                            job["tenant_id"],
                            job["status"],
                            job["attempts"],
                            job["max_attempts"],
                            Jsonb(job["request_json"]),
                            job["cancel_requested"],
                            job["created_at"],
                            job["updated_at"],
                        ),
                    )
                    if cur.rowcount == 0:
                        cur.execute(
                            """
                            SELECT job_id, idempotency_key, owner_id, tenant_id, status,
                                   attempts, max_attempts, request_json, result_investigation_id,
                                   error_code, cancel_requested, created_at, updated_at
                            FROM investigation_jobs WHERE idempotency_key = %s
                            """,
                            (job["idempotency_key"],),
                        )
                        r = cur.fetchone()
                        return self._job_row(r), False
        return job, True

    @staticmethod
    def _job_row(r: Any) -> dict[str, Any]:
        return {
            "job_id": r[0],
            "idempotency_key": r[1],
            "owner_id": r[2],
            "tenant_id": r[3],
            "status": r[4],
            "attempts": r[5],
            "max_attempts": r[6],
            "request_json": r[7],
            "result_investigation_id": r[8],
            "error_code": r[9],
            "cancel_requested": bool(r[10]),
            "created_at": r[11].isoformat() if isinstance(r[11], datetime) else str(r[11]),
            "updated_at": r[12].isoformat() if isinstance(r[12], datetime) else str(r[12]),
        }

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT job_id, idempotency_key, owner_id, tenant_id, status,
                           attempts, max_attempts, request_json, result_investigation_id,
                           error_code, cancel_requested, created_at, updated_at
                    FROM investigation_jobs WHERE job_id = %s
                    """,
                    (job_id,),
                )
                r = cur.fetchone()
        return self._job_row(r) if r else None

    def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE investigation_jobs
                        SET status = COALESCE(%s, status),
                            attempts = COALESCE(%s, attempts),
                            result_investigation_id = COALESCE(%s, result_investigation_id),
                            error_code = COALESCE(%s, error_code),
                            cancel_requested = COALESCE(%s, cancel_requested),
                            updated_at = COALESCE(%s, now())
                        WHERE job_id = %s
                        """,
                        (
                            fields.get("status"),
                            fields.get("attempts"),
                            fields.get("result_investigation_id"),
                            fields.get("error_code"),
                            fields.get("cancel_requested"),
                            fields.get("updated_at"),
                            job_id,
                        ),
                    )
        return self.get_job(job_id)

    # --- Replays ---

    def save_replay(self, run: ReplayRun) -> None:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO replay_runs (
                            replay_id, original_investigation_id, mode, exact_match,
                            versions_json, comparison_json, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            run.replay_id,
                            run.original_investigation_id,
                            run.mode,
                            run.exact_match,
                            Jsonb(
                                {
                                    "code_version": run.code_version,
                                    "policy_version": run.policy_version,
                                    "model_id": run.model_id,
                                    "prompt_version": run.prompt_version,
                                }
                            ),
                            Jsonb(
                                {
                                    "original_outcome": run.original_outcome.value,
                                    "replay_outcome": run.replay_outcome.value,
                                    "original_expected_loss": format(run.original_expected_loss, "f")
                                    if run.original_expected_loss is not None
                                    else None,
                                    "replay_expected_loss": format(run.replay_expected_loss, "f")
                                    if run.replay_expected_loss is not None
                                    else None,
                                    "diffs": run.diffs,
                                }
                            ),
                            run.created_at,
                        ),
                    )

    # --- Checkpoints (metadata/signature only; signing key NEVER stored in DB) ---

    def save_checkpoint(self, checkpoint: AuditCheckpoint) -> None:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO audit_checkpoints (
                            checkpoint_id, sequence_number, event_hash, key_id, signature, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            checkpoint.checkpoint_id,
                            checkpoint.sequence,
                            checkpoint.record_hash,
                            checkpoint.key_id,
                            checkpoint.signature,
                            checkpoint.created_at,
                        ),
                    )

    def get_latest_checkpoint(self) -> AuditCheckpoint | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT checkpoint_id, sequence_number, event_hash, key_id, signature, created_at
                    FROM audit_checkpoints
                    ORDER BY sequence_number DESC, created_at DESC
                    LIMIT 1
                    """
                )
                row = cur.fetchone()
        if row is None:
            return None
        return AuditCheckpoint(
            checkpoint_id=row[0],
            sequence=row[1],
            record_hash=row[2],
            key_id=row[3],
            signature=row[4],
            created_at=row[5].isoformat() if isinstance(row[5], datetime) else str(row[5]),
        )

    # --- Agent-run traces (WORM, append-only) ---

    def save_trace(self, trace: dict, spans: list[dict]) -> None:
        with pooled_connection() as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO traces (
                            trace_id, investigation_id, started_at, finished_at,
                            total_latency_ms, status, total_tokens_in,
                            total_tokens_out, total_cost_usd, error_message
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            trace["trace_id"],
                            trace["investigation_id"],
                            trace["started_at"],
                            trace.get("finished_at"),
                            trace.get("total_latency_ms"),
                            trace["status"],
                            trace.get("total_tokens_in", 0),
                            trace.get("total_tokens_out", 0),
                            trace.get("total_cost_usd", 0.0),
                            trace.get("error_message"),
                        ),
                    )
                    for span in spans:
                        cur.execute(
                            """
                            INSERT INTO spans (
                                span_id, parent_span_id, trace_id, name, kind,
                                started_at, finished_at, latency_ms, status,
                                error_message, tokens_in, tokens_out,
                                estimated_cost_usd, provider, model, trigger,
                                attributes
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                      %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                span["span_id"],
                                span.get("parent_span_id"),
                                span["trace_id"],
                                span["name"],
                                span["kind"],
                                span["started_at"],
                                span.get("finished_at"),
                                span.get("latency_ms"),
                                span["status"],
                                span.get("error_message"),
                                span.get("tokens_in", 0),
                                span.get("tokens_out", 0),
                                span.get("estimated_cost_usd", 0.0),
                                span.get("provider"),
                                span.get("model"),
                                span.get("trigger"),
                                Jsonb(span.get("attributes") or {}),
                            ),
                        )

    def get_trace(self, investigation_id: str) -> dict | None:
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM traces WHERE investigation_id = %s "
                    "ORDER BY started_at DESC LIMIT 1",
                    (investigation_id,),
                )
                trow = cur.fetchone()
                if trow is None:
                    return None
                cols = [d.name for d in cur.description]
                trace = dict(zip(cols, trow))
                cur.execute(
                    "SELECT * FROM spans WHERE trace_id = %s ORDER BY started_at",
                    (trace["trace_id"],),
                )
                scols = [d.name for d in cur.description]
                spans = [dict(zip(scols, r)) for r in cur.fetchall()]
        for row in (trace, *spans):
            for k, v in list(row.items()):
                if hasattr(v, "isoformat"):
                    row[k] = v.isoformat()
                elif isinstance(v, float) and k == "total_cost_usd":
                    row[k] = float(v)
        return {"trace": trace, "spans": spans}

    def trace_cost_summary(
        self, *, tenant_id: str | None, owner_id: str | None
    ) -> dict:
        # Literal SQL branches (no dynamic fragments — bandit B608).
        if tenant_id is not None and owner_id is not None:
            sql = """
                SELECT COUNT(DISTINCT t.trace_id) AS n,
                       COALESCE(SUM(t.total_tokens_in), 0) AS tin,
                       COALESCE(SUM(t.total_tokens_out), 0) AS tout,
                       COALESCE(SUM(t.total_cost_usd), 0) AS cost
                FROM traces t
                JOIN investigations i ON i.investigation_id = t.investigation_id
                WHERE i.tenant_id = %s AND i.owner_id = %s
            """
            params: list[Any] = [tenant_id, owner_id]
        elif tenant_id is not None:
            sql = """
                SELECT COUNT(DISTINCT t.trace_id) AS n,
                       COALESCE(SUM(t.total_tokens_in), 0) AS tin,
                       COALESCE(SUM(t.total_tokens_out), 0) AS tout,
                       COALESCE(SUM(t.total_cost_usd), 0) AS cost
                FROM traces t
                JOIN investigations i ON i.investigation_id = t.investigation_id
                WHERE i.tenant_id = %s
            """
            params = [tenant_id]
        else:
            sql = """
                SELECT COUNT(DISTINCT t.trace_id) AS n,
                       COALESCE(SUM(t.total_tokens_in), 0) AS tin,
                       COALESCE(SUM(t.total_tokens_out), 0) AS tout,
                       COALESCE(SUM(t.total_cost_usd), 0) AS cost
                FROM traces t
                JOIN investigations i ON i.investigation_id = t.investigation_id
            """
            params = []
        with pooled_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
        return {
            "investigation_count": int(row[0] or 0),
            "total_tokens_in": int(row[1] or 0),
            "total_tokens_out": int(row[2] or 0),
            "total_cost_usd": round(float(row[3] or 0.0), 6),
        }
