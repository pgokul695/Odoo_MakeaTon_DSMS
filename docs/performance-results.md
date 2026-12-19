# Performance Benchmark Results (Phase 9)

Measured natively on Linux (`Python 3.13`, `PostgreSQL 18` local socket, `FastAPI TestClient`, seeded `firstgear` demo school with 12 cars, 6 scooters, 10 instructors) via `scripts/benchmark_phase9.py`.

## API Endpoint Latencies (10 iterations each)

| Operation | Median (p50) | p95 |
| --- | --- | --- |
| `GET /health` (includes `SELECT 1`) | 5.35 ms | 254.92 ms (cold pool) |
| `GET /api/v1/workspace` | 14.86 ms | 31.57 ms |
| `GET /api/v1/schools/{id}/users` | 4.91 ms | 7.47 ms |
| `GET /api/v1/schools/{id}/search?q=firstgear` | 4.84 ms | 5.89 ms |
| `GET /api/v1/schools/{id}/analytics/overview` | 33.90 ms | 82.77 ms |
| `GET /api/v1/schools/{id}/analytics/capacity-planning` | 18.98 ms | 24.81 ms |
| `GET /api/v1/schools/{id}/lessons` | 10.88 ms | 15.07 ms |

## Fleet Route Optimization Benchmarks (Estimated Routing Matrix)

| Scenario | Solver | Served | Unserved | Est. Deadhead | Solver Time | Matrix Time |
| --- | --- | --- | --- | --- | --- | --- |
| Medium fleet (6v / 18r) | `naive` | 14 | 4 | 86.73 km (185.8 min) | 1.66 ms | 14.83 ms |
| Medium fleet (6v / 18r) | `greedy` | 14 | 4 | 26.05 km (56.9 min) | 8.68 ms | 9.74 ms |
| Medium fleet (6v / 18r) | `ortools_gls` | 14 | 4 | 25.53 km (55.8 min) | 805.66 ms | 10.63 ms |
| FirstGear fleet (18v / 72r) | `naive` | 43 | 29 | 312.45 km (701.4 min) | 13.51 ms | 132.33 ms |
| FirstGear fleet (18v / 72r) | `greedy` | 72 | 0 | 155.57 km (357.4 min) | 99.63 ms | 116.43 ms |
| FirstGear fleet (18v / 72r) | `ortools_gls` | 72 | 0 | 155.57 km (357.4 min) | 112.05 ms | 121.82 ms |

> Note: Deadhead distances and durations are **estimated** using the configured routing matrix provider (`GeographicFallbackRoutingProvider` when `OSRM_BASE_URL` is unset), not measured GPS odometer telemetry.
