# Fleet Route Optimization Foundation

## Problem Formulation
The route optimizer models daily driving school dispatch as a **Heterogeneous Vehicle Routing Problem with Time Windows (VRPTW)** and resource constraints (`backend/app/optimization/`):

- **Requests (`TrainingRequestInput`)**: Pick-up coordinates, optional drop-off coordinates (defaulting to pick-up with `dropoff_estimated=True` when omitted), earliest/latest start window, duration, required vehicle category (`car` / `two_wheeler`), required instructor qualification, optional preferred instructor / familiar vehicle, and optional `locked` reservation pins.
- **Resources (`FleetResourceInput`)**: Vehicle ID, category, operational availability, depot/start coordinates, assigned instructor qualifications, recurring shift intervals, unavailability/leave intervals, mandatory break windows, and turnaround buffer (`5` min default).

## Hard Constraints (`validator.py`)
Every candidate solution is independently verified for:
1. Vehicle operational availability (`operational_ok=True`).
2. Vehicle category and instructor qualification compatibility.
3. Learner time-window bounds and instructor shift/unavailability boundaries.
4. Mandatory break placement without overlapping lessons.
5. Asymmetric temporal travel feasibility (`prev_end + turnaround_buffer + ceil(duration_s / 60) <= next_start`).
6. Zero overlapping lessons per learner, instructor, and vehicle.
7. Exact preservation of `locked` activities.

## Selected Algorithms (`solvers.py`)
1. **`OrToolsVrpSolver` (`ortools_gls`)**: Google OR-Tools Routing (`PATH_CHEAPEST_ARC` + `GUIDED_LOCAL_SEARCH`) with asymmetric travel transits, time dimensions, break intervals, `VehicleVar.SetValues` compatibility, disjunction penalties, and bounded `time_limit_ms`. If cross-vehicle split-shift or learner overlaps trigger a post-solve violation, it repairs cleanly via `GreedyInsertionSolver`.
2. **`GreedyInsertionSolver` (`greedy`)**: Deterministic cheapest-feasible-insertion heuristic evaluating all feasible `(vehicle, position)` slots.
3. **`NaiveBaselineSolver` (`naive`)**: Chronological non-geographic ordering baseline for benchmarking.

## Objective Hierarchy (`SolverConfig`)
1. Unserved request penalty (`1,000,000` per unserved request)
2. Locked-booking disruption penalty (`500,000`)
3. Deadheading distance (`1` per meter) and duration (`20` per minute)
4. Avoidable idle time (`5` per minute)
5. Instructor/vehicle preference violations (`150`) and workload imbalance (`10`)

## Future Phase 6 Dynamic Reoptimization
`TrainingRequestInput` already accepts `locked`, `locked_vehicle_id`, `locked_instructor_id`, and `locked_start_min` so Phase 6 can freeze in-progress/confirmed lessons and reoptimize remaining slots after breakdowns, instructor absences, cancellations, or urgent bookings.
