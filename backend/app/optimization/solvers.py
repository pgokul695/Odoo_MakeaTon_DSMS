import math
from time import perf_counter

# pyrefly: ignore[missing-import]
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from sqlalchemy.orm import Session

from app.core.preferences import instructor_matches_preference
from app.integrations.routing import CachedRoutingService, GeoPoint, TravelMatrix
from app.optimization.models import (
    CandidateRoute,
    CandidateStop,
    FleetResourceInput,
    ObjectiveBreakdown,
    OptimizationResult,
    SolverConfig,
    TrainingRequestInput,
    UnservedRequestDiagnostic,
)
from app.optimization.validator import _fits_shift_and_unavail, _overlaps, validate_solution


def _travel_edge(
    mat: TravelMatrix,
    point_index_by_key: dict[str, int],
    from_key: str,
    to_key: str,
) -> tuple[int, int, bool]:
    i = point_index_by_key[from_key]
    j = point_index_by_key[to_key]
    d = mat.distances_m[i][j]
    t = mat.durations_s[i][j]
    if d is None or t is None:
        return 0, 0, True
    return d, t, False


def _prepare_matrices(
    db: Session | None,
    routing_service: CachedRoutingService,
    requests: list[TrainingRequestInput],
    resources: list[FleetResourceInput],
) -> tuple[dict[str, TravelMatrix], dict[str, int], float]:
    t0 = perf_counter()
    pts_by_key: dict[str, GeoPoint] = {}
    for res in resources:
        p = GeoPoint(res.start_lat, res.start_lon, res.start_label)
        pts_by_key[p.key] = p
        if res.end_lat is not None and res.end_lon is not None:
            pe = GeoPoint(res.end_lat, res.end_lon)
            pts_by_key[pe.key] = pe
    for req in requests:
        pp = GeoPoint(req.pickup_lat, req.pickup_lon, req.pickup_label)
        pts_by_key[pp.key] = pp
        dp = GeoPoint(req.effective_dropoff_lat, req.effective_dropoff_lon, req.dropoff_label)
        pts_by_key[dp.key] = dp

    points = list(pts_by_key.values())
    point_index_by_key = {p.key: idx for idx, p in enumerate(points)}
    categories = sorted({r.vehicle_category for r in resources} | {r.vehicle_category for r in requests})
    matrices: dict[str, TravelMatrix] = {}
    for cat in categories:
        profile = "scooter" if cat == "two_wheeler" else "driving"
        matrices[cat] = routing_service.get_matrix(db, points, profile=profile)
    matrix_ms = round((perf_counter() - t0) * 1000.0, 2)
    return matrices, point_index_by_key, matrix_ms


def _diagnose_unserved(
    req: TrainingRequestInput,
    resources: list[FleetResourceInput],
    matrices: dict[str, TravelMatrix],
    point_index_by_key: dict[str, int],
) -> UnservedRequestDiagnostic:
    pickup_key = GeoPoint(req.pickup_lat, req.pickup_lon).key
    cat_res = [r for r in resources if r.operational_ok and r.vehicle_category == req.vehicle_category]
    if not cat_res:
        return UnservedRequestDiagnostic(
            request_id=req.request_id,
            learner_id=req.learner_id,
            reason_code="no_compatible_vehicle",
            reason=f"No operational {req.vehicle_category} vehicle available",
        )
    qual_res = [
        r
        for r in cat_res
        if not req.required_qualification or req.required_qualification in r.instructor_qualifications
    ]
    if not qual_res:
        return UnservedRequestDiagnostic(
            request_id=req.request_id,
            learner_id=req.learner_id,
            reason_code="no_qualified_instructor",
            reason=f"No instructor qualified for {req.required_qualification}",
        )
    if req.instructor_preference == "woman_only":
        qual_res = [
            r
            for r in qual_res
            if instructor_matches_preference(r.instructor_gender, "woman_only")
        ]
        if not qual_res:
            return UnservedRequestDiagnostic(
                request_id=req.request_id,
                learner_id=req.learner_id,
                reason_code="no_woman_instructor",
                reason="No eligible woman instructor available for strict preference",
            )
    mat = matrices[req.vehicle_category]
    reachable_res = [
        r
        for r in qual_res
        if not _travel_edge(
            mat, point_index_by_key, GeoPoint(r.start_lat, r.start_lon).key, pickup_key
        )[2]
    ]
    if not reachable_res:
        return UnservedRequestDiagnostic(
            request_id=req.request_id,
            learner_id=req.learner_id,
            reason_code="unreachable_location",
            reason="Pick-up location is unreachable from available resource depots",
        )
    shift_res = [
        r
        for r in reachable_res
        if any(
            s0 <= req.latest_start_min and s1 >= req.earliest_start_min + req.duration_minutes
            for s0, s1 in r.shift_intervals
        )
    ]
    if not shift_res:
        return UnservedRequestDiagnostic(
            request_id=req.request_id,
            learner_id=req.learner_id,
            reason_code="outside_shift_or_time_window",
            reason="Requested time window does not fit any compatible instructor shift",
        )
    return UnservedRequestDiagnostic(
        request_id=req.request_id,
        learner_id=req.learner_id,
        reason_code="capacity_or_conflict",
        reason="Insufficient fleet capacity or conflicting reservations within time window",
    )


