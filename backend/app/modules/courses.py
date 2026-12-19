from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.pagination import paginate_scalars, resolve_sort

from app.core.permissions import Actor, Manager, Member
from app.core.security import audit, require
from app.db.models import Course, CourseActivityRequirement, ResourceDomainEvent
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/courses")

ActivityType = Literal[
    "practical_driving",
    "practical_riding",
    "theory",
    "road_signs",
    "simulator",
    "trial",
    "mock_test",
    "driving_test",
    "extra_lesson",
    "refresher",
]


class ActivityRequirementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    activity_type: ActivityType
    session_count: int = Field(ge=1, le=200)
    duration_minutes: int = Field(ge=10, le=240)
    vehicle_category: Literal["two_wheeler", "car", "any", "none"] = "any"
    required_qualification: str | None = Field(None, max_length=64)
    resource_type: Literal[
        "vehicle_and_instructor", "instructor_only", "simulator", "classroom"
    ] = "vehicle_and_instructor"
    pickup_supported: bool = False
    consumes_entitlement: bool = True


class CourseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    vehicle_category: Literal["two_wheeler", "car", "refresher", "other"]
    pricing_model: Literal["package", "per_lesson"] = "package"
    base_price_paise: int = Field(ge=0)
    extra_lesson_price_paise: int = Field(default=45000, ge=0)
    cancellation_hours: int = Field(default=3, ge=0, le=168)
    practical_lesson_count: int = Field(ge=1, le=200)
    lesson_duration_minutes: int = Field(ge=15, le=240)
    additional_sessions: dict[str, Any] = Field(default_factory=dict)
    included_services: list[str] = Field(default_factory=list, max_length=20)
    activity_requirements: list[ActivityRequirementInput] = Field(
        default_factory=list, max_length=20
    )
    active: bool = True


class CourseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=2, max_length=120)
    description: str | None = Field(None, min_length=1, max_length=1000)
    base_price_paise: int | None = Field(None, ge=0)
    extra_lesson_price_paise: int | None = Field(None, ge=0)
    cancellation_hours: int | None = Field(None, ge=0, le=168)
    practical_lesson_count: int | None = Field(None, ge=1, le=200)
    lesson_duration_minutes: int | None = Field(None, ge=15, le=240)
    additional_sessions: dict[str, Any] | None = None
    included_services: list[str] | None = Field(None, max_length=20)
    activity_requirements: list[ActivityRequirementInput] | None = Field(
        None, max_length=20
    )
    active: bool | None = None


def serialize_course(db: Session, c: Course) -> dict:
    reqs = db.scalars(
        select(CourseActivityRequirement).filter_by(
            school_id=c.school_id, course_id=c.id
        )
    ).all()
    return {
        "id": str(c.id),
        "code": c.code,
        "name": c.name,
        "description": c.description,
        "vehicle_category": c.vehicle_category,
        "pricing_model": c.pricing_model,
        "base_price_paise": c.base_price_paise,
        "extra_lesson_price_paise": c.extra_lesson_price_paise,
        "cancellation_hours": c.cancellation_hours,
        "practical_lesson_count": c.practical_lesson_count,
        "lesson_duration_minutes": c.lesson_duration_minutes,
        "additional_sessions": c.additional_sessions or {},
        "included_services": c.included_services or [],
        "activity_requirements": [
            {
                "id": str(r.id),
                "activity_type": r.activity_type,
                "session_count": r.session_count,
                "duration_minutes": r.duration_minutes,
                "vehicle_category": r.vehicle_category,
                "required_qualification": r.required_qualification,
                "resource_type": r.resource_type,
                "pickup_supported": r.pickup_supported,
                "consumes_entitlement": r.consumes_entitlement,
            }
            for r in reqs
        ],
        "active": c.active,
        "version": c.version,
    }


def _sync_requirements(
    db: Session,
    c: Course,
    items: list[ActivityRequirementInput],
) -> None:
    db.execute(
        delete(CourseActivityRequirement).filter_by(
            school_id=c.school_id, course_id=c.id
        )
    )
    for item in items:
        db.add(
            CourseActivityRequirement(
                school_id=c.school_id,
                course_id=c.id,
                **item.model_dump(),
            )
        )


@router.get("")
def list_courses(
    db: DB,
    m: Member,
    include_inactive: bool = Query(False),
):
    stmt = select(Course).filter_by(school_id=m.school_id)
    if not include_inactive:
        stmt = stmt.filter_by(active=True)
    rows = db.scalars(stmt.order_by(Course.base_price_paise.asc())).all()
    return {"items": [serialize_course(db, c) for c in rows]}


