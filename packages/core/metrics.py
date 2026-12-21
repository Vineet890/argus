"""Lightweight, bounded, thread-safe in-process metrics (no Prometheus container needed)."""

from __future__ import annotations

import threading
from collections import deque
from typing import Any


class MetricsRegistry:
    def __init__(self, max_samples: int = 200) -> None:
        self._lock = threading.Lock()
        self._max_samples = max_samples
        self._counters: dict[str, int] = {}
        self._latencies_ms: dict[str, deque[float]] = {}

    def inc(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + amount

    def observe_ms(self, name: str, value_ms: float) -> None:
        with self._lock:
            bucket = self._latencies_ms.get(name)
            if bucket is None:
                bucket = deque(maxlen=self._max_samples)
                self._latencies_ms[name] = bucket
            bucket.append(round(float(value_ms), 2))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            counters = dict(sorted(self._counters.items()))
            latencies: dict[str, dict[str, float]] = {}
            for name, samples in sorted(self._latencies_ms.items()):
                if not samples:
                    continue
                ordered = sorted(samples)
                n = len(ordered)
                latencies[name] = {
                    "count": float(n),
                    "p50_ms": ordered[min(n - 1, int(0.50 * n))],
                    "p95_ms": ordered[min(n - 1, int(0.95 * n))],
                    "max_ms": ordered[-1],
                }
        return {"counters": counters, "latencies": latencies}

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._latencies_ms.clear()


METRICS = MetricsRegistry()
