from datetime import datetime, timezone
import httpx
import pytest

from app.integrations.routing import (
    CachedRoutingService,
    GeoPoint,
    GeographicFallbackRoutingProvider,
    OsrmRoutingProvider,
    TravelMatrix,
    validate_coordinates,
)
from app.optimization.benchmarks import run_benchmark_suite
from app.optimization.models import (
    FleetResourceInput,
    SolverConfig,
    TrainingRequestInput,
)
from app.optimization.solvers import solve_fleet_routes
from tests.test_foundation import login


class AsymmetricFakeProvider:
    provider_name = "asymmetric_fake"
    is_approximate = False

    def __init__(self, unreachable_pair: tuple[str, str] | None = None):
        self.calls = 0
        self.unreachable_pair = unreachable_pair

    def compute_matrix(self, points: list[GeoPoint], profile: str = "driving") -> TravelMatrix:
        self.calls += 1
        n = len(points)
        dists: list[list[int | None]] = [[0] * n for _ in range(n)]
        durs: list[list[int | None]] = [[0] * n for _ in range(n)]
        unreach: list[tuple[int, int]] = []
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                if self.unreachable_pair and (points[i].key, points[j].key) == self.unreachable_pair:
                    dists[i][j] = None
                    durs[i][j] = None
                    unreach.append((i, j))
                elif i < j:
                    # Forward direction shorter
                    dists[i][j] = 1500
                    durs[i][j] = 300
                else:
                    # Reverse direction longer (one-way road simulation)
                    dists[i][j] = 3600
                    durs[i][j] = 720
        return TravelMatrix(
            points=points,
            profile=profile,
            provider=self.provider_name,
            distances_m=dists,
            durations_s=durs,
            is_approximate=False,
            unreachable_pairs=unreach,
            retrieved_at=datetime.now(timezone.utc),
        )

    def get_route_geometry(self, waypoints: list[GeoPoint], profile: str = "driving"):
        return None