@router.get("/paged")
def list_courses_paged(
    db: DB,
    m: Member,
    q: str = Query("", max_length=120),
    category: str = Query("all"),
    include_inactive: bool = Query(False),
    sort_by: Literal["name", "price", "lessons"] = Query("price"),
    sort_dir: Literal["asc", "desc"] = Query("asc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    stmt = select(Course).filter_by(school_id=m.school_id)
    if not include_inactive:
        stmt = stmt.filter_by(active=True)
    if category != "all":
        stmt = stmt.filter_by(vehicle_category=category)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.filter((Course.name.ilike(pat)) | (Course.code.ilike(pat)))
    p_col, s_col = resolve_sort(
        sort_by,
        sort_dir,
        {
            "name": Course.name,
            "price": Course.base_price_paise,
            "lessons": Course.practical_lesson_count,
        },
        "price",
        Course.id,
    )
    rows, meta = paginate_scalars(db, stmt.order_by(p_col, s_col), page=page, page_size=page_size)
    return {"items": [serialize_course(db, c) for c in rows], **meta}


@router.post("", status_code=201)
def create_course(data: CourseCreate, db: DB, m: Manager, actor: Actor):
    code = data.code.strip().upper()
    existing = db.scalar(select(Course).filter_by(school_id=m.school_id, code=code))
    require(existing is None, 409, "Course code already exists")
    c = Course(
        school_id=m.school_id,
        code=code,
        name=data.name.strip(),
        description=data.description.strip(),
        vehicle_category=data.vehicle_category,
        pricing_model=data.pricing_model,
        base_price_paise=data.base_price_paise,
        extra_lesson_price_paise=data.extra_lesson_price_paise,
        cancellation_hours=data.cancellation_hours,
        practical_lesson_count=data.practical_lesson_count,
        lesson_duration_minutes=data.lesson_duration_minutes,
        additional_sessions=data.additional_sessions,
        included_services=data.included_services,
        active=data.active,
    )
    db.add(c)
    db.flush()
    if data.activity_requirements:
        _sync_requirements(db, c, data.activity_requirements)
    else:
        default_act = (
            "practical_riding"
            if data.vehicle_category == "two_wheeler"
            else ("refresher" if data.vehicle_category == "refresher" else "practical_driving")
        )
        _sync_requirements(
            db,
            c,
            [
                ActivityRequirementInput(
                    activity_type=default_act,
                    session_count=data.practical_lesson_count,
                    duration_minutes=data.lesson_duration_minutes,
                    vehicle_category="two_wheeler"
                    if data.vehicle_category == "two_wheeler"
                    else "car",
                )
            ],
        )
    audit(db, "course.created", c, actor, m.school_id, code=code)
    return serialize_course(db, c)


@router.patch("/{course_id}")
def update_course(
    course_id: UUID,
    data: CourseUpdate,
    db: DB,
    m: Manager,
    actor: Actor,
):
    c = db.scalar(select(Course).filter_by(school_id=m.school_id, id=course_id))
    require(c is not None, 404, "Course unavailable")
    terms_changed = False
    for field in (
        "name",
        "description",
        "base_price_paise",
        "extra_lesson_price_paise",
        "cancellation_hours",
        "practical_lesson_count",
        "lesson_duration_minutes",
        "additional_sessions",
        "included_services",
        "active",
    ):
        if field in data.model_fields_set:
            val = getattr(data, field)
            if (
                field
                in (
                    "base_price_paise",
                    "extra_lesson_price_paise",
                    "cancellation_hours",
                    "practical_lesson_count",
                    "lesson_duration_minutes",
                    "additional_sessions",
                    "included_services",
                )
                and getattr(c, field) != val
            ):
                terms_changed = True
            setattr(c, field, val)
    if data.activity_requirements is not None:
        _sync_requirements(db, c, data.activity_requirements)
        terms_changed = True
    if terms_changed:
        c.version += 1
        db.add(
            ResourceDomainEvent(
                school_id=m.school_id,
                event_type="CourseRequirementsChanged",
                resource_type="course",
                resource_id=c.id,
                payload={"version": c.version},
            )
        )
    audit(db, "course.updated", c, actor, m.school_id, version=c.version)
    return serialize_course(db, c)
