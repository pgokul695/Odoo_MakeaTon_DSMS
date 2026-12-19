from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.permissions import Actor, Manager, Member
from app.core.security import audit, require
from app.db.models import Course
from app.db.session import DB

router = APIRouter(prefix="/schools/{school_id}/courses")


class CourseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    vehicle_category: Literal["two_wheeler", "car", "refresher", "other"]
    pricing_model: Literal["package", "per_lesson"] = "package"
    base_price_paise: int = Field(ge=0)
    practical_lesson_count: int = Field(ge=1, le=200)
    lesson_duration_minutes: int = Field(ge=15, le=240)
    additional_sessions: dict[str, Any] = Field(default_factory=dict)
    included_services: list[str] = Field(default_factory=list, max_length=20)
    active: bool = True


class CourseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=2, max_length=120)
    description: str | None = Field(None, min_length=1, max_length=1000)
    base_price_paise: int | None = Field(None, ge=0)
    practical_lesson_count: int | None = Field(None, ge=1, le=200)
    lesson_duration_minutes: int | None = Field(None, ge=15, le=240)
    additional_sessions: dict[str, Any] | None = None
    included_services: list[str] | None = Field(None, max_length=20)
    active: bool | None = None


def serialize_course(c: Course) -> dict:
    return {
        "id": str(c.id),
        "code": c.code,
        "name": c.name,
        "description": c.description,
        "vehicle_category": c.vehicle_category,
        "pricing_model": c.pricing_model,
        "base_price_paise": c.base_price_paise,
        "practical_lesson_count": c.practical_lesson_count,
        "lesson_duration_minutes": c.lesson_duration_minutes,
        "additional_sessions": c.additional_sessions or {},
        "included_services": c.included_services or [],
        "active": c.active,
        "version": c.version,
    }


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
    return {"items": [serialize_course(c) for c in rows]}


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
        practical_lesson_count=data.practical_lesson_count,
        lesson_duration_minutes=data.lesson_duration_minutes,
        additional_sessions=data.additional_sessions,
        included_services=data.included_services,
        active=data.active,
    )
    db.add(c)
    audit(db, "course.created", c, actor, m.school_id, code=code)
    return serialize_course(c)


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
        "practical_lesson_count",
        "lesson_duration_minutes",
        "additional_sessions",
        "included_services",
        "active",
    ):
        if field in data.model_fields_set:
            val = getattr(data, field)
            if field in (
                "base_price_paise",
                "practical_lesson_count",
                "lesson_duration_minutes",
                "additional_sessions",
                "included_services",
            ) and getattr(c, field) != val:
                terms_changed = True
            setattr(c, field, val)
    if terms_changed:
        c.version += 1
    audit(db, "course.updated", c, actor, m.school_id, version=c.version)
    return serialize_course(c)
