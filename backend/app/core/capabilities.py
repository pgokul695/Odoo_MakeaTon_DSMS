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
    "core.instructors",
    "core.guardians",
    "core.crm",
    "core.referrals",
    "core.courses",
    "core.enrollments",
    "core.documents",
    "core.transport",
    "core.availability",
    "core.fleet",
    "core.routing_optimization",
    "core.scheduling",
    "core.finance",
)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {
        "overview.read",
        "users.read",
        "users.invite",
        "members.manage",
        "learners.read",
        "learners.write",
        "instructors.read",
        "instructors.manage",
        "profiles.edit.any",
        "guardians.manage.any",
        "enquiries.read",
        "enquiries.write",
        "followups.manage",
        "trials.manage",
        "referrals.read",
        "referrals.create",
        "referrals.manage",
        "courses.read",
        "courses.manage",
        "availability.read",
        "availability.manage",
        "fleet.read",
        "fleet.manage",
        "fleet.incidents.report",
        "fleet.expenses.manage",
        "fleet.restrictions.resolve",
        "routing.preview",
        "routing.manage",
        "scheduling.read",
        "scheduling.book.self",
        "scheduling.book.staff",
        "scheduling.manage",
        "scheduling.execute",
        "scheduling.optimize",
        "finance.read",
        "finance.manage",
        "finance.collect",
        "finance.pay.self",
        "enrollments.read",
        "enrollments.write",
        "enrollments.approve",
        "documents.read",
        "documents.upload",
        "documents.review",
        "documents.process",
        "transport.read",
        "transport.sync",
        "transport.review",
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
        "learners.write",
        "instructors.read",
        "instructors.manage",
        "profiles.edit.any",
        "guardians.manage.any",
        "enquiries.read",
        "enquiries.write",
        "followups.manage",
        "trials.manage",
        "referrals.read",
        "referrals.create",
        "referrals.manage",
        "courses.read",
        "courses.manage",
        "availability.read",
        "availability.manage",
        "fleet.read",
        "fleet.manage",
        "fleet.incidents.report",
        "fleet.expenses.manage",
        "fleet.restrictions.resolve",
        "routing.preview",
        "routing.manage",
        "scheduling.read",
        "scheduling.book.self",
        "scheduling.book.staff",
        "scheduling.manage",
        "scheduling.execute",
        "scheduling.optimize",
        "finance.read",
        "finance.manage",
        "finance.collect",
        "finance.pay.self",
        "enrollments.read",
        "enrollments.write",
        "enrollments.approve",
        "documents.read",
        "documents.upload",
        "documents.review",
        "documents.process",
        "transport.read",
        "transport.sync",
        "transport.review",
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
        "learners.write",
        "instructors.read",
        "enquiries.read",
        "enquiries.write",
        "followups.manage",
        "trials.manage",
        "referrals.read",
        "referrals.create",
        "courses.read",
        "courses.manage",
        "availability.read",
        "availability.manage",
        "fleet.read",
        "fleet.manage",
        "fleet.incidents.report",
        "fleet.expenses.manage",
        "fleet.restrictions.resolve",
        "routing.preview",
        "routing.manage",
        "scheduling.read",
        "scheduling.book.self",
        "scheduling.book.staff",
        "scheduling.manage",
        "scheduling.execute",
        "scheduling.optimize",
        "finance.read",
        "finance.manage",
        "finance.collect",
        "finance.pay.self",
        "enrollments.read",
        "enrollments.write",
        "enrollments.approve",
        "documents.read",
        "documents.upload",
        "documents.review",
        "documents.process",
        "transport.read",
        "transport.sync",
        "transport.review",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "instructor": {
        "overview.read",
        "users.invite",
        "learners.read",
        "instructors.read",
        "profiles.edit.self",
        "enquiries.read",
        "enquiries.write",
        "referrals.read",
        "referrals.create",
        "courses.read",
        "availability.read",
        "fleet.read",
        "fleet.incidents.report",
        "fleet.expenses.manage",
        "scheduling.read",
        "scheduling.execute",
        "finance.collect",
        "enrollments.read",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "student": {
        "overview.read",
        "learners.read",
        "profiles.edit.self",
        "guardians.manage.self",
        "referrals.read",
        "referrals.create",
        "courses.read",
        "scheduling.read",
        "scheduling.book.self",
        "finance.pay.self",
        "enrollments.read",
        "enrollments.write",
        "documents.read",
        "documents.upload",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "parent": {
        "overview.read",
        "learners.read",
        "referrals.read",
        "referrals.create",
        "courses.read",
        "scheduling.read",
        "scheduling.book.self",
        "finance.pay.self",
        "enrollments.read",
        "enrollments.write",
        "documents.read",
        "documents.upload",
        "preferences.manage",
        "notifications.read",
        "search.query",
    },
    "mechanic": {
        "overview.read",
        "preferences.manage",
        "notifications.read",
        "search.query",
        "fleet.read",
        "fleet.incidents.report",
        "garage.read",
        "garage.work_orders.update",
        "garage.work_orders.complete",
        "garage.inventory.read",
        "garage.inventory.manage",
    },
    "garage_manager": {
        "overview.read",
        "preferences.manage",
        "notifications.read",
        "search.query",
        "fleet.read",
        "fleet.incidents.report",
        "fleet.restrictions.resolve",
        "garage.read",
        "garage.work_orders.create",
        "garage.work_orders.assign",
        "garage.work_orders.update",
        "garage.work_orders.complete",
        "garage.inspections.manage",
        "garage.inventory.read",
        "garage.inventory.manage",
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
    enabled_exts = enabled_school_extensions(db, m.school_id)
    if "garage" not in enabled_exts:
        perms = {p for p in perms if not p.startswith("garage.")}
    if member_roles & {"owner", "admin"}:
        for ext_id in enabled_exts:
            ext = get_extension(ext_id, include_test_only=include_test)
            if ext:
                perms.update(ext.permissions)
    return sorted(perms)
