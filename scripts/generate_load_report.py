"""Run the load test and write a markdown capacity report.

Usage:
  uv run python scripts/generate_load_report.py
  VERIDICT_LOAD_TEST_USERS=30 VERIDICT_LOAD_TEST_DURATION_SECONDS=60 \
      uv run python scripts/generate_load_report.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.load_test import run_load_test  # noqa: E402

REPORT_PATH = Path("docs/load_test_report.md")


def _recommendations(result: dict) -> list[str]:
    recs: list[str] = []
    cfg = result["config"]
    users = cfg["users"]
    err = result["error_rate_pct"]
    pool_max = (result["db_pool"].get("max_active_observed") or 0)
    p95s = [e["p95_ms"] for e in result["endpoints"] if e["requests"] > 20]
    worst_p95 = max(p95s) if p95s else 0

    if err > 1.0:
        recs.append(
            f"Error rate {err}% exceeds 1% — investigate failure modes "
            "before adding capacity (likely pool exhaustion or timeouts)."
        )
    if pool_max >= 4:
        recs.append(
            f"db_pool_active_connections peaked at {pool_max} against "
            f"db_pool_size=4 — the pool is the bottleneck at {users} users. "
            "Increase VERIDICT_DB_POOL_SIZE (e.g. 10) and ensure Postgres "
            "max_connections has headroom (currently 20)."
        )
    if worst_p95 > 500:
        recs.append(
            f"Worst endpoint p95 is {worst_p95}ms (>500ms target). Consider "
            "raising db_pool_size, enabling Redis caching on more read "
            "paths, or adding read replicas for list endpoints."
        )
    if users >= 30 and err < 1.0 and worst_p95 <= 500:
        recs.append(
            "Headroom remains at this load — the next constraint is likely "
            "Postgres max_connections=20 or single-process uvicorn workers; "
            "scale horizontally before raising pool size further."
        )
    redis = result.get("redis", {})
    hits = redis.get("redis_hits", 0.0)
    misses = redis.get("redis_misses", 0.0)
    total = hits + misses
    if total > 0:
        rate = hits / total * 100
        recs.append(
            f"Redis cache hit rate {rate:.1f}% on notification reads "
            f"({int(hits)} hits / {int(total)} gets) — TTL invalidation is "
            "working; consider longer TTLs if hit rate < 80% under load."
        )
    if not recs:
        recs.append("No bottlenecks detected at this load level.")
    return recs


def main() -> None:
    result = run_load_test()
    cfg = result["config"]
    lines = [
        "# VERIDICT Load Test Report",
        "",
        f"- Host: `{cfg['host']}`",
        f"- Users: {cfg['users']} (spawn {cfg['spawn_rate']}/s)",
        f"- Duration: {cfg['duration_seconds']}s "
        f"(elapsed {result['elapsed_seconds']}s)",
        f"- Total requests: {result['total_requests']}",
        f"- Throughput: {result['throughput_rps']} req/s",
        f"- Error rate: {result['error_rate_pct']}% "
        f"({result['total_failures']} failures)",
        "",
        "## Per-endpoint latency",
        "",
        "| Endpoint | Requests | Failures | Fail% | RPS | Avg ms | p50 | p95 | p99 | Max |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for e in result["endpoints"]:
        lines.append(
            f"| {e['name']} | {e['requests']} | {e['failures']} | "
            f"{e['fail_ratio']} | {e['rps']} | {e['avg_ms']} | {e['p50_ms']} | "
            f"{e['p95_ms']} | {e['p99_ms']} | {e['max_ms']} |"
        )
    pool = result["db_pool"]
    lines += [
        "",
        "## Infrastructure",
        "",
        f"- DB pool max active observed: "
        f"{pool.get('max_active_observed')} (samples: {pool.get('samples')})",
        f"- Redis cache hits: {result['redis'].get('redis_hits', 0):.0f}, "
        f"misses: {result['redis'].get('redis_misses', 0):.0f}",
        "",
        "## Recommendations",
        "",
    ]
    lines += [f"- {r}" for r in _recommendations(result)]
    lines.append("")

    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"report written to {REPORT_PATH}")
    print(json_summary(result))


def json_summary(result: dict) -> str:
    import json

    return json.dumps({
        "users": result["config"]["users"],
        "duration": result["config"]["duration_seconds"],
        "requests": result["total_requests"],
        "error_rate_pct": result["error_rate_pct"],
        "throughput_rps": result["throughput_rps"],
        "pool_max_active": result["db_pool"].get("max_active_observed"),
        "redis_hits": result["redis"].get("redis_hits"),
        "redis_misses": result["redis"].get("redis_misses"),
        "worst_p95_ms": max(
            (e["p95_ms"] for e in result["endpoints"]), default=0),
    }, indent=2)


if __name__ == "__main__":
    main()