def _build_route_for_sequence(
    res: FleetResourceInput,
    seq: list[tuple[TrainingRequestInput, int]],
    mat: TravelMatrix,
    point_index_by_key: dict[str, int],
) -> CandidateRoute:
    stops: list[CandidateStop] = []
    prev_key = GeoPoint(res.start_lat, res.start_lon).key
    prev_end_min = min((s[0] for s in res.shift_intervals), default=0)
    total_dh_m = 0
    total_dh_s = 0
    total_idle = 0
    total_train = 0

    for req, start_min in seq:
        p_key = GeoPoint(req.pickup_lat, req.pickup_lon).key
        d_key = GeoPoint(req.effective_dropoff_lat, req.effective_dropoff_lon).key
        dh_m, dh_s, _ = _travel_edge(mat, point_index_by_key, prev_key, p_key)
        les_m, les_s, _ = _travel_edge(mat, point_index_by_key, p_key, d_key)
        dh_min = math.ceil(dh_s / 60.0) if dh_s > 0 else 0
        arrival_min = prev_end_min + dh_min
        idle_min = max(0, start_min - arrival_min)
        end_min = start_min + req.duration_minutes

        reasons: list[str] = []
        if req.locked:
            reasons.append("Locked booking preserved")
        elif req.preferred_instructor_id and req.preferred_instructor_id == res.instructor_id:
            reasons.append("Assigned to the learner's preferred instructor")
        elif req.familiar_vehicle_id and req.familiar_vehicle_id == res.vehicle_id:
            reasons.append("Assigned to the learner's familiar vehicle")
        elif req.instructor_preference in ("prefer_woman", "woman_only") and instructor_matches_preference(
            res.instructor_gender, req.instructor_preference
        ):
            reasons.append("Matched learner instructor preference")
        elif req.prior_school_disruptions > 0 or req.prior_unfulfilled_attempts > 0 or req.waiting_minutes > 0:
            reasons.append("Prioritized due to waiting time or prior disruption")
        else:
            reasons.append("Assigned to reduce empty travel and balance workload")

        stops.append(
            CandidateStop(
                request_id=req.request_id,
                learner_id=req.learner_id,
                arrival_min=arrival_min,
                start_min=start_min,
                end_min=end_min,
                deadhead_distance_m=dh_m,
                deadhead_duration_s=dh_s,
                lesson_distance_m=les_m,
                lesson_duration_s=les_s,
                idle_before_min=idle_min,
                pickup_lat=req.pickup_lat,
                pickup_lon=req.pickup_lon,
                dropoff_lat=req.effective_dropoff_lat,
                dropoff_lon=req.effective_dropoff_lon,
                dropoff_estimated=req.dropoff_estimated,
                locked=req.locked,
                explanation="; ".join(reasons),
            )
        )
        total_dh_m += dh_m
        total_dh_s += dh_s
        total_idle += idle_min
        total_train += req.duration_minutes
        prev_key = d_key
        prev_end_min = end_min + res.turnaround_buffer_min

    return CandidateRoute(
        vehicle_id=res.vehicle_id,
        fleet_code=res.fleet_code,
        instructor_id=res.instructor_id,
        instructor_name=res.instructor_name,
        vehicle_category=res.vehicle_category,
        stops=stops,
        total_deadhead_m=total_dh_m,
        total_deadhead_s=total_dh_s,
        total_idle_min=total_idle,
        total_training_min=total_train,
    )


def _unserved_priority_bonus(req: TrainingRequestInput) -> int:
    return min(
        100_000,
        max(0, req.priority - 1) * 5_000
        + req.prior_school_disruptions * 4_000
        + req.prior_unfulfilled_attempts * 2_000
        + min(req.waiting_minutes, 1440) * 10,
    )


def _fair_request_sort_key(r: TrainingRequestInput) -> tuple:
    return (
        not r.locked,
        -r.priority,
        -r.prior_school_disruptions,
        -r.prior_unfulfilled_attempts,
        -r.waiting_minutes,
        r.created_at_epoch,
        r.latest_start_min - r.earliest_start_min,
        r.earliest_start_min,
        r.request_id,
    )


def _resource_utilization(res: FleetResourceInput, added_training_min: int) -> float:
    shift_min = max(1, sum(max(0, s1 - s0) for s0, s1 in res.shift_intervals))
    return (res.existing_assigned_minutes + added_training_min) / shift_min


