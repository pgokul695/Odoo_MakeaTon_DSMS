"""Structured vehicle class, transmission, and training category compatibility."""

TRAINING_CATEGORIES = {
    "manual_car": ("car", "manual"),
    "automatic_car": ("car", "automatic"),
    "scooter": ("two_wheeler", "automatic"),
    "geared_motorcycle": ("two_wheeler", "manual"),
    "heavy_vehicle": ("heavy_vehicle", None),
}


def derive_training_category(
    vehicle_category: str | None, transmission: str | None
) -> str:
    vc = (vehicle_category or "").strip().lower()
    tr = (transmission or "").strip().lower()
    if vc == "car":
        if tr == "automatic":
            return "automatic_car"
        if tr == "manual":
            return "manual_car"
        return "car_review_required"
    if vc == "two_wheeler":
        if tr in ("automatic", "cvt"):
            return "scooter"
        if tr == "manual":
            return "geared_motorcycle"
        return "two_wheeler_review_required"
    if vc == "heavy_vehicle":
        return "heavy_vehicle"
    return vc or "unknown"


def normalize_requirement(
    req_category: str | None, req_transmission: str | None = None
) -> tuple[str | None, str | None]:
    rc = (req_category or "").strip().lower() or None
    rt = (req_transmission or "").strip().lower() or None
    if rc in TRAINING_CATEGORIES:
        mapped_cat, mapped_tr = TRAINING_CATEGORIES[rc]
        return mapped_cat, rt or mapped_tr
    if rc in ("any", "none", ""):
        return None, rt
    return rc, rt


def is_vehicle_compatible(
    *,
    req_category: str | None,
    req_transmission: str | None,
    veh_category: str | None,
    veh_transmission: str | None,
    allow_auto_for_manual: bool = False,
) -> tuple[bool, str | None]:
    target_cat, target_tr = normalize_requirement(req_category, req_transmission)
    vc = (veh_category or "").strip().lower()
    vt = (veh_transmission or "").strip().lower()

    if target_cat and vc != target_cat:
        return False, f"Requires {target_cat} vehicle (got {vc})"

    if target_tr:
        if target_tr == "manual" and vt == "automatic" and allow_auto_for_manual:
            return True, None
        if target_tr == "automatic" and vc == "two_wheeler" and vt == "cvt":
            return True, None
        if vt != target_tr:
            return (
                False,
                f"Requires {target_tr} transmission (vehicle is {vt or 'unspecified'})",
            )
    return True, None


def instructor_supports_vehicle(
    instructor_categories: list[str] | None,
    veh_category: str | None,
    veh_transmission: str | None,
) -> bool:
    if not instructor_categories:
        return True
    cats = {c.strip().lower() for c in instructor_categories if c}
    if not cats:
        return True
    vc = (veh_category or "").strip().lower()
    tc = derive_training_category(veh_category, veh_transmission)
    if tc in cats:
        return True
    # Legacy broad category grants ("car", "two_wheeler") remain compatible
    if vc in cats:
        return True
    return False


def eligible_vehicle_categories_for_course(
    course_category: str | None,
) -> list[str]:
    cat = (course_category or "").strip().lower()
    if cat in ("car", "two_wheeler", "heavy_vehicle"):
        return [cat]
    return ["car", "two_wheeler", "heavy_vehicle"]


def resolve_course_compatible_vehicle_interest(
    course_category: str | None,
    requested_interest: str | None,
) -> str | None:
    req = (requested_interest or "").strip().lower() or None
    if not course_category:
        return req
    eligible = eligible_vehicle_categories_for_course(course_category)
    if req is None:
        return eligible[0] if len(eligible) == 1 else None
    if req not in eligible:
        raise ValueError("Select a vehicle category compatible with your chosen course.")
    return req
