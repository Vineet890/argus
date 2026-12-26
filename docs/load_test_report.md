# VERIDICT Load Test Report

- Host: `http://127.0.0.1:8000`
- Users: 30 (spawn 10.0/s)
- Duration: 60s (elapsed 62.4s)
- Total requests: 1248
- Throughput: 20.01 req/s
- Error rate: 0.0% (0 failures)

## Per-endpoint latency

| Endpoint | Requests | Failures | Fail% | RPS | Avg ms | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|---|---|---|---|
| events.unread-count | 476 | 0 | 0.0 | 7.94 | 58.0 | 12 | 39 | 1500 | 2528.371399967 |
| investigations.list | 458 | 0 | 0.0 | 7.64 | 20.9 | 18 | 36 | 83 | 113.4785000467673 |
| investigations.detail | 304 | 0 | 0.0 | 5.07 | 23.5 | 20 | 37 | 93 | 102.70160005893558 |
| investigations.list.warmup | 10 | 0 | 0.0 | 0.17 | 481.9 | 480 | 510 | 510 | 512.7376000164077 |

## Infrastructure

- DB pool max active observed: 2.0 (samples: 119)
- Redis cache hits: 463, misses: 13

## Recommendations

- Headroom remains at this load — the next constraint is likely Postgres max_connections=20 or single-process uvicorn workers; scale horizontally before raising pool size further.
- Redis cache hit rate 97.3% on notification reads (463 hits / 476 gets) — TTL invalidation is working; consider longer TTLs if hit rate < 80% under load.