def _compute_objective(
    requests: list[TrainingRequestInput],
    resources: list[FleetResourceInput],
    routes: list[CandidateRoute],
    unserved_count: int,
    config: SolverConfig,
) -> ObjectiveBreakdown:
    req_map = {r.request_id: r for r in requests}
    res_map = {r.vehicle_id: r for r in resources}
    dh_m = sum(rt.total_deadhead_m for rt in routes)
    dh_min = sum(math.ceil(rt.total_deadhead_s / 60.0) for rt in routes)
    idle_min = sum(rt.total_idle_min for rt in routes)
    pref_viol = 0
    disruption_cost = 0
    served_ids: set[str] = set()

    for rt in routes:
        res = res_map[rt.vehicle_id]
        for st in rt.stops:
            served_ids.add(st.request_id)
            req = req_map[st.request_id]
            if req.preferred_instructor_id and req.preferred_instructor_id != res.instructor_id:
                pref_viol += 1
            if req.familiar_vehicle_id and req.familiar_vehicle_id != res.vehicle_id:
                pref_viol += 1
            if req.instructor_preference == "prefer_woman" and not instructor_matches_preference(
                res.instructor_gender, "prefer_woman"
            ):
                pref_viol += 1
            if not req.locked:
                moved = False
                if req.original_vehicle_id and req.original_vehicle_id != res.vehicle_id:
                    moved = True
                if req.original_instructor_id and req.original_instructor_id != res.instructor_id:
                    moved = True
                if req.original_start_min is not None and req.original_start_min != st.start_min:
                    moved = True
                    disruption_cost += abs(st.start_min - req.original_start_min) * 20
                if moved:
                    disruption_cost += 10_000

    unserved_reqs = [r for r in requests if r.request_id not in served_ids]
    unserved_cost = 0
    if unserved_reqs:
        for r in unserved_reqs:
            if r.locked:
                disruption_cost += config.weight_disruption
            else:
                unserved_cost += config.weight_unserved + _unserved_priority_bonus(r)
    elif unserved_count > 0:
        unserved_cost = unserved_count * config.weight_unserved

    utils = [
        _resource_utilization(res_map[rt.vehicle_id], rt.total_training_min)
        for rt in routes
        if res_map[rt.vehicle_id].operational_ok
    ]
    imb_pct = int(round((max(utils) - min(utils)) * 100)) if len(utils) > 1 else 0

    dh_dist_cost = dh_m * config.weight_deadhead_m
    dh_time_cost = dh_min * config.weight_deadhead_min
    idle_cost = idle_min * config.weight_idle_min
    pref_cost = pref_viol * config.weight_preference_violation
    imb_cost = imb_pct * config.weight_workload_imbalance
    total = (
        unserved_cost
        + disruption_cost
        + dh_dist_cost
        + dh_time_cost
        + idle_cost
        + pref_cost
        + imb_cost
    )
    return ObjectiveBreakdown(
        unserved_cost=unserved_cost,
        disruption_cost=disruption_cost,
        deadhead_distance_cost=dh_dist_cost,
        deadhead_time_cost=dh_time_cost,
        idle_cost=idle_cost,
        preference_violation_cost=pref_cost,
        workload_imbalance_cost=imb_cost,
        total=total,
    )


def _is_compatible(req: TrainingRequestInput, res: FleetResourceInput) -> bool:
    if not res.operational_ok:
        return False
    if req.vehicle_category != res.vehicle_category:
        return False
    if req.required_qualification and req.required_qualification not in res.instructor_qualifications:
        return False
    if req.instructor_preference == "woman_only" and not instructor_matches_preference(
        res.instructor_gender, "woman_only"
    ):
        return False
    if req.locked:
        if req.locked_vehicle_id and req.locked_vehicle_id != res.vehicle_id:
            return False
        if req.locked_instructor_id and req.locked_instructor_id != res.instructor_id:
            return False
    return True


def _schedule_sequence(
    res: FleetResourceInput,
    reqs: list[TrainingRequestInput],
    mat: TravelMatrix,
    point_index_by_key: dict[str, int],
    learner_intervals: dict[str, list[tuple[int, int]]],
    instructor_intervals: dict[str, list[tuple[int, int]]],
    skip_learner_ids: set[str] | None = None,
) -> list[tuple[TrainingRequestInput, int]] | None:
    """
    Computes earliest feasible start times for an ordered sequence of requests
    on a single vehicle/instructor resource, respecting travel time, shifts,
    unavailability, mandatory breaks, and learner/instructor non-overlap.
    """
    prev_key = GeoPoint(res.start_lat, res.start_lon).key
    prev_end = min((s[0] for s in res.shift_intervals), default=0)
    scheduled: list[tuple[TrainingRequestInput, int]] = []
    local_inst_used = list(instructor_intervals.get(res.instructor_id, []))

    for req in reqs:
        p_key = GeoPoint(req.pickup_lat, req.pickup_lon).key
        d_key = GeoPoint(req.effective_dropoff_lat, req.effective_dropoff_lon).key
        _, dh_s, unreach = _travel_edge(mat, point_index_by_key, prev_key, p_key)
        _, _, drop_unreach = _travel_edge(mat, point_index_by_key, p_key, d_key)
        if unreach or drop_unreach:
            return None

        dh_min = math.ceil(dh_s / 60.0) if dh_s > 0 else 0
        earliest = max(req.earliest_start_min, prev_end + dh_min)
        if req.locked and req.locked_start_min is not None:
            if earliest > req.locked_start_min or req.locked_start_min > req.latest_start_min:
                return None
            candidates = [req.locked_start_min]
        else:
            candidates = [earliest]
            # Try jumping past conflicting intervals if needed
            for s0, _ in res.shift_intervals:
                if earliest < s0 <= req.latest_start_min:
                    candidates.append(s0)
            for _, u1 in res.unavailable_intervals:
                if earliest < u1 <= req.latest_start_min:
                    candidates.append(u1)
            for b_early, b_late, b_dur in res.mandatory_breaks:
                if earliest < b_early + b_dur <= req.latest_start_min:
                    candidates.append(b_early + b_dur)
            for _, i1 in local_inst_used:
                if earliest < i1 <= req.latest_start_min:
                    candidates.append(i1)
            if not (skip_learner_ids and req.learner_id in skip_learner_ids):
                for _, l1 in learner_intervals.get(req.learner_id, []):
                    if earliest < l1 <= req.latest_start_min:
                        candidates.append(l1)
            candidates = sorted(set(c for c in candidates if earliest <= c <= req.latest_start_min))

        chosen_start: int | None = None
        for t in candidates:
            end_t = t + req.duration_minutes
            if not _fits_shift_and_unavail(res, t, end_t):
                continue
            if any(_overlaps(t, end_t, i0, i1) for i0, i1 in local_inst_used):
                continue
            if not (skip_learner_ids and req.learner_id in skip_learner_ids):
                if any(_overlaps(t, end_t, l0, l1) for l0, l1 in learner_intervals.get(req.learner_id, [])):
                    continue
            chosen_start = t
            break

        if chosen_start is None:
            return None

        end_t = chosen_start + req.duration_minutes
        scheduled.append((req, chosen_start))
        local_inst_used.append((chosen_start, end_t))
        prev_key = d_key
        prev_end = end_t + res.turnaround_buffer_min

    # Ensure mandatory breaks can still be placed around scheduled stops
    for b_early, b_late, b_dur in res.mandatory_breaks:
        break_starts = [b_early] + [
            st_t + r.duration_minutes
            for r, st_t in scheduled
            if b_early <= st_t + r.duration_minutes <= b_late
        ]
        fits = any(
            b_early <= bt <= b_late
            and not any(_overlaps(bt, bt + b_dur, st_t, st_t + r.duration_minutes) for r, st_t in scheduled)
            for bt in break_starts
        )
        if not fits:
            return None

    return scheduled


