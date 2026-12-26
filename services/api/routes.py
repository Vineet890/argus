"""Authenticated, RBAC-enforced FastAPI routes for VERIDICT."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

import asyncio
import json as _json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from packages.core.auth import AuthService, SessionRecord, require_role
from packages.core.config import DEMO_DISCLAIMER, Settings, is_loopback_host
from packages.core.contracts import Actor, PolicyVersion, Role
from packages.core.events import MarketEvent
from packages.core.portfolio import Portfolio, Position
from packages.core.service import InvestigationService
from packages.db import notifications as notif

router = APIRouter()

SESSION_COOKIE = "veridict_session"
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class EventSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headline: str = Field(min_length=1, max_length=500)
    asset_class: str = Field(default="Equities", min_length=1, max_length=64)
    sentiment_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    source_id: str = Field(default="manual", min_length=1, max_length=128)
    timestamp: datetime | None = None


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headline: str = Field(min_length=1, max_length=500)
    asset_class: str = Field(default="Equities", min_length=1, max_length=64)
    portfolio_name: str = Field(default="Demo Book", min_length=1, max_length=128)
    positions: list[Position] = Field(default_factory=list, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=128)
    policy_version: str | None = Field(default=None, max_length=64)


class NoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2000)


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject", "request_more_evidence"]
    reason: str = Field(min_length=3, max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=128)


class ReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["exact", "re_evaluate"] = "exact"
    policy_version: str | None = Field(default=None, max_length=64)


class PolicyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=64)
    review_drop_threshold: Decimal = Field(default=Decimal("0.20"), ge=Decimal("0"), le=Decimal("1"))
    high_drop_threshold: Decimal = Field(default=Decimal("0.50"), ge=Decimal("0"), le=Decimal("1"))
    review_loss_pct_threshold: Decimal = Field(default=Decimal("15.0"), ge=Decimal("0"), le=Decimal("100"))
    high_loss_pct_threshold: Decimal = Field(default=Decimal("30.0"), ge=Decimal("0"), le=Decimal("100"))
    separation_of_duties: bool = True
    description: str = Field(default="Custom policy version", max_length=500)


def _get_auth(request: Request) -> AuthService:
    return request.app.state.auth_service


def _get_service(request: Request) -> InvestigationService:
    return request.app.state.investigation_service


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _extract_bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


def get_current_actor(request: Request) -> Actor:
    actor = _resolve_current_actor(request)
    from packages.core.structured_logging import set_log_context

    set_log_context(actor.actor_id, actor.tenant_id)
    return actor


def _resolve_current_actor(request: Request) -> Actor:
    auth = _get_auth(request)
    settings = _get_settings(request)

    bearer = _extract_bearer(request)
    if bearer:
        session: SessionRecord | None = auth.resolve_session(bearer)
        if session is None:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        return session.actor

    cookie_token = request.cookies.get(SESSION_COOKIE)
    if cookie_token:
        session = auth.resolve_session(cookie_token)
        if session is None:
            raise HTTPException(status_code=401, detail="Invalid or expired session")
        if request.method in _MUTATING_METHODS:
            csrf = request.headers.get("x-csrf-token")
            if not auth.verify_csrf(session, csrf):
                raise HTTPException(status_code=403, detail="Invalid CSRF token")
        return session.actor

    # Opt-in loopback-only bypass — strictly impossible in production.
    if settings.auth_disabled_loopback_dev and settings.env == "development":
        client_host = request.client.host if request.client else ""
        if is_loopback_host(client_host):
            return Actor(
                actor_id="dev-loopback",
                actor_type="user",
                role=Role.ADMIN,
                tenant_id="default",
                username="dev-loopback",
            )

    raise HTTPException(status_code=401, detail="Authentication required")


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict:
    auth = _get_auth(request)
    settings = _get_settings(request)
    service = _get_service(request)

    result = auth.authenticate(payload.username, payload.password)
    if result is None:
        service.audit_log.append(
            {"username": payload.username[:64], "reason": "invalid_credentials"},
            actor_type="user",
            actor_id="anonymous",
            event_type="auth.login_failed",
        )
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # Session fixation defense: revoke any pre-existing cookie session on fresh login.
    prior_cookie = request.cookies.get(SESSION_COOKIE)
    if prior_cookie:
        auth.revoke_session(prior_cookie)

    raw_token, session = result
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=(settings.env == "production"),
        max_age=settings.session_ttl_seconds,
    )
    return {
        "access_token": raw_token,
        "token_type": "bearer",  # nosec B105 -- RFC 6750 literal, not a credential
        "csrf_token": session.csrf_token,
        "actor": session.actor.model_dump(mode="json"),
        "disclaimer": DEMO_DISCLAIMER,
    }


@router.post("/auth/logout")
def logout(request: Request, response: Response) -> dict:
    auth = _get_auth(request)
    bearer = _extract_bearer(request)
    cookie_token = request.cookies.get(SESSION_COOKIE)
    if bearer:
        auth.revoke_session(bearer)
    elif cookie_token:
        session = auth.resolve_session(cookie_token)
        if session is not None:
            csrf = request.headers.get("x-csrf-token")
            if not auth.verify_csrf(session, csrf):
                raise HTTPException(status_code=403, detail="Invalid CSRF token")
            auth.revoke_session(cookie_token)
    response.delete_cookie(SESSION_COOKIE)
    return {"status": "logged_out"}


@router.get("/auth/me")
def me(actor: Actor = Depends(get_current_actor)) -> dict:
    return {"actor": actor.model_dump(mode="json"), "disclaimer": DEMO_DISCLAIMER}


@router.post("/events")
def submit_event(
    payload: EventSubmitRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        require_role(actor, Role.ANALYST)
        event = MarketEvent(
            headline=payload.headline,
            timestamp=payload.timestamp or datetime.now(timezone.utc),
            asset_class=payload.asset_class,
            sentiment_score=payload.sentiment_score,
            source_id=payload.source_id,
        )
        stored, created = service.submit_event(actor, event)
        return {
            "event": stored.model_dump(mode="json"),
            "created": created,
            "disclaimer": DEMO_DISCLAIMER,
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/investigations")
def create_investigation(
    payload: InvestigationRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        require_role(actor, Role.ANALYST)
        event = MarketEvent(
            headline=payload.headline,
            timestamp=datetime.now(timezone.utc),
            asset_class=payload.asset_class,
            sentiment_score=0.0,
        )
        portfolio = Portfolio(
            name=payload.portfolio_name,
            positions=payload.positions,
            is_fixture=True,
        )
        record = service.run_and_store_investigation(
            actor,
            event,
            portfolio,
            idempotency_key=payload.idempotency_key,
            policy_version=payload.policy_version,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
        # Include top-level report fields for API compatibility.
        return {
            **record["report"],
            "investigation_id": record["investigation_id"],
            "status": record["status"],
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/investigations")
def list_investigations(
    request: Request,
    offset: int = Query(default=0, ge=0, le=10000),
    limit: int = Query(default=50, ge=1, le=100),
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        items = service.list_investigations(actor, offset=offset, limit=limit)
        return {"items": items, "count": len(items), "disclaimer": DEMO_DISCLAIMER}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/investigations/{investigation_id}")
def get_investigation(
    investigation_id: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        return service.get_investigation(actor, investigation_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/investigations/{investigation_id}/trace")
def get_investigation_trace(
    investigation_id: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        return service.get_trace(actor, investigation_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/investigations/{investigation_id}/evidence")
def get_investigation_evidence(
    investigation_id: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        rec = service.get_investigation(actor, investigation_id)
        return {
            "investigation_id": investigation_id,
            "evidence": rec.get("evidence", []),
            "disclaimer": DEMO_DISCLAIMER,
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/investigations/{investigation_id}/notes")
def add_note(
    investigation_id: str,
    payload: NoteRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        return service.add_note(actor, investigation_id, payload.text)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/investigations/{investigation_id}/approvals")
def create_approval(
    investigation_id: str,
    payload: ApprovalRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        action = service.record_approval(
            actor,
            investigation_id,
            decision=payload.decision,
            reason=payload.reason,
            idempotency_key=payload.idempotency_key,
        )
        return action.model_dump(mode="json")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/investigations/{investigation_id}/replay")
def replay_decision(
    investigation_id: str,
    payload: ReplayRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        run = service.replay_investigation(
            actor,
            investigation_id,
            mode=payload.mode,
            policy_version=payload.policy_version,
        )
        return run.model_dump(mode="json")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/evidence/search")
def search_evidence(
    query: str = Query(min_length=1, max_length=300),
    ticker: str | None = Query(default=None, max_length=16),
    top_k: int = Query(default=3, ge=1, le=10),
    actor: Actor = Depends(get_current_actor),
) -> dict:
    try:
        require_role(actor, Role.VIEWER)
        from packages.core.retrieve import retrieve_evidence

        hits, _, citations = retrieve_evidence(query, ticker=ticker, top_k=top_k)
        return {
            "query": query,
            "results": [
                {
                    "evidence_id": c.evidence_id,
                    "chunk_id": c.chunk_id,
                    "source_id": c.source_id,
                    "title": c.title,
                    "section": c.section,
                    "locator": c.locator,
                    "content_hash": c.content_hash,
                    "url": c.url,
                    "content": hit["content"],
                    "rerank_score": hit.get("rerank_score"),
                }
                for hit, c in zip(hits, citations)
            ],
            "disclaimer": DEMO_DISCLAIMER,
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except (OSError, RuntimeError, ValueError, TimeoutError):
        raise HTTPException(status_code=503, detail="Evidence retrieval unavailable")


@router.get("/audit/verify")
def verify_audit(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        return service.verify_audit(actor).model_dump(mode="json")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/audit/events")
def list_audit_events(
    request: Request,
    offset: int = Query(default=0, ge=0, le=10000),
    limit: int = Query(default=50, ge=1, le=200),
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        # Full raw audit payloads may span tenants; restrict to ADMIN.
        require_role(actor, Role.ADMIN)
        records = service.audit_log.list_records(offset=offset, limit=limit)
        return {
            "items": [r.model_dump(mode="json") for r in records],
            "count": len(records),
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/policies")
def list_policies(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        return {
            "items": [p.model_dump(mode="json") for p in service.list_policies(actor)],
            "active_version": service.active_policy.version,
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/policies")
def create_policy(
    payload: PolicyCreateRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        policy = PolicyVersion(
            version=payload.version,
            author=actor.actor_id,
            review_drop_threshold=payload.review_drop_threshold,
            high_drop_threshold=payload.high_drop_threshold,
            review_loss_pct_threshold=payload.review_loss_pct_threshold,
            high_loss_pct_threshold=payload.high_loss_pct_threshold,
            separation_of_duties=payload.separation_of_duties,
            description=payload.description,
        )
        saved = service.register_policy(actor, policy)
        return saved.model_dump(mode="json")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/investigations/jobs", status_code=202)
def submit_investigation_job(
    payload: InvestigationRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        require_role(actor, Role.ANALYST)
        event = MarketEvent(
            headline=payload.headline,
            timestamp=datetime.now(timezone.utc),
            asset_class=payload.asset_class,
            sentiment_score=0.0,
        )
        portfolio = Portfolio(
            name=payload.portfolio_name,
            positions=payload.positions,
            is_fixture=True,
        )
        dedupe_key = payload.idempotency_key or event.idempotency_key
        corr_id = getattr(request.state, "correlation_id", None)
        job = service.jobs.submit(
            actor,
            idempotency_key=dedupe_key,
            request_payload=payload.model_dump(mode="json"),
            runner=lambda: service.run_and_store_investigation(
                actor,
                event,
                portfolio,
                idempotency_key=dedupe_key,
                policy_version=payload.policy_version,
                correlation_id=corr_id,
            ),
        )
        return {
            "job_id": job["job_id"],
            "status": job["status"],
            "result_investigation_id": job.get("result_investigation_id"),
            "disclaimer": DEMO_DISCLAIMER,
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/investigations/jobs/{job_id}")
def get_investigation_job(
    job_id: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        return service.jobs.get(actor, job_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/investigations/jobs/{job_id}/cancel")
def cancel_investigation_job(
    job_id: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    try:
        return service.jobs.cancel(actor, job_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/system/metrics")
def system_metrics(
    actor: Actor = Depends(get_current_actor),
) -> dict:
    from packages.core.metrics import METRICS

    try:
        require_role(actor, Role.ADMIN)
        return METRICS.snapshot()
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/system/costs")
def system_costs(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    service = _get_service(request)
    return service.get_cost_summary(actor)


@router.get("/system/status")
def system_status(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    from packages.core import embeddings, reranker

    service = _get_service(request)
    settings = _get_settings(request)
    require_role(actor, Role.VIEWER)
    return {
        "service": "veridict",
        "version": "0.2.0",
        "env": settings.env,
        "active_policy_version": service.active_policy.version,
        "embedding_model_loaded": embeddings.is_loaded(),
        "reranker_model_loaded": reranker.is_loaded(),
        "audit_note": "Tamper-evident SHA-256 hash chain (external checkpoints recommended).",
        "disclaimer": DEMO_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Notifications (0008): WORM event log, SSE stream, read state, watchlist.
# Cookie-only auth on SSE — tokens never appear in URLs/logs.
# ---------------------------------------------------------------------------

_log = logging.getLogger("veridict.notifications")


def _notif_actor(request: Request) -> Actor:
    """SSE/polling auth: session cookie only, never a URL token."""
    cookie = request.cookies.get(SESSION_COOKIE)
    if not cookie:
        raise HTTPException(status_code=401, detail="Session cookie required")
    auth: AuthService = _get_auth(request)
    session = auth.resolve_session(cookie)
    if session is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    from packages.core.structured_logging import set_log_context

    set_log_context(session.actor.actor_id, session.actor.tenant_id)
    return session.actor


def _parse_cursor(raw: str | None) -> tuple[str, str] | None:
    if not raw or "|" not in raw:
        return None
    ts, _, eid = raw.partition("|")
    return (ts, eid) if ts and eid else None


def _cursor_of(ev: dict) -> str:
    return f"{ev['created_at']}|{ev['event_id']}"


@router.get("/events")
def list_events(
    request: Request,
    since: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    actor: Actor = Depends(get_current_actor),
) -> dict:
    items = notif.list_notifications(actor, since=_parse_cursor(since), limit=limit)
    return {"items": items, "next_cursor": _cursor_of(items[-1]) if items else None}


@router.get("/events/unread-count")
def events_unread_count(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    return {"unread": notif.unread_count(actor)}


@router.post("/events/{event_id}/read", status_code=204)
def mark_event_read(
    event_id: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> Response:
    notif.mark_read(actor, event_id)
    return Response(status_code=204)


@router.post("/events/read-all")
def mark_all_events_read(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    return {"marked": notif.mark_all_read(actor)}


@router.delete("/events/read-state", status_code=204)
def dismiss_events(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> Response:
    notif.dismiss(actor)
    return Response(status_code=204)


@router.get("/events/stream")
async def events_stream(
    request: Request,
    since: str | None = Query(default=None),
) -> StreamingResponse:
    actor = _notif_actor(request)
    cursor = _parse_cursor(
        request.headers.get("last-event-id") or since
    )

    async def gen():
        nonlocal cursor
        idle = 0
        try:
            while True:
                if await request.is_disconnected():
                    return
                try:
                    items = await asyncio.to_thread(
                        notif.list_notifications, actor,
                        since=cursor, limit=100,
                    )
                except Exception:  # noqa: BLE001 -- fail-open delivery
                    _log.warning("notification poll failed", exc_info=True)
                    items = []
                for ev in items:
                    cursor = (_cursor_of(ev).split("|", 1)[0], ev["event_id"])
                    # stable composite cursor: created_at|event_id
                    yield (
                        f"id: {_cursor_of(ev)}\n"
                        f"event: notification\n"
                        f"data: {_json.dumps(ev, default=str)}\n\n"
                    )
                    idle = 0
                if not items:
                    idle += 1
                    if idle % 5 == 0:
                        yield ": heartbeat\n\n"
                await asyncio.sleep(2.0)
        except Exception:  # noqa: BLE001 -- fail-open delivery boundary
            # Delivery failure never affects investigations.
            _log.warning("notification stream ended", exc_info=True)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


class WatchlistRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issuer_ticker: str = Field(min_length=1, max_length=32)


@router.get("/watchlist")
def get_watchlist(
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    return {"items": notif.list_watchlist(actor)}


@router.post("/watchlist", status_code=201)
def add_watchlist(
    payload: WatchlistRequest,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    try:
        return notif.add_watchlist(actor, payload.issuer_ticker)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.delete("/watchlist/{watch_id}", status_code=204)
def remove_watchlist(
    watch_id: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> Response:
    if not notif.remove_watchlist(actor, watch_id):
        raise HTTPException(status_code=404, detail="Watchlist entry not found")
    return Response(status_code=204)


@router.get("/filings/{ticker}")
def issuer_filings(
    ticker: str,
    request: Request,
    actor: Actor = Depends(get_current_actor),
) -> dict:
    """Real cached EDGAR filings for an issuer dossier (metadata ticker match)."""
    from packages.db.connection import pooled_connection

    t = ticker.strip().upper()
    with pooled_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT source_id, title, url, published_at, metadata
            FROM documents
            WHERE source_type = 'sec_10k'
              AND upper(metadata->>'ticker') = %s
            ORDER BY published_at DESC NULLS LAST
            LIMIT 20
            """,
            (t,),
        )
        rows = cur.fetchall()
    return {
        "issuer": t,
        "filings": [
            {
                "source_id": r[0], "title": r[1], "url": r[2],
                "published_at": r[3].isoformat() if r[3] else None,
                "accession": (r[4] or {}).get("accession"),
                "form": (r[4] or {}).get("form"),
            }
            for r in rows
        ],
    }
