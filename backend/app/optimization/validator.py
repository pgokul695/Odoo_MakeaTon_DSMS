import math

from app.core.preferences import instructor_matches_preference
from app.integrations.routing import GeoPoint, TravelMatrix
from app.optimization.models import (
    CandidateRoute,
    FleetResourceInput,
    TrainingRequestInput,
)


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def _fits_shift_and_unavail(
    res: FleetResourceInput, start_min: int, end_min: int
) -> bool:
    in_shift = any(s0 <= start_min and end_min <= s1 for s0, s1 in res.shift_intervals)
    if not in_shift:
        return False
    for u0, u1 in res.unavailable_intervals:
        if _overlaps(start_min, end_min, u0, u1):
            return False
    return True


def validate_solution(
    requests: list[TrainingRequestInput],
    resources: list[FleetResourceInput],
    routes: list[CandidateRoute],
    matrix_by_category: dict[str, TravelMatrix],
    point_index_by_key: dict[str, int],
) -> list[str]:
    """
    Independent hard-constraint validator. Returns a list of human-readable
    constraint violations (empty list means solution is strictly feasible).
    """
    violations: list[str] = []
    req_map = {r.request_id: r for r in requests}
    res_map = {r.vehicle_id: r for r in resources}

    seen_requests: set[str] = set()
    learner_intervals: dict[str, list[tuple[int, int]]] = {}
    instructor_intervals: dict[str, list[tuple[int, int]]] = {}

    for route in routes:
        res = res_map.get(route.vehicle_id)
        if not res:
            violations.append(f"Unknown vehicle {route.vehicle_id}")
            continue
        if not res.operational_ok and route.stops:
            violations.append(f"Non-operational vehicle {res.fleet_code} assigned stops")
            continue

        mat = matrix_by_category.get(res.vehicle_category) or next(
            iter(matrix_by_category.values())
        )
        prev_key = GeoPoint(res.start_lat, res.start_lon).key
        prev_end_min = min((s[0] for s in res.shift_intervals), default=0)

        for stop in route.stops:
            req = req_map.get(stop.request_id)
            if not req:
                violations.append(f"Unknown request {stop.request_id}")
                continue
            if stop.request_id in seen_requests:
                violations.append(f"Duplicate assignment for request {stop.request_id}")
            seen_requests.add(stop.request_id)

            if req.vehicle_category != res.vehicle_category:
                violations.append(
                    f"Vehicle category mismatch for {req.request_id}: "
                    f"{res.vehicle_category} != {req.vehicle_category}"
                )
            if (
                req.required_qualification
                and req.required_qualification not in res.instructor_qualifications
            ):
                violations.append(
                    f"Instructor {res.instructor_name} lacks qualification "
                    f"{req.required_qualification}"
                )
            if req.instructor_preference == "woman_only" and not instructor_matches_preference(
                res.instructor_gender, "woman_only"
            ):
                violations.append(
                    f"Strict woman_only preference violated for {req.request_id} "
                    f"by instructor {res.instructor_name}"
                )
            if stop.start_min < req.earliest_start_min or stop.start_min > req.latest_start_min:
                violations.append(
                    f"Time window violated for {req.request_id}: "
                    f"start={stop.start_min} not in [{req.earliest_start_min}, {req.latest_start_min}]"
                )
            if stop.end_min - stop.start_min < req.duration_minutes:
                violations.append(f"Insufficient duration for {req.request_id}")
            if not _fits_shift_and_unavail(res, stop.start_min, stop.end_min):
                violations.append(
                    f"Shift or unavailability violated for {res.fleet_code} at {req.request_id}"
                )

            # Temporal travel feasibility from previous location
            pickup_key = GeoPoint(req.pickup_lat, req.pickup_lon).key
            dropoff_key = GeoPoint(req.effective_dropoff_lat, req.effective_dropoff_lon).key
            pi = point_index_by_key[prev_key]
            pj = point_index_by_key[pickup_key]
            dur_s = mat.durations_s[pi][pj]
            if dur_s is None:
                violations.append(f"Unreachable pickup for {req.request_id}")
            else:
                travel_min = math.ceil(dur_s / 60.0) if dur_s > 0 else 0
                earliest_possible = prev_end_min + travel_min
                if stop.start_min < earliest_possible:
                    violations.append(
                        f"Temporal travel infeasible for {req.request_id}: "
                        f"start={stop.start_min} < earliest={earliest_possible}"
                    )

            # Overlap checks for learner and instructor
            for l0, l1 in learner_intervals.get(req.learner_id, []):
                if _overlaps(stop.start_min, stop.end_min, l0, l1):
                    violations.append(f"Overlapping lesson for learner {req.learner_id}")
            learner_intervals.setdefault(req.learner_id, []).append(
                (stop.start_min, stop.end_min)
            )

            for i0, i1 in instructor_intervals.get(res.instructor_id, []):
                if _overlaps(stop.start_min, stop.end_min, i0, i1):
                    violations.append(
                        f"Overlapping assignment for instructor {res.instructor_name}"
                    )
            instructor_intervals.setdefault(res.instructor_id, []).append(
                (stop.start_min, stop.end_min)
            )

            # Locked check
            if req.locked:
                if req.locked_vehicle_id and req.locked_vehicle_id != res.vehicle_id:
                    violations.append(f"Locked vehicle changed for {req.request_id}")
                if req.locked_instructor_id and req.locked_instructor_id != res.instructor_id:
                    violations.append(f"Locked instructor changed for {req.request_id}")
                if req.locked_start_min is not None and req.locked_start_min != stop.start_min:
                    violations.append(f"Locked start time changed for {req.request_id}")

            prev_key = dropoff_key
            prev_end_min = stop.end_min + res.turnaround_buffer_min

        # Verify mandatory breaks can fit cleanly around stops
        for b_early, b_late, b_dur in res.mandatory_breaks:
            # Check if there exists a start t in [b_early, b_late] where [t, t+b_dur]
            # does not overlap any stop on this route
            candidate_starts = [b_early] + [
                s.end_min for s in route.stops if b_early <= s.end_min <= b_late
            ]
            fits_break = False
            for t in candidate_starts:
                if b_early <= t <= b_late and not any(
                    _overlaps(t, t + b_dur, s.start_min, s.end_min) for s in route.stops
                ):
                    fits_break = True
                    break
            if not fits_break:
                violations.append(
                    f"Mandatory break [{b_early}-{b_late}, {b_dur}m] violated on {res.fleet_code}"
                )

    return violations