class NaiveBaselineSolver:
    solver_name = "naive"

    def solve(
        self,
        db: Session | None,
        routing_service: CachedRoutingService,
        requests: list[TrainingRequestInput],
        resources: list[FleetResourceInput],
        config: SolverConfig,
    ) -> OptimizationResult:
        matrices, point_index_by_key, matrix_ms = _prepare_matrices(
            db, routing_service, requests, resources
        )
        t0 = perf_counter()

        ordered = sorted(
            requests,
            key=lambda r: (not r.locked, r.earliest_start_min, r.request_id),
        )
        seqs: dict[str, list[TrainingRequestInput]] = {r.vehicle_id: [] for r in resources}
        scheds: dict[str, list[tuple[TrainingRequestInput, int]]] = {r.vehicle_id: [] for r in resources}
        learner_intervals: dict[str, list[tuple[int, int]]] = {}
        instructor_intervals: dict[str, list[tuple[int, int]]] = {}
        unserved: list[UnservedRequestDiagnostic] = []

        for req in ordered:
            placed = False
            for res in resources:
                if not _is_compatible(req, res):
                    continue
                cand_seq = seqs[res.vehicle_id] + [req]
                # Temporarily exclude this vehicle's own instructor intervals from itself
                other_inst = {
                    k: v
                    for k, v in instructor_intervals.items()
                    if k != res.instructor_id
                }
                res_sched = _schedule_sequence(
                    res,
                    cand_seq,
                    matrices[res.vehicle_category],
                    point_index_by_key,
                    learner_intervals,
                    other_inst,
                )
                if res_sched is not None:
                    seqs[res.vehicle_id] = cand_seq
                    scheds[res.vehicle_id] = res_sched
                    last_req, last_st = res_sched[-1]
                    learner_intervals.setdefault(last_req.learner_id, []).append(
                        (last_st, last_st + last_req.duration_minutes)
                    )
                    instructor_intervals.setdefault(res.instructor_id, []).append(
                        (last_st, last_st + last_req.duration_minutes)
                    )
                    placed = True
                    break
            if not placed:
                unserved.append(
                    _diagnose_unserved(req, resources, matrices, point_index_by_key)
                )

        routes = [
            _build_route_for_sequence(
                res,
                scheds[res.vehicle_id],
                matrices[res.vehicle_category],
                point_index_by_key,
            )
            for res in resources
        ]
        solver_ms = round((perf_counter() - t0) * 1000.0, 2)
        vt0 = perf_counter()
        violations = validate_solution(
            requests, resources, routes, matrices, point_index_by_key
        )
        validation_ms = round((perf_counter() - vt0) * 1000.0, 2)
        obj = _compute_objective(requests, resources, routes, len(unserved), config)
        first_mat = next(iter(matrices.values())) if matrices else None
        return OptimizationResult(
            solver_name=self.solver_name,
            status="FEASIBLE" if not violations else "INFEASIBLE",
            routes=routes,
            unserved_requests=unserved,
            constraint_violations=violations,
            objective=obj,
            solver_ms=solver_ms,
            matrix_ms=matrix_ms,
            validation_ms=validation_ms,
            is_approximate=first_mat.is_approximate if first_mat else True,
            provider_name=first_mat.provider if first_mat else "none",
        )


