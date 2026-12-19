"""Instructor gender and learner instructor preference constants & helpers."""

from typing import Literal

INSTRUCTOR_GENDERS = (
    "woman",
    "man",
    "non_binary",
    "another_identity",
    "prefer_not_to_disclose",
    "not_specified",
)

InstructorGender = Literal[
    "woman",
    "man",
    "non_binary",
    "another_identity",
    "prefer_not_to_disclose",
    "not_specified",
]

_GENDER_ALIASES = {
    "female": "woman",
    "woman": "woman",
    "male": "man",
    "man": "man",
    "non_binary": "non_binary",
    "non-binary": "non_binary",
    "another_identity": "another_identity",
    "prefer_not_to_disclose": "prefer_not_to_disclose",
    "prefer_not_to_say": "prefer_not_to_disclose",
    "not_specified": "not_specified",
    "": "not_specified",
}

INSTRUCTOR_PREFERENCES = ("no_preference", "prefer_woman", "woman_only")

InstructorPreference = Literal["no_preference", "prefer_woman", "woman_only"]


def normalize_gender(value: str | None) -> str:
    if value is None:
        return "not_specified"
    key = value.strip().lower().replace(" ", "_")
    if key in _GENDER_ALIASES:
        return _GENDER_ALIASES[key]
    raise ValueError(f"Unsupported gender option: {value}")


def normalize_instructor_preference(
    value: str | None, *, allow_none: bool = False
) -> str | None:
    if value is None:
        return None if allow_none else "no_preference"
    key = value.strip().lower().replace(" ", "_")
    if not key:
        return None if allow_none else "no_preference"
    if key in INSTRUCTOR_PREFERENCES:
        return key
    raise ValueError(f"Unsupported instructor preference: {value}")


def resolve_effective_preference(
    enrollment_pref: str | None,
    learner_pref: str | None = None,
    explicit_pref: str | None = None,
) -> str:
    """
    Precedence: explicit booking override -> enrollment-specific -> learner default -> no_preference.
    """
    for candidate in (explicit_pref, enrollment_pref, learner_pref):
        if candidate and candidate in INSTRUCTOR_PREFERENCES:
            return candidate
    return "no_preference"


def is_learner_eligible_for_woman_preference(learner_gender: str | None) -> bool:
    """Only learners who explicitly identify as 'woman' are eligible for the standard feature."""
    try:
        return normalize_gender(learner_gender) == "woman"
    except ValueError:
        return False


def validate_preference_eligibility(
    learner_gender: str | None,
    preference: str | None,
    *,
    field: str = "instructor_preference",
) -> str:
    """
    Centralized backend eligibility check.
    Rejects 'prefer_woman' or 'woman_only' unless the learner identifies as 'woman'.
    """
    pref = normalize_instructor_preference(preference) or "no_preference"
    if pref in ("prefer_woman", "woman_only") and not is_learner_eligible_for_woman_preference(
        learner_gender
    ):
        from app.core.contact_validation import raise_field_error

        raise_field_error(
            field,
            "INELIGIBLE_PREFERENCE",
            "Women instructor preferences are available only when the learner identifies as a woman. Contact school staff for individual accommodation requests.",
            status_code=422,
        )
    return pref


def instructor_matches_preference(
    gender: str | None,
    preference: str | None,
    *,
    accommodation_participating: bool = True,
) -> bool:
    """
    Only instructors who explicitly identify as 'woman' and participate in the
    accommodation workflow satisfy 'woman_only' or 'prefer_woman'.
    Unspecified or non-woman genders never satisfy 'woman_only'.
    """
    pref = preference or "no_preference"
    if pref == "no_preference":
        return True
    if not accommodation_participating:
        return False
    try:
        g = normalize_gender(gender)
    except ValueError:
        return False
    if pref in ("woman_only", "prefer_woman"):
        return g == "woman"
    return True
