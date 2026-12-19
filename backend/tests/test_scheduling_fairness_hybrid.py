from app.integrations.routing import CachedRoutingService
from app.optimization.models import FleetResourceInput, SolverConfig, TrainingRequestInput
from app.optimization.solvers import solve_fleet_routes

routing_svc = CachedRoutingService()


def _res(vid: str, code: str, shifts=((480, 1080),), inst_id: str | None = None) -> FleetResourceInput:
    return FleetResourceInput(
        vehicle_id=vid,
        fleet_code=code,
        vehicle_category="car",
        start_lat=10.015,
        start_lon=76.340,
        instructor_id=inst_id or f"inst-{vid}",
        instructor_name=f"Inst {code}",
        instructor_qualifications=("car",),
        shift_intervals=shifts,
        turnaround_buffer_min=5,
    )


def test_identical_requests_balanced_across_equivalent_vehicles():
    resources = [
        FleetResourceInput(
            vehicle_id=vid,
            fleet_code=code,
            vehicle_category="car",
            start_lat=10.020,
            start_lon=76.345,
            instructor_id=f"inst-{vid}",
            instructor_name=f"Inst {code}",
            instructor_qualifications=("car",),
            shift_intervals=((540, 1080),),
            turnaround_buffer_min=5,
        )
        for vid, code in [("v1", "FG-01"), ("v2", "FG-02"), ("v3", "FG-03")]
    ]
    requests = [
        TrainingRequestInput(
            request_id=f"req-{i}",
            learner_id=f"lrn-{i}",
            pickup_lat=10.020,
            pickup_lon=76.345,
            earliest_start_min=540,
            latest_start_min=840,
            duration_minutes=60,
            vehicle_category="car",
            required_qualification="car",
        )
        for i in range(6)
    ]
    for solver in ("greedy", "hybrid"):
        res = solve_fleet_routes(
            None, routing_svc, requests, resources, SolverConfig(solver_name=solver, time_limit_ms=600)
        )
        assert res.constraint_violations == []
        counts = [len(rt.stops) for rt in res.routes]
        assert sum(counts) == 6
        assert max(counts) - min(counts) <= 1
        assert all(st.explanation for rt in res.routes for st in rt.stops)


def test_fair_learner_prioritization_not_uuid_driven():
    resources = [_res("v1", "FG-01")]
    # Newer request has lexicographically smaller UUID ('000-new'), older/disrupted has 'zzz-old'
    req_new = TrainingRequestInput(
        request_id="000-new",
        learner_id="lrn-new",
        pickup_lat=10.020,
        pickup_lon=76.345,
        earliest_start_min=540,
        latest_start_min=570,
        duration_minutes=60,
        created_at_epoch=2000.0,
        waiting_minutes=10,
    )
    req_old = TrainingRequestInput(
        request_id="zzz-old",
        learner_id="lrn-old",
        pickup_lat=10.020,
        pickup_lon=76.345,
        earliest_start_min=540,
        latest_start_min=570,
        duration_minutes=60,
        created_at_epoch=1000.0,
        waiting_minutes=120,
        prior_school_disruptions=1,
    )
    for solver in ("greedy", "hybrid"):
        res = solve_fleet_routes(
            None,
            routing_svc,
            [req_new, req_old],
            resources,
            SolverConfig(solver_name=solver, time_limit_ms=500),
        )
        assert res.constraint_violations == []
        served_ids = [st.request_id for rt in res.routes for st in rt.stops]
        assert served_ids == ["zzz-old"]


def test_split_shifts_and_cross_vehicle_learner_exclusivity():
    # Split shifts: 06:00-10:00 (360-600) and 16:00-20:00 (960-1200)
    resources = [
        _res("v1", "FG-01", shifts=((360, 600), (960, 1200))),
        _res("v2", "FG-02", shifts=((360, 1200),)),
    ]
    # Request 1 only fits in gap 11:00-13:00 (must go on v2, never v1)
    # Request 2 & 3 are for the SAME learner in overlapping window 08:00-09:00
    requests = [
        TrainingRequestInput(
            request_id="gap-req",
            learner_id="lrn-gap",
            pickup_lat=10.020,
            pickup_lon=76.345,
            earliest_start_min=660,
            latest_start_min=720,
            duration_minutes=60,
        ),
        TrainingRequestInput(
            request_id="same-lrn-1",
            learner_id="lrn-shared",
            pickup_lat=10.020,
            pickup_lon=76.345,
            earliest_start_min=480,
            latest_start_min=510,
            duration_minutes=60,
        ),
        TrainingRequestInput(
            request_id="same-lrn-2",
            learner_id="lrn-shared",
            pickup_lat=10.020,
            pickup_lon=76.345,
            earliest_start_min=480,
            latest_start_min=510,
            duration_minutes=60,
        ),
    ]
    for solver in ("ortools_gls", "greedy", "hybrid"):
        res = solve_fleet_routes(
            None, routing_svc, requests, resources, SolverConfig(solver_name=solver, time_limit_ms=600)
        )
        assert res.constraint_violations == []
        v1_stops = next(rt for rt in res.routes if rt.vehicle_id == "v1").stops
        assert all(st.request_id != "gap-req" for st in v1_stops)


def test_disruption_cost_non_zero_when_movable_lesson_rescheduled():
    resources = [_res("v1", "FG-01")]
    req = TrainingRequestInput(
        request_id="mov-1",
        learner_id="lrn-1",
        pickup_lat=10.020,
        pickup_lon=76.345,
        earliest_start_min=600,
        latest_start_min=660,
        duration_minutes=45,
        original_vehicle_id="v1",
        original_instructor_id="inst-v1",
        original_start_min=540,
    )
    res = solve_fleet_routes(
        None, routing_svc, [req], resources, SolverConfig(solver_name="hybrid", time_limit_ms=400)
    )
    assert res.constraint_violations == []
    assert res.objective.disruption_cost > 0