class GreedyInsertionSolver:
    solver_name = "greedy"

    def solve(
        self,
        db: Session | None,
        routing_service: CachedRoutingService,
        requests: list[TrainingRequestInput],
        resources: list[FleetResourceInput],
        config: SolverConfig,
        *,
        precomputed: tuple[dict[str, TravelMatrix], dict[str, int], float] | None = None,
    ) -> OptimizationResult:
        if precomputed is not None:
            matrices, point_index_by_key, matrix_ms = precomputed
        else:
            matrices, point_index_by_key, matrix_ms = _prepare_matrices(
                db, routing_service, requests, resources
            )
        t0 = perf_counter()
        deadline = t0 + (config.time_limit_ms / 1000.0)

        ordered = sorted(requests, key=_fair_request_sort_key)
        seqs: dict[str, list[TrainingRequestInput]] = {r.vehicle_id: [] for r in resources}
        scheds: dict[str, list[tuple[TrainingRequestInput, int]]] = {r.vehicle_id: [] for r in resources}
        unserved: list[UnservedRequestDiagnostic] = []

        for req in ordered:
            if perf_counter() > deadline:
                unserved.append(
                    UnservedRequestDiagnostic(
                        request_id=req.request_id,
                        learner_id=req.learner_id,
                        reason_code="solver_budget_exceeded",
                        reason="Execution budget reached before request could be evaluated",
                    )
                )
                continue

            best_choice: (
                tuple[int, float, str, list[TrainingRequestInput], list[tuple[TrainingRequestInput, int]]]
                | None
            ) = None

            # Build global learner and instructor intervals excluding candidate vehicle
            for res in resources:
                if not _is_compatible(req, res):
                    continue
                mat = matrices[res.vehicle_category]
                cur_seq = seqs[res.vehicle_id]

                learner_intervals: dict[str, list[tuple[int, int]]] = {}
                instructor_intervals: dict[str, list[tuple[int, int]]] = {}
                for other_res in resources:
                    if other_res.vehicle_id == res.vehicle_id:
                        continue
                    for o_req, o_st in scheds[other_res.vehicle_id]:
                        learner_intervals.setdefault(o_req.learner_id, []).append(
                            (o_st, o_st + o_req.duration_minutes)
                        )
                        instructor_intervals.setdefault(other_res.instructor_id, []).append(
                            (o_st, o_st + o_req.duration_minutes)
                        )

                old_route = _build_route_for_sequence(
                    res, scheds[res.vehicle_id], mat, point_index_by_key
                )
                old_cost = (
                    old_route.total_deadhead_m * config.weight_deadhead_m
                    + math.ceil(old_route.total_deadhead_s / 60.0) * config.weight_deadhead_min
                    + old_route.total_idle_min * config.weight_idle_min
                )

                for pos in range(len(cur_seq) + 1):
                    cand_seq = cur_seq[:pos] + [req] + cur_seq[pos:]
                    cand_sched = _schedule_sequence(
                        res, cand_seq, mat, point_index_by_key, learner_intervals, instructor_intervals
                    )
                    if cand_sched is None:
                        continue
                    new_route = _build_route_for_sequence(
                        res, cand_sched, mat, point_index_by_key
                    )
                    pref_pen = 0
                    if req.preferred_instructor_id and req.preferred_instructor_id != res.instructor_id:
                        pref_pen += config.weight_preference_violation
                    if req.familiar_vehicle_id and req.familiar_vehicle_id != res.vehicle_id:
                        pref_pen += config.weight_preference_violation
                    if req.instructor_preference == "prefer_woman" and not instructor_matches_preference(
                        res.instructor_gender, "prefer_woman"
                    ):
                        pref_pen += config.weight_preference_violation
                    disruption_pen = 0
                    if not req.locked:
                        moved = False
                        if req.original_vehicle_id and req.original_vehicle_id != res.vehicle_id:
                            moved = True
                        if req.original_instructor_id and req.original_instructor_id != res.instructor_id:
                            moved = True
                        if req.original_start_min is not None:
                            placed_st = next(
                                (st_t for r_it, st_t in cand_sched if r_it.request_id == req.request_id),
                                None,
                            )
                            if placed_st is not None and placed_st != req.original_start_min:
                                moved = True
                                disruption_pen += abs(placed_st - req.original_start_min) * 20
                        if moved:
                            disruption_pen += 10_000
                    new_cost = (
                        new_route.total_deadhead_m * config.weight_deadhead_m
                        + math.ceil(new_route.total_deadhead_s / 60.0) * config.weight_deadhead_min
                        + new_route.total_idle_min * config.weight_idle_min
                        + pref_pen
                        + disruption_pen
                    )
                    delta = new_cost - old_cost
                    util_after = _resource_utilization(res, new_route.total_training_min)
                    candidate_key = (delta, round(util_after, 6), res.vehicle_id)
                    if best_choice is None or candidate_key < (
                        best_choice[0],
                        best_choice[1],
                        best_choice[2],
                    ):
                        best_choice = (delta, round(util_after, 6), res.vehicle_id, cand_seq, cand_sched)

            if best_choice is not None:
                _, _, vid, new_seq, new_sched = best_choice
                seqs[vid] = new_seq
                scheds[vid] = new_sched
            else:
                unserved.append(
                    _diagnose_unserved(req, resources, matrices, point_index_by_key)
                )

        routes = [
            _build_route_for_sequence(
                res,
                scheds[res.vehicle_id],
                matrices[res.vehicle_category],
                point_index_by_key,
            )
            for res in resources
        ]
        solver_ms = round((perf_counter() - t0) * 1000.0, 2)
        vt0 = perf_counter()
        violations = validate_solution(
            requests, resources, routes, matrices, point_index_by_key
        )
        validation_ms = round((perf_counter() - vt0) * 1000.0, 2)
        obj = _compute_objective(requests, resources, routes, len(unserved), config)
        first_mat = next(iter(matrices.values())) if matrices else None
        return OptimizationResult(
            solver_name=self.solver_name,
            status="FEASIBLE" if not violations else "INFEASIBLE",
            routes=routes,
            unserved_requests=unserved,
            constraint_violations=violations,
            objective=obj,
            solver_ms=solver_ms,
            matrix_ms=matrix_ms,
            validation_ms=validation_ms,
            is_approximate=first_mat.is_approximate if first_mat else True,
            provider_name=first_mat.provider if first_mat else "none",
        )


