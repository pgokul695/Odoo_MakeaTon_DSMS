# Route Optimization Benchmarks

All benchmarks below were executed deterministically (`seed=42`, `GeographicFallbackRoutingProvider`, `backend/app/optimization/benchmarks.py`) on the local host without mocking.

| Scenario | Fleet / Req | Solver | Served | Violations | Deadhead km | Idle min | Solver ms | Matrix ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Single vehicle | 1 / 5 | `naive` | 4/5 | 0 | 41.40 | 511 | 0.83 | 1.02 |
| Single vehicle | 1 / 5 | `greedy` | 5/5 | 0 | 42.13 | 415 | 2.74 | 0.67 |
| Single vehicle | 1 / 5 | `ortools_gls` | 5/5 | 0 | 42.13 | 415 | 1.35 | 0.14 |
| Small fleet | 3 / 14 | `naive` | 6/14 | 0 | 40.94 | 680 | 1.46 | 10.62 |
| Small fleet | 3 / 14 | `greedy` | 11/14 | 0 | 62.12 | 1127 | 6.16 | 6.61 |
| Small fleet | 3 / 14 | `ortools_gls` | 11/14 | 0 | 62.12 | 1127 | 11.06 | 2.37 |
| Medium fleet | 6 / 28 | `naive` | 19/28 | 0 | 119.46 | 2914 | 6.87 | 38.82 |
| Medium fleet | 6 / 28 | `greedy` | 21/28 | 0 | 57.15 | 2384 | 30.72 | 41.67 |
| Medium fleet | 6 / 28 | `ortools_gls` | 21/28 | 0 | 44.15 | 2968 | 803.79 | 42.32 |
| FirstGear fleet | 18 / 72 | `naive` | 43/72 | 0 | 312.45 | 3550 | 22.50 | 277.89 |
| FirstGear fleet | 18 / 72 | `greedy` | 72/72 | 0 | 155.57 | 6884 | 200.39 | 219.58 |
| FirstGear fleet | 18 / 72 | `ortools_gls` | 72/72 | 0 | 155.57 | 6884 | 202.73 | 268.42 |
| Larger fleet | 50 / 150 | `naive` | 131/150 | 0 | 880.96 | 18744 | 128.84 | 1241.98 |
| Larger fleet | 50 / 150 | `greedy` | 150/150 | 0 | 238.54 | 13346 | 1214.07 | 1203.13 |
| Larger fleet | 50 / 150 | `ortools_gls` | 150/150 | 0 | 238.54 | 13346 | 1760.37 | 1211.69 |

## Key Observations
- **Feasibility & Coverage**: Both `greedy` and `ortools_gls` achieved **0 constraint violations** across every scenario and served **100%** of requests on the 18-vehicle (`72/72`) and 50-vehicle (`150/150`) fleets, whereas `naive` dropped 29 and 19 requests respectively.
- **Deadhead Reduction**: On the 6-vehicle scenario, `ortools_gls` reduced deadheading to `44.15 km` (**22.7% lower** than `greedy` at `57.15 km`, and **63.0% lower** than `naive` at `119.46 km`). On the 18-vehicle and 50-vehicle fleets, deadhead per served request dropped from `7.27 km` (`naive`) to `2.16 km` (`greedy` / `ortools_gls`), and `6.72 km` (`naive`) to `1.59 km` (`greedy` / `ortools_gls`).
- **Latency**: All small, FirstGear (18-vehicle), and 50-vehicle runs completed well within the configured execution budgets (`< 205 ms` for 18 vehicles, `< 1.8 s` for 50 vehicles).
- **Limitations**: Local benchmarks use the deterministic geographic-circuity fallback (`is_approximate=True`); live road-network travel times require configuring a self-hosted OSRM server (`OSRM_BASE_URL`).
