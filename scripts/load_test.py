"""Locust load-test harness for VERIDICT capacity planning.

Simulates the analyst workflow against a live API:
  GET /investigations, GET /events/unread-count, GET /investigations/{id},
  POST /investigations/{id}/approvals (when approval IDs are supplied).

Configuration (env):
  VERIDICT_LOAD_TEST_HOST               default http://127.0.0.1:8000
  VERIDICT_LOAD_TEST_USERS              default 50
  VERIDICT_LOAD_TEST_SPAWN_RATE          default 5
  VERIDICT_LOAD_TEST_DURATION_SECONDS   default 120
  VERIDICT_LOAD_TEST_USERNAME/_PASSWORD analyst credentials
  VERIDICT_LOAD_TEST_TOKEN              bearer token (skips login)
  VERIDICT_LOAD_TEST_APPROVER_TOKEN     approver bearer token
  VERIDICT_LOAD_TEST_APPROVAL_IDS       comma-separated investigation ids

Usage:
  uv run python scripts/load_test.py                 # headless run + JSON stats
  uv run python scripts/generate_load_report.py      # markdown report
"""

from __future__ import annotations

import itertools
import json
import os
import threading
import time
import urllib.request
from typing import Any

HOST = os.getenv("VERIDICT_LOAD_TEST_HOST", "http://127.0.0.1:8000").rstrip("/")
USERS = int(os.getenv("VERIDICT_LOAD_TEST_USERS", "50"))
SPAWN_RATE = float(os.getenv("VERIDICT_LOAD_TEST_SPAWN_RATE", "5"))
DURATION = int(os.getenv("VERIDICT_LOAD_TEST_DURATION_SECONDS", "120"))


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _make_user_class():
    from locust import HttpUser, between, task

    class _Analyst(HttpUser):
        wait_time = between(0.5, 2.0)
        investigation_ids: list[str] = []
        _token_counter = itertools.count()

        def on_start(self) -> None:
            pool = [
                t.strip() for t in
                _env("VERIDICT_LOAD_TEST_TOKENS").split(",") if t.strip()
            ]
            token = ""
            if pool:
                # Distinct sessions per user avoid touch_session row-lock
                # convoys that would distort latency measurements.
                token = pool[next(type(self)._token_counter) % len(pool)]
            else:
                token = _env("VERIDICT_LOAD_TEST_TOKEN")
            user = _env("VERIDICT_LOAD_TEST_USERNAME")
            pw = _env(
                "VERIDICT_LOAD_TEST_PASSWORD",
                _env("VERIDICT_DEV_PASSWORD", ""),
            )
            if not token and user and pw:
                resp = self.client.post(
                    "/auth/login", json={"username": user, "password": pw},
                    name="auth.login",
                )
                if resp.status_code == 200:
                    token = resp.json().get("access_token", "")
            self.token = token
            self.headers = {"Authorization": f"Bearer {token}"}
            if not type(self).investigation_ids:
                r = self.client.get(
                    "/investigations?limit=50", headers=self.headers,
                    name="investigations.list.warmup",
                )
                if r.status_code == 200:
                    type(self).investigation_ids = [
                        i.get("investigation_id")
                        for i in r.json().get("items", r.json() if isinstance(r.json(), list) else [])
                        if isinstance(i, dict) and i.get("investigation_id")
                    ][:50]

        @task(3)
        def unread_count(self) -> None:
            self.client.get(
                "/events/unread-count", headers=self.headers,
                name="events.unread-count",
            )

        @task(3)
        def list_investigations(self) -> None:
            self.client.get(
                "/investigations?limit=50", headers=self.headers,
                name="investigations.list",
            )

        @task(2)
        def investigation_detail(self) -> None:
            ids = type(self).investigation_ids
            if ids:
                iid = ids[int(time.time() * 1000) % len(ids)]
                self.client.get(
                    f"/investigations/{iid}", headers=self.headers,
                    name="investigations.detail",
                )

        @task(1)
        def approval(self) -> None:
            ids = _env("VERIDICT_LOAD_TEST_APPROVAL_IDS").split(",")
            ids = [i.strip() for i in ids if i.strip()]
            token = _env("VERIDICT_LOAD_TEST_APPROVER_TOKEN")
            if not ids or not token:
                return
            iid = ids[int(time.time() * 1000) % len(ids)]
            self.client.post(
                f"/investigations/{iid}/approvals",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "decision": "approve",
                    "reason": "load-test approval",
                    "idempotency_key": f"lt-{iid}-{int(time.time()*1000)}",
                },
                name="approvals.create",
            )

    return _Analyst


