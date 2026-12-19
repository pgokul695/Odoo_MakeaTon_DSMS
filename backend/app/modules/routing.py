import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app.core.capabilities import effective_permissions
from app.core.permissions import Actor, Member
from app.core.security import audit, require
from app.db.models import (
    Instructor,
    InstructorQualification,
    InstructorShift,
    Learner,
    Membership,
    ResourceAvailabilityRestriction,
    School,
    User,
    Vehicle,
)
from app.db.session import DB
from app.integrations.routing import CachedRoutingService, validate_coordinates
from app.optimization.benchmarks import generate_synthetic_workload, run_benchmark_suite
from app.optimization.models import (
    FleetResourceInput,
    OptimizationResult,
    SolverConfig,
    TrainingRequestInput,
)
from app.optimization.solvers import solve_fleet_routes

router = APIRouter(prefix="/schools/{school_id}")

# Bounded executor so CPU-bound route solving never blocks the async event loop.
_SOLVER_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="route-opt")


def _require_perm(db: DB, m: Member, perm: str) -> None:
    require(perm in effective_permissions(db, m), 403, "Insufficient routing permissions")


class LocationUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location_label: str | None = Field(None, max_length=240)
    latitude: float
    longitude: float

    @field_validator("latitude")
    @classmethod
    def check_lat(cls, v: float) -> float:
        validate_coordinates(v, 0.0)
        return v

    @field_validator("longitude")
    @classmethod
    def check_lon(cls, v: float) -> float:
        validate_coordinates(0.0, v)
        return v


class PreviewRequestItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(..., min_length=1, max_length=64)
    learner_id: str = Field(..., min_length=1, max_length=64)
    pickup_lat: float
    pickup_lon: float
    pickup_label: str | None = Field(None, max_length=160)
    dropoff_lat: float | None = None
    dropoff_lon: float | None = None
    earliest_start_min: int = Field(..., ge=0, le=1440)
    latest_start_min: int = Field(..., ge=0, le=1440)
    duration_minutes: int = Field(..., ge=10, le=240)
    vehicle_category: Literal["car", "two_wheeler"] = "car"
    required_qualification: str | None = None
    preferred_instructor_id: str | None = None
    instructor_preference: str = "no_preference"
    familiar_vehicle_id: str | None = None
    locked: bool = False
    locked_vehicle_id: str | None = None
    locked_start_min: int | None = None


class RoutePreviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    solver_name: Literal["hybrid", "ortools_gls", "greedy", "naive"] = "hybrid"
    time_limit_ms: int = Field(1500, ge=50, le=15000)
    include_baseline: bool = True
    synthetic_fleet_size: int | None = Field(None, ge=1, le=100)
    synthetic_request_count: int | None = Field(None, ge=1, le=300)
    seed: int = Field(42, ge=1, le=99999)
    requests: list[PreviewRequestItem] | None = None


class BenchmarkRunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fleet_sizes: list[int] = Field(default_factory=lambda: [1, 3, 6, 18], max_length=6)
    seed: int = Field(42, ge=1, le=99999)


def _serialize_result(res: OptimizationResult) -> dict:
    return {
        "solver_name": res.solver_name,
        "status": res.status,
        "is_candidate_only": res.is_candidate_only,
        "is_approximate": res.is_approximate,
        "provider_name": res.provider_name,
        "solver_ms": res.solver_ms,
        "matrix_ms": res.matrix_ms,
        "constraint_violations": res.constraint_violations,
        "objective": {
            "unserved_cost": res.objective.unserved_cost,
            "disruption_cost": res.objective.disruption_cost,
            "deadhead_distance_cost": res.objective.deadhead_distance_cost,
            "deadhead_time_cost": res.objective.deadhead_time_cost,
            "idle_cost": res.objective.idle_cost,
            "preference_violation_cost": res.objective.preference_violation_cost,
            "workload_imbalance_cost": res.objective.workload_imbalance_cost,
            "total": res.objective.total,
        },
        "summary": {
            "vehicles_used": sum(1 for rt in res.routes if rt.stops),
            "total_vehicles": len(res.routes),
            "served_count": sum(len(rt.stops) for rt in res.routes),
            "unserved_count": len(res.unserved_requests),
            "deadhead_km": round(sum(rt.total_deadhead_m for rt in res.routes) / 1000.0, 2),
            "deadhead_minutes": round(sum(rt.total_deadhead_s for rt in res.routes) / 60.0, 1),
            "idle_minutes": sum(rt.total_idle_min for rt in res.routes),
            "training_minutes": sum(rt.total_training_min for rt in res.routes),
        },
        "routes": [
            {
                "vehicle_id": rt.vehicle_id,
                "fleet_code": rt.fleet_code,
                "instructor_id": rt.instructor_id,
                "instructor_name": rt.instructor_name,
                "vehicle_category": rt.vehicle_category,
                "total_deadhead_m": rt.total_deadhead_m,
                "total_deadhead_s": rt.total_deadhead_s,
                "total_idle_min": rt.total_idle_min,
                "total_training_min": rt.total_training_min,
                "stops": [
                    {
                        "request_id": st.request_id,
                        "learner_id": st.learner_id,
                        "arrival_min": st.arrival_min,
                        "start_min": st.start_min,
                        "end_min": st.end_min,
                        "deadhead_distance_m": st.deadhead_distance_m,
                        "deadhead_duration_s": st.deadhead_duration_s,
                        "idle_before_min": st.idle_before_min,
                        "pickup_lat": st.pickup_lat,
                        "pickup_lon": st.pickup_lon,
                        "dropoff_lat": st.dropoff_lat,
                        "dropoff_lon": st.dropoff_lon,
                        "dropoff_estimated": st.dropoff_estimated,
                        "locked": st.locked,
                    }
                    for st in rt.stops
                ],
            }
            for rt in res.routes
        ],
        "unserved_requests": [
            {
                "request_id": u.request_id,
                "learner_id": u.learner_id,
                "reason_code": u.reason_code,
                "reason": u.reason,
            }
            for u in res.unserved_requests
        ],
    }