class OrToolsVrpSolver:
    solver_name = "ortools_gls"

    def solve(
        self,
        db: Session | None,
        routing_service: CachedRoutingService,
        requests: list[TrainingRequestInput],
        resources: list[FleetResourceInput],
        config: SolverConfig,
        *,
        precomputed: tuple[dict[str, TravelMatrix], dict[str, int], float] | None = None,
        warm_start_routes: list[CandidateRoute] | None = None,
    ) -> OptimizationResult:
        if precomputed is not None:
            matrices, point_index_by_key, matrix_ms = precomputed
        else:
            matrices, point_index_by_key, matrix_ms = _prepare_matrices(
                db, routing_service, requests, resources
            )
        t0 = perf_counter()

        active_res_indices = [idx for idx, r in enumerate(resources) if r.operational_ok]
        if not requests or not active_res_indices:
            routes = [
                CandidateRoute(
                    vehicle_id=r.vehicle_id,
                    fleet_code=r.fleet_code,
                    instructor_id=r.instructor_id,
                    instructor_name=r.instructor_name,
                    vehicle_category=r.vehicle_category,
                    stops=[],
                    total_deadhead_m=0,
                    total_deadhead_s=0,
                    total_idle_min=0,
                    total_training_min=0,
                )
                for r in resources
            ]
            unserved = [
                _diagnose_unserved(req, resources, matrices, point_index_by_key)
                for req in requests
            ]
            obj = _compute_objective(requests, resources, routes, len(unserved), config)
            first_mat = next(iter(matrices.values())) if matrices else None
            return OptimizationResult(
                solver_name=self.solver_name,
                status="OPTIMAL" if not unserved else "FEASIBLE",
                routes=routes,
                unserved_requests=unserved,
                constraint_violations=[],
                objective=obj,
                solver_ms=round((perf_counter() - t0) * 1000.0, 2),
                matrix_ms=matrix_ms,
                is_approximate=first_mat.is_approximate if first_mat else True,
                provider_name=first_mat.provider if first_mat else "none",
            )

        # Build OR-Tools RoutingModel over active resources
        active_resources = [resources[i] for i in active_res_indices]
        num_v = len(active_resources)
        num_r = len(requests)
        total_nodes = 2 * num_v + num_r
        starts = list(range(num_v))
        ends = list(range(num_v, 2 * num_v))

        manager = pywrapcp.RoutingIndexManager(total_nodes, num_v, starts, ends)
        routing = pywrapcp.RoutingModel(manager)

        def _node_key(node: int, is_arrival: bool) -> str:
            if node < num_v:
                res = active_resources[node]
                return GeoPoint(res.start_lat, res.start_lon).key
            if node < 2 * num_v:
                res = active_resources[node - num_v]
                lat = res.end_lat if res.end_lat is not None else res.start_lat
                lon = res.end_lon if res.end_lon is not None else res.start_lon
                return GeoPoint(lat, lon).key
            req = requests[node - 2 * num_v]
            if is_arrival:
                return GeoPoint(req.pickup_lat, req.pickup_lon).key
            return GeoPoint(req.effective_dropoff_lat, req.effective_dropoff_lon).key

        BIG_INFEASIBLE = 100_000_000

        # Vehicle-specific distance/cost + time transit callbacks
        for v_idx, res in enumerate(active_resources):
            mat = matrices[res.vehicle_category]

            def make_cost_cb(r_res: FleetResourceInput, r_mat: TravelMatrix):
                def cb(from_index: int, to_index: int) -> int:
                    fn = manager.IndexToNode(from_index)
                    tn = manager.IndexToNode(to_index)
                    fk = _node_key(fn, is_arrival=False)
                    tk = _node_key(tn, is_arrival=True)
                    d_m, d_s, unreach = _travel_edge(r_mat, point_index_by_key, fk, tk)
                    if unreach:
                        return BIG_INFEASIBLE
                    d_min = math.ceil(d_s / 60.0) if d_s > 0 else 0
                    cost = d_m * config.weight_deadhead_m + d_min * config.weight_deadhead_min
                    if tn >= 2 * num_v:
                        req = requests[tn - 2 * num_v]
                        if req.preferred_instructor_id and req.preferred_instructor_id != r_res.instructor_id:
                            cost += config.weight_preference_violation
                        if req.familiar_vehicle_id and req.familiar_vehicle_id != r_res.vehicle_id:
                            cost += config.weight_preference_violation
                        if req.instructor_preference == "prefer_woman" and not instructor_matches_preference(
                            r_res.instructor_gender, "prefer_woman"
                        ):
                            cost += config.weight_preference_violation
                        if not req.locked and (
                            (req.original_vehicle_id and req.original_vehicle_id != r_res.vehicle_id)
                            or (req.original_instructor_id and req.original_instructor_id != r_res.instructor_id)
                        ):
                            cost += 10_000
                    return cost

                return cb

            cb_idx = routing.RegisterTransitCallback(make_cost_cb(res, mat))
            routing.SetArcCostEvaluatorOfVehicle(cb_idx, v_idx)

        def make_time_cb(v_idx: int):
            r_res = active_resources[v_idx]
            r_mat = matrices[r_res.vehicle_category]

            def time_cb(from_index: int, to_index: int) -> int:
                fn = manager.IndexToNode(from_index)
                tn = manager.IndexToNode(to_index)
                fk = _node_key(fn, is_arrival=False)
                tk = _node_key(tn, is_arrival=True)
                _, d_s, unreach = _travel_edge(r_mat, point_index_by_key, fk, tk)
                if unreach:
                    return 10_000
                travel_min = math.ceil(d_s / 60.0) if d_s > 0 else 0
                service_min = 0
                if fn >= 2 * num_v:
                    req = requests[fn - 2 * num_v]
                    service_min = req.duration_minutes + r_res.turnaround_buffer_min
                return service_min + travel_min

            return time_cb

        time_cb_indices = [
            routing.RegisterTransitCallback(make_time_cb(v_idx)) for v_idx in range(num_v)
        ]
        routing.AddDimensionWithVehicleTransits(
            time_cb_indices,
            1440,  # slack (waiting)
            1440,  # max end time
            False,
            "Time",
        )
        time_dim = routing.GetDimensionOrDie("Time")
        time_dim.SetGlobalSpanCostCoefficient(0)

        for v_idx, res in enumerate(active_resources):
            time_dim.SetSpanCostCoefficientForVehicle(1, v_idx)
            sorted_shifts = sorted(res.shift_intervals, key=lambda s: s[0])
            s_min = min((s[0] for s in sorted_shifts), default=0)
            s_max = max((s[1] for s in sorted_shifts), default=1440)
            start_idx = routing.Start(v_idx)
            end_idx = routing.End(v_idx)
            time_dim.CumulVar(start_idx).SetRange(s_min, s_max)
            time_dim.CumulVar(end_idx).SetRange(s_min, s_max)

            # Mandatory breaks, unavailable gaps, and split-shift gaps via OR-Tools break intervals
            breaks = []
            solver = routing.solver()
            for idx_s in range(len(sorted_shifts) - 1):
                gap_start = sorted_shifts[idx_s][1]
                gap_end = sorted_shifts[idx_s + 1][0]
                if gap_end > gap_start:
                    breaks.append(
                        solver.FixedDurationIntervalVar(
                            gap_start,
                            gap_start,
                            gap_end - gap_start,
                            False,
                            f"split_gap_{v_idx}_{gap_start}",
                        )
                    )
            for b_early, b_late, b_dur in res.mandatory_breaks:
                breaks.append(
                    solver.FixedDurationIntervalVar(
                        b_early, b_late, b_dur, False, f"break_{v_idx}_{b_early}"
                    )
                )
            for u0, u1 in res.unavailable_intervals:
                breaks.append(
                    solver.FixedDurationIntervalVar(
                        u0, u0, max(1, u1 - u0), False, f"unavail_{v_idx}_{u0}"
                    )
                )
            if breaks:
                node_visit_transit = [0] * routing.Size()
                for r_i, req in enumerate(requests):
                    node_visit_transit[manager.NodeToIndex(2 * num_v + r_i)] = (
                        req.duration_minutes + res.turnaround_buffer_min
                    )
                time_dim.SetBreakIntervalsOfVehicle(breaks, v_idx, node_visit_transit)

        for r_i, req in enumerate(requests):
            node = 2 * num_v + r_i
            idx = manager.NodeToIndex(node)
            allowed = [
                v_idx
                for v_idx, res in enumerate(active_resources)
                if _is_compatible(req, res)
            ]
            if not allowed:
                routing.AddDisjunction([idx], config.weight_unserved)
                routing.VehicleVar(idx).SetValues([-1])
                time_dim.CumulVar(idx).SetRange(req.earliest_start_min, req.latest_start_min)
                continue

            if req.locked and req.locked_start_min is not None:
                time_dim.CumulVar(idx).SetRange(req.locked_start_min, req.locked_start_min)
            else:
                time_dim.CumulVar(idx).SetRange(req.earliest_start_min, req.latest_start_min)
            penalty = (
                config.weight_disruption
                if req.locked
                else config.weight_unserved + _unserved_priority_bonus(req)
            )
            routing.AddDisjunction([idx], penalty)
            routing.VehicleVar(idx).SetValues(allowed + [-1])

        search_params = pywrapcp.DefaultRoutingSearchParameters()
        search_params.first_solution_strategy = (
            routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        )
        search_params.local_search_metaheuristic = (
            routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        )
        search_params.time_limit.FromMilliseconds(max(50, config.time_limit_ms))

        solution = None
        if warm_start_routes:
            req_idx_by_id = {req.request_id: idx for idx, req in enumerate(requests)}
            route_by_vid = {rt.vehicle_id: rt for rt in warm_start_routes}
            init_routes = []
            for res in active_resources:
                rt = route_by_vid.get(res.vehicle_id)
                init_routes.append(
                    [
                        manager.NodeToIndex(2 * num_v + req_idx_by_id[st.request_id])
                        for st in (rt.stops if rt else [])
                        if st.request_id in req_idx_by_id
                    ]
                )
            initial_assignment = routing.ReadAssignmentFromRoutes(init_routes, True)
            if initial_assignment is not None:
                solution = routing.SolveFromAssignmentWithParameters(
                    initial_assignment, search_params
                )
        if solution is None:
            solution = routing.SolveWithParameters(search_params)
        if solution is None:
            # Deterministic fallback to GreedyInsertionSolver if OR-Tools finds no assignment
            return GreedyInsertionSolver().solve(
                db,
                routing_service,
                requests,
                resources,
                config,
                precomputed=(matrices, point_index_by_key, matrix_ms),
            )

        seqs_by_vid: dict[str, list[tuple[TrainingRequestInput, int]]] = {
            r.vehicle_id: [] for r in resources
        }
        served_ids: set[str] = set()
        for v_idx, res in enumerate(active_resources):
            idx = routing.Start(v_idx)
            while not routing.IsEnd(idx):
                node = manager.IndexToNode(idx)
                if node >= 2 * num_v:
                    req = requests[node - 2 * num_v]
                    start_t = solution.Min(time_dim.CumulVar(idx))
                    seqs_by_vid[res.vehicle_id].append((req, start_t))
                    served_ids.add(req.request_id)
                idx = solution.Value(routing.NextVar(idx))

        routes = [
            _build_route_for_sequence(
                res,
                seqs_by_vid[res.vehicle_id],
                matrices[res.vehicle_category],
                point_index_by_key,
            )
            for res in resources
        ]
        solver_ms = round((perf_counter() - t0) * 1000.0, 2)
        vt0 = perf_counter()
        violations = validate_solution(
            requests, resources, routes, matrices, point_index_by_key
        )
        validation_ms = round((perf_counter() - vt0) * 1000.0, 2)
        if violations:
            # If split shifts / learner overlaps across vehicles caused a violation,
            # repair cleanly via GreedyInsertionSolver which enforces all cross-vehicle overlaps.
            greedy_res = GreedyInsertionSolver().solve(
                db,
                routing_service,
                requests,
                resources,
                config,
                precomputed=(matrices, point_index_by_key, matrix_ms),
            )
            greedy_res.metadata["fallback_from_ortools_violations"] = violations
            return greedy_res

        unserved = [
            _diagnose_unserved(req, resources, matrices, point_index_by_key)
            for req in requests
            if req.request_id not in served_ids
        ]
        obj = _compute_objective(requests, resources, routes, len(unserved), config)
        first_mat = next(iter(matrices.values())) if matrices else None
        return OptimizationResult(
            solver_name=self.solver_name,
            status="OPTIMAL" if not unserved and solver_ms < config.time_limit_ms else "FEASIBLE",
            routes=routes,
            unserved_requests=unserved,
            constraint_violations=violations,
            objective=obj,
            solver_ms=solver_ms,
            matrix_ms=matrix_ms,
            validation_ms=validation_ms,
            is_approximate=first_mat.is_approximate if first_mat else True,
            provider_name=first_mat.provider if first_mat else "none",
        )