def _scrape_metrics(host: str) -> dict[str, float]:
    """Parse the Prometheus text endpoint for pool/cache gauges."""
    out: dict[str, float] = {}
    try:
        with urllib.request.urlopen(f"{host}/metrics", timeout=5) as resp:
            for line in resp.read().decode().splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                for prefix, key in (
                    ("db_pool_active_connections", "db_pool_active"),
                    ("redis_cache_hits_total", "redis_hits"),
                    ("redis_cache_misses_total", "redis_misses"),
                ):
                    if line.startswith(prefix):
                        try:
                            val = float(line.rsplit(" ", 1)[-1])
                            out[key] = out.get(key, 0.0) + val
                        except ValueError:
                            pass
    except Exception:  # noqa: BLE001 -- metrics scrape is best-effort
        pass
    return out


def _pool_sampler(host: str, stop: threading.Event,
                  samples: list[float]) -> None:
    while not stop.is_set():
        m = _scrape_metrics(host)
        if "db_pool_active" in m:
            samples.append(m["db_pool_active"])
        stop.wait(0.5)


def run_load_test(
    *,
    users: int = USERS,
    spawn_rate: float = SPAWN_RATE,
    duration: int = DURATION,
    host: str = HOST,
) -> dict[str, Any]:
    """Run a headless Locust session; returns stats + scraped metrics."""
    from locust.env import Environment

    user_class = _make_user_class()
    env = Environment(user_classes=[user_class], host=host)
    runner = env.create_local_runner()

    stop_flag = threading.Event()
    pool_samples: list[float] = []
    sampler = threading.Thread(
        target=_pool_sampler, args=(host, stop_flag, pool_samples),
        daemon=True,
    )
    sampler.start()

    started = time.monotonic()
    runner.start(users, spawn_rate=spawn_rate)
    time.sleep(duration)
    runner.stop()
    # let in-flight requests drain briefly
    time.sleep(2)
    elapsed = time.monotonic() - started
    stop_flag.set()
    sampler.join(timeout=3)

    entries = []
    total_req = total_fail = 0
    for entry in env.stats.entries.values():
        if entry.num_requests == 0:
            continue
        total_req += entry.num_requests
        total_fail += entry.num_failures
        entries.append({
            "name": entry.name,
            "method": entry.method,
            "requests": entry.num_requests,
            "failures": entry.num_failures,
            "fail_ratio": round(entry.fail_ratio * 100, 2),
            "rps": round(entry.total_rps, 2),
            "avg_ms": round(entry.avg_response_time, 1),
            "p50_ms": entry.get_response_time_percentile(0.50),
            "p95_ms": entry.get_response_time_percentile(0.95),
            "p99_ms": entry.get_response_time_percentile(0.99),
            "max_ms": entry.max_response_time,
        })
    entries.sort(key=lambda e: -e["requests"])

    metrics = _scrape_metrics(host)
    return {
        "config": {
            "host": host, "users": users, "spawn_rate": spawn_rate,
            "duration_seconds": duration,
        },
        "elapsed_seconds": round(elapsed, 1),
        "total_requests": total_req,
        "total_failures": total_fail,
        "error_rate_pct": round(
            (total_fail / total_req * 100) if total_req else 0.0, 2),
        "throughput_rps": round(total_req / elapsed, 2) if elapsed else 0.0,
        "endpoints": entries,
        "db_pool": {
            "max_active_observed": max(pool_samples) if pool_samples else None,
            "samples": len(pool_samples),
        },
        "redis": metrics,
    }


def main() -> None:
    result = run_load_test()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
