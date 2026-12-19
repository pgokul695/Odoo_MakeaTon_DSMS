# Scheduling & Recovery Benchmarks

- **Route-Aware Optimization**: Reuses Phase 5.1 `OrToolsVrpSolver` and `GeographicFallbackRoutingProvider` / `OsrmRoutingProvider` (`docs/optimization-benchmarks.md`).
- **Observed Solver Latency**: `1.35 ms` (1 vehicle), `11.06 ms` (3 vehicles), `803.79 ms` (6 vehicles, `22.7%` deadhead reduction vs greedy), `202.73 ms` (18-vehicle FirstGear fleet, `72/72` served), and `1760.37 ms` (50 vehicles, `150/150` served), with `0` constraint violations across all runs.
- **Transactional Concurrency**: PostgreSQL `btree_gist` `ExcludeConstraint` + advisory locks enforce single-winner booking outcomes under concurrent slot and final-entitlement contention.
