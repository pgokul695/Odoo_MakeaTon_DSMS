from dataclasses import dataclass, field


@dataclass(frozen=True)
class TrainingRequestInput:
    request_id: str
    learner_id: str
    pickup_lat: float
    pickup_lon: float
    earliest_start_min: int
    latest_start_min: int
    duration_minutes: int
    vehicle_category: str = "car"
    pickup_label: str | None = None
    dropoff_lat: float | None = None
    dropoff_lon: float | None = None
    dropoff_label: str | None = None
    required_qualification: str | None = None
    preferred_instructor_id: str | None = None
    instructor_preference: str = "no_preference"
    familiar_vehicle_id: str | None = None
    priority: int = 1
    locked: bool = False
    locked_vehicle_id: str | None = None
    locked_instructor_id: str | None = None
    locked_start_min: int | None = None
    created_at_epoch: float = 0.0
    waiting_minutes: int = 0
    prior_unfulfilled_attempts: int = 0
    prior_school_disruptions: int = 0
    original_vehicle_id: str | None = None
    original_instructor_id: str | None = None
    original_start_min: int | None = None

    @property
    def effective_dropoff_lat(self) -> float:
        return self.dropoff_lat if self.dropoff_lat is not None else self.pickup_lat

    @property
    def effective_dropoff_lon(self) -> float:
        return self.dropoff_lon if self.dropoff_lon is not None else self.pickup_lon

    @property
    def dropoff_estimated(self) -> bool:
        return self.dropoff_lat is None or self.dropoff_lon is None


@dataclass(frozen=True)
class FleetResourceInput:
    vehicle_id: str
    fleet_code: str
    vehicle_category: str
    start_lat: float
    start_lon: float
    instructor_id: str
    instructor_name: str
    instructor_gender: str = "not_specified"
    instructor_qualifications: tuple[str, ...] = ()
    shift_intervals: tuple[tuple[int, int], ...] = ((360, 1200),)
    unavailable_intervals: tuple[tuple[int, int], ...] = ()
    mandatory_breaks: tuple[tuple[int, int, int], ...] = ()  # (earliest, latest, dur_min)
    end_lat: float | None = None
    end_lon: float | None = None
    start_label: str | None = None
    operational_ok: bool = True
    turnaround_buffer_min: int = 5
    existing_assigned_minutes: int = 0


@dataclass(frozen=True)
class SolverConfig:
    solver_name: str = "hybrid"  # hybrid | ortools_gls | greedy | naive
    time_limit_ms: int = 1500
    weight_unserved: int = 1_000_000
    weight_disruption: int = 500_000
    weight_deadhead_m: int = 1
    weight_deadhead_min: int = 20
    weight_idle_min: int = 5
    weight_preference_violation: int = 150
    weight_workload_imbalance: int = 10


@dataclass(frozen=True)
class CandidateStop:
    request_id: str
    learner_id: str
    arrival_min: int
    start_min: int
    end_min: int
    deadhead_distance_m: int
    deadhead_duration_s: int
    lesson_distance_m: int
    lesson_duration_s: int
    idle_before_min: int
    pickup_lat: float
    pickup_lon: float
    dropoff_lat: float
    dropoff_lon: float
    dropoff_estimated: bool
    locked: bool = False
    explanation: str | None = None


@dataclass(frozen=True)
class CandidateRoute:
    vehicle_id: str
    fleet_code: str
    instructor_id: str
    instructor_name: str
    vehicle_category: str
    stops: list[CandidateStop]
    total_deadhead_m: int
    total_deadhead_s: int
    total_idle_min: int
    total_training_min: int
    geometry: dict | None = None


@dataclass(frozen=True)
class UnservedRequestDiagnostic:
    request_id: str
    learner_id: str
    reason_code: str
    reason: str


@dataclass(frozen=True)
class ObjectiveBreakdown:
    unserved_cost: int
    disruption_cost: int
    deadhead_distance_cost: int
    deadhead_time_cost: int
    idle_cost: int
    preference_violation_cost: int
    workload_imbalance_cost: int
    total: int


@dataclass
class OptimizationResult:
    solver_name: str
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE
    routes: list[CandidateRoute]
    unserved_requests: list[UnservedRequestDiagnostic]
    constraint_violations: list[str]
    objective: ObjectiveBreakdown
    solver_ms: float
    matrix_ms: float
    is_approximate: bool
    provider_name: str
    validation_ms: float = 0.0
    is_candidate_only: bool = True
    metadata: dict = field(default_factory=dict)
