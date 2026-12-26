"""OpenTelemetry wiring: tracer provider, OTLP/console export, instrumentation.

Fail-open by design: any import or export failure leaves tracing as a
no-op. ``VERIDICT_OTEL_ENDPOINT`` selects OTLP/gRPC export; unset means
console export in development and disabled in production.
"""

from __future__ import annotations

import os
from typing import Any

_configured = False


def _endpoint() -> str | None:
    raw = os.getenv("VERIDICT_OTEL_ENDPOINT", "").strip()
    return raw or None


def setup_tracing(env: str) -> bool:
    """Configure the global tracer provider once. Returns True if active."""
    global _configured
    if _configured:
        return True
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            ConsoleSpanExporter,
        )

        provider = TracerProvider(
            resource=Resource.create({"service.name": "veridict"})
        )
        endpoint = _endpoint()
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                    OTLPSpanExporter,
                )

                exporter = OTLPSpanExporter(endpoint=endpoint)
            except Exception:  # noqa: BLE001
                exporter = ConsoleSpanExporter()
        elif env == "development":
            exporter = ConsoleSpanExporter()
        else:
            trace.set_tracer_provider(provider)
            _configured = True
            return False
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _configured = True
        return True
    except Exception:  # noqa: BLE001 -- telemetry must never break startup
        return False


def instrument_app(app: Any) -> None:
    """Auto-instrument FastAPI routes and psycopg queries (fail-open)."""
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor

        FastAPIInstrumentor.instrument_app(app)
        PsycopgInstrumentor().instrument()
    except Exception:  # noqa: BLE001 -- instrumentation is best-effort
        pass


def tracer() -> Any:
    """Return a no-op-safe tracer (works even if SDK setup was skipped)."""
    try:
        from opentelemetry import trace

        return trace.get_tracer("veridict")
    except Exception:  # noqa: BLE001
        return None