def test_phase5_1_routing_providers_cache_and_asymmetry(db):
    # 1. Coordinate validation
    with pytest.raises(ValueError):
        validate_coordinates(95.0, 76.0)
    with pytest.raises(ValueError):
        validate_coordinates(10.0, 185.0)

    # 2. Approximate geographic fallback never claims exact road distance
    fb = GeographicFallbackRoutingProvider()
    p1 = GeoPoint(9.9312, 76.2673, "School")
    p2 = GeoPoint(9.9512, 76.2873, "Learner")
    mat_car = fb.compute_matrix([p1, p2], profile="driving")
    mat_sc = fb.compute_matrix([p1, p2], profile="scooter")
    assert mat_car.is_approximate is True
    assert mat_sc.durations_s[0][1] > mat_car.durations_s[0][1]  # scooter slower than car

    # 3. PostgreSQL matrix caching & directional asymmetry
    asym = AsymmetricFakeProvider()
    svc = CachedRoutingService(provider=asym)
    m1 = svc.get_matrix(db, [p1, p2], profile="driving")
    assert asym.calls == 1
    assert m1.distances_m[0][1] == 1500
    assert m1.distances_m[1][0] == 3600

    # Second service instance hits PostgreSQL TravelMatrixCache without calling provider
    svc2 = CachedRoutingService(provider=asym)
    m2 = svc2.get_matrix(db, [p1, p2], profile="driving")
    assert asym.calls == 1
    assert m2.distances_m[1][0] == 3600

    # 4. OSRM Table API parsing via MockTransport (separate from live network)
    def handler(request: httpx.Request) -> httpx.Response:
        assert "/table/v1/driving/" in str(request.url)
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "durations": [[0, 240.0], [420.0, 0]],
                "distances": [[0, 1200.0], [2100.0, 0]],
            },
        )

    osrm = OsrmRoutingProvider(
        base_url="http://osrm.local",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    osrm_mat = osrm.compute_matrix([p1, p2], profile="driving")
    assert osrm_mat.is_approximate is False
    assert osrm_mat.durations_s[0][1] == 240
    assert osrm_mat.durations_s[1][0] == 420


def test_phase5_1_solver_constraints_and_edge_cases():
    svc = CachedRoutingService(provider=GeographicFallbackRoutingProvider())

    # Single-vehicle + multi-vehicle + mixed car/scooter + compatibility + breaks + locks
    resources = [
        FleetResourceInput(
            vehicle_id="v-car-1",
            fleet_code="CAR-1",
            vehicle_category="car",
            start_lat=9.9312,
            start_lon=76.2673,
            instructor_id="inst-1",
            instructor_name="Isha",
            instructor_qualifications=("instructor_lmv",),
            shift_intervals=((360, 600),),
            mandatory_breaks=((450, 480, 15),),
            operational_ok=True,
        ),
        FleetResourceInput(
            vehicle_id="v-car-off",
            fleet_code="CAR-OFF",
            vehicle_category="car",
            start_lat=9.9312,
            start_lon=76.2673,
            instructor_id="inst-2",
            instructor_name="Rahul",
            instructor_qualifications=("instructor_lmv",),
            shift_intervals=((360, 600),),
            operational_ok=False,  # Restricted/offline vehicle
        ),
        FleetResourceInput(
            vehicle_id="v-sc-1",
            fleet_code="SC-1",
            vehicle_category="two_wheeler",
            start_lat=9.9400,
            start_lon=76.2700,
            instructor_id="inst-3",
            instructor_name="Meera",
            instructor_qualifications=("instructor_two_wheeler",),
            shift_intervals=((360, 600),),
            operational_ok=True,
        ),
    ]

    requests = [
        TrainingRequestInput(
            request_id="req-car-locked",
            learner_id="l-1",
            pickup_lat=9.9350,
            pickup_lon=76.2690,
            earliest_start_min=375,
            latest_start_min=375,
            duration_minutes=45,
            vehicle_category="car",
            required_qualification="instructor_lmv",
            locked=True,
            locked_vehicle_id="v-car-1",
            locked_start_min=375,
        ),
        TrainingRequestInput(
            request_id="req-car-2",
            learner_id="l-2",
            pickup_lat=9.9360,
            pickup_lon=76.2710,
            earliest_start_min=425,
            latest_start_min=540,
            duration_minutes=45,
            vehicle_category="car",
            required_qualification="instructor_lmv",
        ),
        TrainingRequestInput(
            request_id="req-sc-1",
            learner_id="l-1",  # Same learner l-1: must NOT overlap with req-car-locked (375..420)
            pickup_lat=9.9410,
            pickup_lon=76.2720,
            earliest_start_min=380,
            latest_start_min=540,
            duration_minutes=30,
            vehicle_category="two_wheeler",
            required_qualification="instructor_two_wheeler",
        ),
        TrainingRequestInput(
            request_id="req-infeasible-shift",
            learner_id="l-3",
            pickup_lat=9.9360,
            pickup_lon=76.2710,
            earliest_start_min=700,
            latest_start_min=750,
            duration_minutes=45,
            vehicle_category="car",
            required_qualification="instructor_lmv",
        ),
    ]

    for solver_name in ("greedy", "ortools_gls"):
        res = solve_fleet_routes(
            db=None,
            routing_service=svc,
            requests=requests,
            resources=resources,
            config=SolverConfig(solver_name=solver_name, time_limit_ms=500),
        )
        assert res.constraint_violations == []
        # Offline vehicle must never receive stops
        off_route = next(rt for rt in res.routes if rt.vehicle_id == "v-car-off")
        assert off_route.stops == []
        # Infeasible shift request must be diagnosed unserved
        assert any(
            u.request_id == "req-infeasible-shift"
            and u.reason_code == "outside_shift_or_time_window"
            for u in res.unserved_requests
        )
        # Locked request preserved
        car_route = next(rt for rt in res.routes if rt.vehicle_id == "v-car-1")
        assert any(st.request_id == "req-car-locked" and st.start_min == 375 for st in car_route.stops)
        # Learner non-overlap preserved
        sc_route = next(rt for rt in res.routes if rt.vehicle_id == "v-sc-1")
        if sc_route.stops:
            assert sc_route.stops[0].start_min >= 420

    # Unreachable location test
    p_dep = GeoPoint(9.9312, 76.2673)
    p_unreach = GeoPoint(9.9999, 76.3333)
    unreach_svc = CachedRoutingService(
        provider=AsymmetricFakeProvider(unreachable_pair=(p_dep.key, p_unreach.key))
    )
    unreach_res = solve_fleet_routes(
        db=None,
        routing_service=unreach_svc,
        requests=[
            TrainingRequestInput(
                request_id="req-unreach",
                learner_id="l-9",
                pickup_lat=p_unreach.lat,
                pickup_lon=p_unreach.lon,
                earliest_start_min=370,
                latest_start_min=500,
                duration_minutes=45,
                vehicle_category="car",
            )
        ],
        resources=[resources[0]],
        config=SolverConfig(solver_name="ortools_gls", time_limit_ms=400),
    )
    assert any(u.reason_code == "unreachable_location" for u in unreach_res.unserved_requests)


def test_phase5_1_benchmarks_and_api_isolation(client):
    # Deterministic benchmark reproducibility
    b1 = run_benchmark_suite(
        scenarios=[("Small", 3, 12, 400)],
        solvers=("naive", "greedy", "ortools_gls"),
        seed=42,
    )
    b2 = run_benchmark_suite(
        scenarios=[("Small", 3, 12, 400)],
        solvers=("naive", "greedy", "ortools_gls"),
        seed=42,
    )
    assert [
        (r.solver_name, r.served_count, r.deadhead_km, r.constraint_violations_count)
        for r in b1
    ] == [
        (r.solver_name, r.served_count, r.deadhead_km, r.constraint_violations_count)
        for r in b2
    ]
    assert all(r.constraint_violations_count == 0 for r in b1)

    c = client
    s1 = login(c, "owner", "firstgear")

    # Location update & validation
    loc_ok = c.patch(
        f"/api/v1/schools/{s1['id']}/locations/school",
        json={"location_label": "MG Road Depot", "latitude": 9.9312, "longitude": 76.2673},
    )
    assert loc_ok.status_code == 200

    # Optimization preview API (candidate only)
    prev = c.post(
        f"/api/v1/schools/{s1['id']}/route-optimization/preview",
        json={"solver_name": "ortools_gls", "time_limit_ms": 500, "include_baseline": True},
    )
    assert prev.status_code == 200
    pdata = prev.json()
    assert pdata["is_candidate_only"] is True
    assert pdata["candidate"]["constraint_violations"] == []

    # Authorization & tenant isolation
    c.post("/api/v1/auth/logout")
    s2 = login(c, "owner", "hilltop")
    assert s2["id"] != s1["id"]
    cross = c.post(
        f"/api/v1/schools/{s1['id']}/route-optimization/preview",
        json={"solver_name": "greedy"},
    )
    assert cross.status_code == 403

    c.post("/api/v1/auth/logout")
    login(c, "arya", "firstgear")  # Student cannot run route optimization preview
    stud = c.post(
        f"/api/v1/schools/{s1['id']}/route-optimization/preview",
        json={"solver_name": "greedy"},
    )
    assert stud.status_code == 403