@router.patch("/locations/school")
def update_school_location(
    data: LocationUpdateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "routing.manage")
    s = db.scalar(select(School).filter_by(id=m.school_id))
    require(s is not None, 404, "School not found")
    s.location_label = data.location_label
    s.latitude = data.latitude
    s.longitude = data.longitude
    s.location_source = "manual_coordinates"
    s.location_updated_at = datetime.now(timezone.utc)
    audit(db, "school.location_updated", s, actor, m.school_id)
    return {"ok": True}


@router.patch("/locations/vehicles/{vehicle_id}")
def update_vehicle_location(
    vehicle_id: UUID, data: LocationUpdateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "routing.manage")
    v = db.scalar(select(Vehicle).filter_by(school_id=m.school_id, id=vehicle_id))
    require(v is not None, 404, "Vehicle not found")
    v.location_label = data.location_label
    v.latitude = data.latitude
    v.longitude = data.longitude
    v.location_source = "manual_coordinates"
    v.location_updated_at = datetime.now(timezone.utc)
    audit(db, "vehicle.location_updated", v, actor, m.school_id)
    return {"ok": True}


@router.patch("/locations/learners/{learner_id}")
def update_learner_location(
    learner_id: UUID, data: LocationUpdateInput, db: DB, m: Member, actor: Actor
):
    _require_perm(db, m, "routing.manage")
    lr = db.scalar(select(Learner).filter_by(school_id=m.school_id, member_id=learner_id))
    require(lr is not None, 404, "Learner not found")
    lr.location_label = data.location_label
    lr.latitude = data.latitude
    lr.longitude = data.longitude
    lr.location_source = "manual_coordinates"
    lr.location_updated_at = datetime.now(timezone.utc)
    audit(db, "learner.location_updated", lr, actor, m.school_id)
    return {"ok": True}


def _load_school_resources(db: DB, school_id: UUID) -> list[FleetResourceInput]:
    school = db.scalar(select(School).filter_by(id=school_id))
    base_lat = school.latitude if school and school.latitude is not None else 9.9312
    base_lon = school.longitude if school and school.longitude is not None else 76.2673

    vehicles = db.scalars(
        select(Vehicle).filter_by(school_id=school_id).order_by(Vehicle.fleet_code)
    ).all()
    inst_rows = db.execute(
        select(Instructor, Membership, User)
        .join(
            Membership,
            (Membership.school_id == Instructor.school_id)
            & (Membership.id == Instructor.member_id),
        )
        .join(User, User.id == Membership.user_id)
        .filter(Instructor.school_id == school_id, Membership.active.is_(True))
        .order_by(User.name)
    ).all()
    quals = db.scalars(
        select(InstructorQualification).filter_by(school_id=school_id)
    ).all()
    shifts = db.scalars(
        select(InstructorShift).filter_by(school_id=school_id, active=True, day_of_week=0)
    ).all()
    restr_vids = set(
        db.scalars(
            select(ResourceAvailabilityRestriction.vehicle_id).filter(
                ResourceAvailabilityRestriction.school_id == school_id,
                ResourceAvailabilityRestriction.active.is_(True),
                ResourceAvailabilityRestriction.vehicle_id.is_not(None),
            )
        ).all()
    )

    qual_map: dict[UUID, list[str]] = {}
    for q in quals:
        qual_map.setdefault(q.instructor_id, []).append(q.qualification_code)

    shift_map: dict[UUID, list[tuple[int, int]]] = {}
    for s in shifts:
        sh, sm = map(int, s.start_time.split(":"))
        eh, em = map(int, s.end_time.split(":"))
        shift_map.setdefault(s.instructor_id, []).append((sh * 60 + sm, eh * 60 + em))

    resources: list[FleetResourceInput] = []
    if not vehicles or not inst_rows:
        return resources

    for idx, v in enumerate(vehicles):
        inst, _, u = inst_rows[idx % len(inst_rows)]
        v_lat = v.latitude if v.latitude is not None else base_lat
        v_lon = v.longitude if v.longitude is not None else base_lon
        resources.append(
            FleetResourceInput(
                vehicle_id=str(v.id),
                fleet_code=v.fleet_code,
                vehicle_category=v.vehicle_category,
                start_lat=v_lat,
                start_lon=v_lon,
                start_label=v.location_label or (school.location_label if school else None),
                instructor_id=str(inst.member_id),
                instructor_name=inst.display_name or u.name,
                instructor_gender=inst.gender or "not_specified",
                instructor_qualifications=tuple(qual_map.get(inst.member_id, [])),
                shift_intervals=tuple(shift_map.get(inst.member_id, [(360, 1200)])),
                operational_ok=(v.operational_status == "available" and v.id not in restr_vids),
            )
        )
    return resources


