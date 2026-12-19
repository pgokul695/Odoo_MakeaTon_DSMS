from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped
from sqlalchemy.orm import mapped_column as col


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}
    id: Mapped[UUID] = col(primary_key=True, default=uuid4)
    created: Mapped[datetime] = col(server_default=func.now())


class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = col(unique=True)
    name: Mapped[str]
    phone: Mapped[str | None]
    password_hash: Mapped[str]
    verified: Mapped[bool] = col(default=False)
    active: Mapped[bool] = col(default=True)
    version: Mapped[int] = col(default=1)
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    last_login: Mapped[datetime | None]
    __table_args__ = (CheckConstraint("email=lower(email)"),)


class School(Base):
    __tablename__ = "schools"
    slug: Mapped[str] = col(unique=True)
    name: Mapped[str]
    timezone: Mapped[str]
    registration: Mapped[bool] = col(default=False)


class Tenant:
    school_id: Mapped[UUID] = col(ForeignKey("schools.id"), index=True)


class Membership(Tenant, Base):
    __tablename__ = "memberships"
    user_id: Mapped[UUID] = col(ForeignKey("users.id"))
    active: Mapped[bool] = col(default=True)
    __table_args__ = (
        UniqueConstraint("school_id", "user_id"),
        UniqueConstraint("school_id", "id"),
    )


def member_fk(field):
    return ForeignKeyConstraint(
        ["school_id", field], ["memberships.school_id", "memberships.id"]
    )


class Profile(Tenant):
    member_id: Mapped[UUID]
    display_name: Mapped[str | None]


class Instructor(Profile, Base):
    __tablename__ = "instructors"
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id"),
    )


class Learner(Profile, Base):
    __tablename__ = "learners"
    instructor_id: Mapped[UUID | None]
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id"),
        ForeignKeyConstraint(
            ["school_id", "instructor_id"],
            ["instructors.school_id", "instructors.member_id"],
        ),
    )


class Guardian(Tenant, Base):
    __tablename__ = "guardian_links"
    parent_id: Mapped[UUID]
    learner_id: Mapped[UUID]
    active: Mapped[bool] = col(default=True)
    __table_args__ = (
        member_fk("parent_id"),
        ForeignKeyConstraint(
            ["school_id", "learner_id"], ["learners.school_id", "learners.member_id"]
        ),
        UniqueConstraint("school_id", "parent_id", "learner_id"),
        CheckConstraint("parent_id<>learner_id"),
    )


class Role(Tenant, Base):
    __tablename__ = "roles"
    member_id: Mapped[UUID]
    role: Mapped[str]
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id", "role"),
        CheckConstraint(
            "role in ('owner','admin','office','instructor','student','parent')"
        ),
    )


class Token(Base):
    __tablename__ = "tokens"
    kind: Mapped[str]
    digest: Mapped[str] = col(unique=True)
    expires: Mapped[datetime]
    consumed: Mapped[datetime | None]
    revoked: Mapped[bool] = col(default=False)
    email: Mapped[str] = col(index=True)
    user_id: Mapped[UUID | None] = col(ForeignKey("users.id"))
    school_id: Mapped[UUID | None] = col(ForeignKey("schools.id"))
    inviter: Mapped[UUID | None]
    role: Mapped[str | None]
    __table_args__ = (
        member_fk("inviter"),
        CheckConstraint(
            """(kind='invite' and school_id is not null and inviter is not null and role in ('admin','office','instructor','student','parent') and role is not null) or (kind in ('verify','reset') and user_id is not null and school_id is null)"""
        ),
    )


class Audit(Base):
    __tablename__ = "audit_log"
    school_id: Mapped[UUID | None] = col(ForeignKey("schools.id"))
    actor: Mapped[UUID | None] = col(ForeignKey("users.id"))
    event: Mapped[str]
    target_type: Mapped[str]
    target_id: Mapped[UUID]
    request_id: Mapped[UUID | None]
    details: Mapped[dict] = col(JSON, default=dict)


class Preference(Base):
    __tablename__ = "preferences"
    user_id: Mapped[UUID] = col(ForeignKey("users.id"), unique=True)
    theme: Mapped[str | None]
    school_id: Mapped[UUID | None]
    density: Mapped[str] = col(default="comfortable", server_default="comfortable")
    reduced_motion: Mapped[str] = col(default="system", server_default="system")
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "user_id"], ["memberships.school_id", "memberships.user_id"]
        ),
        CheckConstraint("theme in ('light','dark','system')"),
        CheckConstraint("density in ('comfortable','compact')"),
        CheckConstraint("reduced_motion in ('system','reduce','no-preference')"),
    )


class WorkspacePreference(Tenant, Base):
    __tablename__ = "workspace_preferences"
    member_id: Mapped[UUID]
    pinned_actions: Mapped[list | None] = col(JSON, default=None)
    widget_order: Mapped[list | None] = col(JSON, default=None)
    hidden_widgets: Mapped[list] = col(JSON, default=list)
    sidebar_collapsed: Mapped[bool] = col(default=False, server_default="false")
    default_destination: Mapped[str | None]
    recent_destinations: Mapped[list] = col(JSON, default=list)
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        member_fk("member_id"),
        UniqueConstraint("school_id", "member_id"),
    )


class SchoolExtension(Tenant, Base):
    __tablename__ = "school_extensions"
    extension_id: Mapped[str]
    enabled: Mapped[bool] = col(default=False, server_default="false")
    config: Mapped[dict] = col(JSON, default=dict)
    config_version: Mapped[int] = col(default=1, server_default="1")
    updated: Mapped[datetime] = col(server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint("school_id", "extension_id"),)


class Notification(Base):
    __tablename__ = "notifications"
    user_id: Mapped[UUID] = col(ForeignKey("users.id"), index=True)
    school_id: Mapped[UUID | None] = col(ForeignKey("schools.id"), index=True)
    kind: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    route: Mapped[str | None]
    entity_type: Mapped[str | None]
    entity_id: Mapped[UUID | None]
    read_at: Mapped[datetime | None]