class HybridSolver:
    solver_name = "hybrid"

    def solve(
        self,
        db: Session | None,
        routing_service: CachedRoutingService,
        requests: list[TrainingRequestInput],
        resources: list[FleetResourceInput],
        config: SolverConfig,
    ) -> OptimizationResult:
        precomputed = _prepare_matrices(db, routing_service, requests, resources)
        _, _, matrix_ms = precomputed
        t0 = perf_counter()

        greedy_budget = max(50, min(config.time_limit_ms - 50, int(config.time_limit_ms * 0.7)))
        greedy_cfg = SolverConfig(
            solver_name="greedy",
            time_limit_ms=greedy_budget,
            weight_unserved=config.weight_unserved,
            weight_disruption=config.weight_disruption,
            weight_deadhead_m=config.weight_deadhead_m,
            weight_deadhead_min=config.weight_deadhead_min,
            weight_idle_min=config.weight_idle_min,
            weight_preference_violation=config.weight_preference_violation,
            weight_workload_imbalance=config.weight_workload_imbalance,
        )
        greedy_res = GreedyInsertionSolver().solve(
            db, routing_service, requests, resources, greedy_cfg, precomputed=precomputed
        )

        candidates: list[OptimizationResult] = []
        if not greedy_res.constraint_violations:
            candidates.append(greedy_res)

        elapsed_ms = (perf_counter() - t0) * 1000.0
        rem_ms = int(config.time_limit_ms - elapsed_ms - 30)
        if rem_ms >= 50 and requests and any(r.operational_ok for r in resources):
            ort_cfg = SolverConfig(
                solver_name="ortools_gls",
                time_limit_ms=rem_ms,
                weight_unserved=config.weight_unserved,
                weight_disruption=config.weight_disruption,
                weight_deadhead_m=config.weight_deadhead_m,
                weight_deadhead_min=config.weight_deadhead_min,
                weight_idle_min=config.weight_idle_min,
                weight_preference_violation=config.weight_preference_violation,
                weight_workload_imbalance=config.weight_workload_imbalance,
            )
            ort_res = OrToolsVrpSolver().solve(
                db,
                routing_service,
                requests,
                resources,
                ort_cfg,
                precomputed=precomputed,
                warm_start_routes=greedy_res.routes if not greedy_res.constraint_violations else None,
            )
            if not ort_res.constraint_violations:
                candidates.append(ort_res)

        best = (
            min(candidates, key=lambda c: c.objective.total)
            if candidates
            else greedy_res
        )
        total_solver_ms = round((perf_counter() - t0) * 1000.0, 2)
        total_val_ms = round(sum(c.validation_ms for c in candidates) or greedy_res.validation_ms, 2)
        best.solver_name = self.solver_name
        best.solver_ms = total_solver_ms
        best.matrix_ms = matrix_ms
        best.validation_ms = total_val_ms
        best.metadata["selected_candidate"] = (
            "ortools_gls"
            if len(candidates) > 1 and best is candidates[1]
            else "greedy"
        )
        best.metadata["candidates"] = [
            {"solver": c.solver_name, "objective_total": c.objective.total, "solver_ms": c.solver_ms}
            for c in candidates
        ]
        return best


def solve_fleet_routes(
    db: Session | None,
    routing_service: CachedRoutingService,
    requests: list[TrainingRequestInput],
    resources: list[FleetResourceInput],
    config: SolverConfig | None = None,
) -> OptimizationResult:
    cfg = config or SolverConfig()
    if cfg.solver_name == "naive":
        return NaiveBaselineSolver().solve(db, routing_service, requests, resources, cfg)
    if cfg.solver_name == "greedy":
        return GreedyInsertionSolver().solve(db, routing_service, requests, resources, cfg)
    if cfg.solver_name == "ortools_gls":
        return OrToolsVrpSolver().solve(db, routing_service, requests, resources, cfg)
    return HybridSolver().solve(db, routing_service, requests, resources, cfg)
