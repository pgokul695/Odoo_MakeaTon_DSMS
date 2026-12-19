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

## Large-Dataset Scalability Benchmarks (`scale-test-school`)

Measured via `scripts/benchmark_scale.py` against the opt-in `scale_seed` school (`scale-test-school`: 2,000 learners, 1,000 parents, 50 instructors, 75 vehicles, 3,000 enquiries, 2,500 enrollments, 20,000 scheduled lessons, 5,000 invoices, 8,000 payments, 10,000 notifications):

| Operation | Median (p50) | p95 | Total Matched | Returned |
| --- | --- | --- | --- | --- |
| `GET /learners/paged?page=1&page_size=25` | 124.34 ms | 169.89 ms | 2,000 | 25 |
| `GET /learners/paged?page=40&page_size=25` | 161.73 ms | 187.89 ms | 2,000 | 25 |
| `GET /learners/paged?q=1850` | 93.99 ms | 128.22 ms | 1 | 1 |
| `GET /enquiries?page=1&page_size=25` | 48.32 ms | 77.47 ms | 3,000 | 25 |
| `GET /enrollments/paged?page=1&page_size=25` | 98.89 ms | 197.25 ms | 2,500 | 25 |
| `GET /lessons/paged?page=1&page_size=25` | 64.00 ms | 223.25 ms | 20,000 | 25 |
| `GET /lessons/paged?page=400&page_size=25` | 115.44 ms | 158.33 ms | 20,000 | 25 |
| `GET /lessons/paged?q=19500` | 55.08 ms | 150.85 ms | 1 | 1 |
| `GET /invoices/paged?payment_status=overdue&page=1` | 68.34 ms | 91.49 ms | 1,664 | 25 |
| `GET /payments/paged?page=1&page_size=25` | 48.93 ms | 88.67 ms | 8,000 | 25 |
| `GET /notifications/paged?page=1&page_size=25` | 66.44 ms | 89.34 ms | 10,000 | 25 |

PostgreSQL `EXPLAIN ANALYZE` on 20,000 `scheduled_lessons` (`ORDER BY planned_start_at DESC, id DESC LIMIT 25 OFFSET 5000`):
- `Limit`: `actual time=7.521..7.626 rows=25.00 loops=1` (`Incremental Sort`, Peak Memory: `29kB`).
