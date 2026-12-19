from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.extensions import get_extension
from app.core.permissions import roles
from app.db.models import Membership, SchoolExtension

CORE_CAPABILITIES: tuple[str, ...] = (
    "core.auth",
    "core.workspace",
    "core.search",
    "core.notifications",
    "core.members",
    "core.learners",
    "core.guardians",
)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {
        "overview.read",
        "users.read",
        "users.invite",
        "members.manage",
        "learners.read",
        "profiles.edit.any",
        "guardians.manage.any",
        "extensions.read",
        "extensions.manage",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "admin": {
        "overview.read",
        "users.read",
        "users.invite",
        "members.manage",
        "learners.read",
        "profiles.edit.any",
        "guardians.manage.any",
        "extensions.read",
        "extensions.manage",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "office": {
        "overview.read",
        "users.read",
        "users.invite",
        "learners.read",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "instructor": {
        "overview.read",
        "users.invite",
        "learners.read",
        "profiles.edit.self",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "student": {
        "overview.read",
        "learners.read",
        "profiles.edit.self",
        "guardians.manage.self",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "parent": {
        "overview.read",
        "learners.read",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
}


def enabled_school_extensions(db: Session, school_id: UUID) -> list[str]:
    """Return enabled, currently available extension IDs for a school."""
    include_test = settings.app_env == "test"
    rows = db.scalars(
        select(SchoolExtension.extension_id).filter_by(
            school_id=school_id, enabled=True
        )
    ).all()
    active: list[str] = []
    for ext_id in rows:
        ext = get_extension(ext_id, include_test_only=include_test)
        if ext and ext.status == "available":
            active.append(ext_id)
    return sorted(active)


def effective_capabilities(db: Session, school_id: UUID) -> list[str]:
    """Resolve core capabilities plus capabilities from enabled school extensions."""
    include_test = settings.app_env == "test"
    caps = set(CORE_CAPABILITIES)
    for ext_id in enabled_school_extensions(db, school_id):
        ext = get_extension(ext_id, include_test_only=include_test)
        if ext:
            caps.update(ext.capabilities)
    return sorted(caps)


def effective_permissions(db: Session, m: Membership) -> list[str]:
    """Compute effective permission strings from roles and enabled extensions."""
    member_roles = roles(db, m)
    perms: set[str] = set()
    for role in member_roles:
        perms.update(ROLE_PERMISSIONS.get(role, set()))
    include_test = settings.app_env == "test"
    if member_roles & {"owner", "admin"}:
        for ext_id in enabled_school_extensions(db, m.school_id):
            ext = get_extension(ext_id, include_test_only=include_test)
            if ext:
                perms.update(ext.permissions)
    return sorted(perms)