@router.post("/route-optimization/preview")
async def preview_route_optimization(
    data: RoutePreviewInput,
    db: DB,
    m: Member,
):
    _require_perm(db, m, "routing.preview")

    if data.synthetic_fleet_size is not None:
        rcount = data.synthetic_request_count or (data.synthetic_fleet_size * 4)
        requests, resources = generate_synthetic_workload(
            data.synthetic_fleet_size, rcount, seed=data.seed
        )
    else:
        resources = _load_school_resources(db, m.school_id)
        if data.requests is not None:
            requests = [
                TrainingRequestInput(
                    request_id=r.request_id,
                    learner_id=r.learner_id,
                    pickup_lat=r.pickup_lat,
                    pickup_lon=r.pickup_lon,
                    pickup_label=r.pickup_label,
                    dropoff_lat=r.dropoff_lat,
                    dropoff_lon=r.dropoff_lon,
                    earliest_start_min=r.earliest_start_min,
                    latest_start_min=r.latest_start_min,
                    duration_minutes=r.duration_minutes,
                    vehicle_category=r.vehicle_category,
                    required_qualification=r.required_qualification,
                    preferred_instructor_id=r.preferred_instructor_id,
                    instructor_preference=r.instructor_preference,
                    familiar_vehicle_id=r.familiar_vehicle_id,
                    locked=r.locked,
                    locked_vehicle_id=r.locked_vehicle_id,
                    locked_start_min=r.locked_start_min,
                )
                for r in data.requests
            ]
        else:
            fsize = max(1, len(resources))
            requests, syn_res = generate_synthetic_workload(
                fsize, data.synthetic_request_count or min(40, fsize * 4), seed=data.seed
            )
            if not resources:
                resources = syn_res

    routing_service = CachedRoutingService()
    # Pre-warm matrix in request DB session before offloading CPU-bound solving
    from app.optimization.solvers import _prepare_matrices

    _prepare_matrices(db, routing_service, requests, resources)

    loop = asyncio.get_running_loop()

    def _run_solve(solver_name: str) -> OptimizationResult:
        return solve_fleet_routes(
            db=None,
            routing_service=routing_service,
            requests=requests,
            resources=resources,
            config=SolverConfig(solver_name=solver_name, time_limit_ms=data.time_limit_ms),
        )

    candidate = await asyncio.wait_for(
        loop.run_in_executor(_SOLVER_EXECUTOR, _run_solve, data.solver_name),
        timeout=(data.time_limit_ms / 1000.0) + 5.0,
    )
    baseline = None
    if data.include_baseline and data.solver_name != "naive":
        baseline = await asyncio.wait_for(
            loop.run_in_executor(_SOLVER_EXECUTOR, _run_solve, "naive"),
            timeout=5.0,
        )

    return {
        "is_candidate_only": True,
        "candidate": _serialize_result(candidate),
        "baseline": _serialize_result(baseline) if baseline else None,
    }


@router.post("/route-optimization/benchmarks")
async def run_optimization_benchmarks(
    data: BenchmarkRunInput,
    db: DB,
    m: Member,
):
    _require_perm(db, m, "routing.preview")
    scenarios = [
        (f"{fs} vehicle(s)", fs, fs * 4, 800 if fs <= 6 else 1500)
        for fs in data.fleet_sizes
        if 1 <= fs <= 100
    ]
    loop = asyncio.get_running_loop()
    rows = await asyncio.wait_for(
        loop.run_in_executor(
            _SOLVER_EXECUTOR,
            lambda: run_benchmark_suite(scenarios=scenarios, seed=data.seed),
        ),
        timeout=30.0,
    )
    return {
        "seed": data.seed,
        "results": [
            {
                "scenario_name": r.scenario_name,
                "fleet_size": r.fleet_size,
                "request_count": r.request_count,
                "solver_name": r.solver_name,
                "served_count": r.served_count,
                "unserved_count": r.unserved_count,
                "constraint_violations_count": r.constraint_violations_count,
                "deadhead_km": r.deadhead_km,
                "deadhead_minutes": r.deadhead_minutes,
                "idle_minutes": r.idle_minutes,
                "occupied_training_minutes": r.occupied_training_minutes,
                "fleet_utilization_pct": r.fleet_utilization_pct,
                "solver_ms": r.solver_ms,
                "matrix_ms": r.matrix_ms,
            }
            for r in rows
        ],
    }
