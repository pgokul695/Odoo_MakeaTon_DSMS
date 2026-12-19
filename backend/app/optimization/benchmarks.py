from dataclasses import dataclass
import random

from app.integrations.routing import CachedRoutingService, GeographicFallbackRoutingProvider
from app.optimization.models import (
    FleetResourceInput,
    SolverConfig,
    TrainingRequestInput,
)
from app.optimization.solvers import solve_fleet_routes


@dataclass(frozen=True)
class BenchmarkScenarioResult:
    scenario_name: str
    fleet_size: int
    request_count: int
    solver_name: str
    served_count: int
    unserved_count: int
    constraint_violations_count: int
    deadhead_km: float
    deadhead_minutes: float
    idle_minutes: int
    occupied_training_minutes: int
    fleet_utilization_pct: float
    solver_ms: float
    matrix_ms: float


def generate_synthetic_workload(
    fleet_size: int,
    request_count: int,
    seed: int = 42,
    center_lat: float = 9.9312,
    center_lon: float = 76.2673,
) -> tuple[list[TrainingRequestInput], list[FleetResourceInput]]:
    """
    Deterministic clustered workload around a configurable urban center
    with mixed cars (70%) and two-wheelers (30%), split morning/evening shifts,
    and realistic time windows.
    """
    rng = random.Random(seed + fleet_size * 100 + request_count)
    clusters = [
        (center_lat + 0.025, center_lon + 0.020),
        (center_lat - 0.020, center_lon + 0.030),
        (center_lat + 0.015, center_lon - 0.025),
        (center_lat - 0.025, center_lon - 0.018),
    ]

    resources: list[FleetResourceInput] = []
    for i in range(fleet_size):
        is_scooter = (i % 10) >= 7
        cat = "two_wheeler" if is_scooter else "car"
        qual = "instructor_two_wheeler" if is_scooter else "instructor_lmv"
        c_lat, c_lon = clusters[i % len(clusters)]
        resources.append(
            FleetResourceInput(
                vehicle_id=f"veh-{i + 1}",
                fleet_code=f"BM-{'SC' if is_scooter else 'CAR'}-{i + 1:03d}",
                vehicle_category=cat,
                start_lat=round(c_lat + rng.uniform(-0.006, 0.006), 6),
                start_lon=round(c_lon + rng.uniform(-0.006, 0.006), 6),
                instructor_id=f"inst-{i + 1}",
                instructor_name=f"Instructor {i + 1}",
                instructor_qualifications=(qual,),
                shift_intervals=((360, 600), (960, 1200)),
                mandatory_breaks=((480, 510, 15),),
                operational_ok=True,
                turnaround_buffer_min=5,
            )
        )

    requests: list[TrainingRequestInput] = []
    for j in range(request_count):
        is_scooter = (j % 10) >= 7
        cat = "two_wheeler" if is_scooter else "car"
        qual = "instructor_two_wheeler" if is_scooter else "instructor_lmv"
        c_lat, c_lon = clusters[rng.randrange(len(clusters))]
        morning = (j % 2) == 0
        earliest = rng.choice([360, 390, 420, 465, 510]) if morning else rng.choice([960, 990, 1020, 1065, 1110])
        latest = earliest + rng.choice([60, 90, 120])
        dur = 30 if is_scooter else 45
        p_lat = round(c_lat + rng.uniform(-0.015, 0.015), 6)
        p_lon = round(c_lon + rng.uniform(-0.015, 0.015), 6)
        requests.append(
            TrainingRequestInput(
                request_id=f"req-{j + 1}",
                learner_id=f"learner-{j + 1}",
                pickup_lat=p_lat,
                pickup_lon=p_lon,
                earliest_start_min=earliest,
                latest_start_min=latest,
                duration_minutes=dur,
                vehicle_category=cat,
                required_qualification=qual,
            )
        )
    return requests, resources


def run_benchmark_suite(
    scenarios: list[tuple[str, int, int, int]] | None = None,
    solvers: tuple[str, ...] = ("naive", "greedy", "ortools_gls"),
    seed: int = 42,
) -> list[BenchmarkScenarioResult]:
    """
    Runs comparable benchmarks across solvers using identical synthetic workloads
    and execution budgets. Scenarios: (name, fleet_size, request_count, time_limit_ms).
    """
    if scenarios is None:
        scenarios = [
            ("Single vehicle", 1, 5, 400),
            ("Small fleet", 3, 14, 500),
            ("Medium fleet", 6, 28, 1000),
            ("FirstGear fleet", 18, 72, 1500),
        ]

    results: list[BenchmarkScenarioResult] = []
    for name, fsize, rcount, budget_ms in scenarios:
        requests, resources = generate_synthetic_workload(fsize, rcount, seed=seed)
        for s_name in solvers:
            routing_service = CachedRoutingService(
                provider=GeographicFallbackRoutingProvider()
            )
            res = solve_fleet_routes(
                db=None,
                routing_service=routing_service,
                requests=requests,
                resources=resources,
                config=SolverConfig(solver_name=s_name, time_limit_ms=budget_ms),
            )
            dh_m = sum(rt.total_deadhead_m for rt in res.routes)
            dh_s = sum(rt.total_deadhead_s for rt in res.routes)
            idle_m = sum(rt.total_idle_min for rt in res.routes)
            train_m = sum(rt.total_training_min for rt in res.routes)
            total_shift_min = sum(
                sum(s1 - s0 for s0, s1 in r.shift_intervals) for r in resources
            )
            util = round((train_m / total_shift_min * 100.0), 1) if total_shift_min else 0.0
            served = sum(len(rt.stops) for rt in res.routes)
            results.append(
                BenchmarkScenarioResult(
                    scenario_name=name,
                    fleet_size=fsize,
                    request_count=rcount,
                    solver_name=s_name,
                    served_count=served,
                    unserved_count=len(res.unserved_requests),
                    constraint_violations_count=len(res.constraint_violations),
                    deadhead_km=round(dh_m / 1000.0, 2),
                    deadhead_minutes=round(dh_s / 60.0, 1),
                    idle_minutes=idle_m,
                    occupied_training_minutes=train_m,
                    fleet_utilization_pct=util,
                    solver_ms=res.solver_ms,
                    matrix_ms=res.matrix_ms,
                )
            )
    return results
