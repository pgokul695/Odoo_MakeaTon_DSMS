from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app.core.capabilities import (
    effective_capabilities,
    effective_permissions,
    enabled_school_extensions,
)
from app.core.permissions import Actor, membership, roles
from app.core.security import audit, lock, require
from app.db.models import Branch, Membership, Preference, School, WorkspacePreference
from app.db.session import DB
from app.modules.branches import permitted_branch_ids, require_branch_access
from app.modules.notifications import unread_notification_count

router = APIRouter()

VALID_ACTION_IDS = frozenset(
    {
        "overview",
        "users",
        "learners",
        "instructors",
        "enquiries",
        "enrollments",
        "courses",
        "availability",
        "fleet",
        "route_preview",
        "schedule",
        "finance",
        "learning",
        "licences",
        "reports",
        "garage",
        "simulators",
        "payroll",
        "accounting",
        "branches",
        "referrals",
        "documents",
        "transport",
        "notifications",
        "settings.workspace",
        "settings.extensions",
        "action.command_palette",
        "action.toggle_theme",
        "action.reset_workspace",
    }
)

VALID_WIDGET_IDS = frozenset(
    {
        "school_context",
        "quick_links",
        "action_centre",
        "notifications_summary",
        "user_management_summary",
        "linked_learners",
        "account_security",
        "crm_overview",
        "enrollment_overview",
        "referral_overview",
        "documents_overview",
        "fleet_overview",
        "availability_overview",
        "schedule_overview",
        "finance_overview",
        "learning_progress",
        "licence_overview",
        "garage_overview",
        "simulator_overview",
        "payroll_overview",
        "accounting_overview",
        "branch_overview",
    }
)

VALID_DESTINATIONS = frozenset(
    {
        "/dashboard",
        "/users",
        "/learners",
        "/instructors",
        "/enquiries",
        "/enrollments",
        "/courses",
        "/availability",
        "/fleet",
        "/route-preview",
        "/schedule",
        "/finance",
        "/learning",
        "/licences",
        "/reports",
        "/garage",
        "/referrals",
        "/documents",
        "/transport",
        "/notifications",
        "/settings",
        "/settings/extensions",
        "/simulators",
        "/payroll",
        "/accounting",
        "/branches",
    }
)


class RecentDestination(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=100)
    route: str = Field(min_length=1, max_length=160)
    entity_type: str | None = Field(None, max_length=40)


class UsersViewPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_tab: Literal["members", "invitations"] = "members"
    sort_by: Literal["name", "email", "role", "status", "joined", "last_active"] = "name"
    sort_dir: Literal["asc", "desc"] = "asc"
    group_by: Literal["none", "role", "status"] = "none"
    page_size: int = Field(20, ge=10, le=100)
    visible_columns: list[
        Literal["email", "roles", "status", "joined", "last_active"]
    ] = Field(default_factory=lambda: ["email", "roles", "status", "joined", "last_active"])


class WorkspacePreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: Literal["system", "light", "dark"] | None = None
    density: Literal["comfortable", "compact"] | None = None
    reduced_motion: Literal["system", "reduce", "no-preference"] | None = None
    school_id: UUID | None = None
    target_school_id: UUID | None = None
    pinned_actions: list[str] | None = Field(None, max_length=12)
    widget_order: list[str] | None = Field(None, max_length=30)
    hidden_widgets: list[str] | None = Field(None, max_length=30)
    widget_sizes: dict[str, Literal["small", "half", "full"]] | None = None
    sidebar_collapsed: bool | None = None
    default_destination: str | None = Field(None, max_length=80)
    recent_destinations: list[RecentDestination] | None = Field(None, max_length=10)
    users_view_prefs: UsersViewPrefs | None = None
    selected_branch_id: UUID | None = None

    @field_validator("pinned_actions")
    @classmethod
    def check_actions(cls, v):
        if v is not None:
            for item in v:
                if item not in VALID_ACTION_IDS:
                    raise ValueError(f"Unknown action identifier: {item}")
        return v

    @field_validator("widget_order", "hidden_widgets")
    @classmethod
    def check_widgets(cls, v):
        if v is not None:
            for item in v:
                if item not in VALID_WIDGET_IDS:
                    raise ValueError(f"Unknown widget identifier: {item}")
        return v

    @field_validator("widget_sizes")
    @classmethod
    def check_widget_sizes(cls, v):
        if v is not None:
            for k in v:
                if k not in VALID_WIDGET_IDS:
                    raise ValueError(f"Unknown widget identifier: {k}")
        return v

    @field_validator("default_destination")
    @classmethod
    def check_destination(cls, v):
        if v is not None and v not in VALID_DESTINATIONS:
            raise ValueError(f"Unknown destination: {v}")
        return v


def _resolve_active_school(
    db: DB, actor: Actor, requested_school_id: UUID | None = None
):
    rows = db.execute(
        select(Membership, School)
        .join(School)
        .filter(Membership.user_id == actor.id, Membership.active.is_(True))
        .order_by(School.name)
    ).all()
    pref = db.scalar(select(Preference).filter_by(user_id=actor.id))
    active_ids = {s.id for _, s in rows}
    selected_id = (
        requested_school_id
        if requested_school_id and requested_school_id in active_ids
        else (
            pref.school_id
            if pref and pref.school_id in active_ids
            else (rows[0][1].id if len(rows) == 1 else None)
        )
    )
    return rows, pref, selected_id


def _serialize_workspace_pref(wp: WorkspacePreference | None):
    if not wp:
        return {
            "pinned_actions": None,
            "widget_order": None,
            "hidden_widgets": [],
            "widget_sizes": {},
            "sidebar_collapsed": False,
            "default_destination": None,
            "recent_destinations": [],
            "users_view_prefs": None,
            "selected_branch_id": None,
        }
    return {
        "pinned_actions": wp.pinned_actions,
        "widget_order": wp.widget_order,
        "hidden_widgets": wp.hidden_widgets or [],
        "widget_sizes": wp.widget_sizes or {},
        "sidebar_collapsed": wp.sidebar_collapsed,
        "default_destination": wp.default_destination,
        "recent_destinations": wp.recent_destinations or [],
        "users_view_prefs": wp.users_view_prefs,
        "selected_branch_id": str(wp.selected_branch_id) if wp.selected_branch_id else None,
    }


@router.get("/workspace")
def get_workspace(db: DB, actor: Actor):
    rows, pref, selected_id = _resolve_active_school(db, actor)
    active_pair = next(((m, s) for m, s in rows if s.id == selected_id), None)

    wp = None
    perms: list[str] = []
    caps: list[str] = []
    enabled_exts: list[str] = []
    active_school = None
    if active_pair:
        m, s = active_pair
        wp = db.scalar(
            select(WorkspacePreference).filter_by(school_id=s.id, member_id=m.id)
        )
        perms = effective_permissions(db, m)
        caps = effective_capabilities(db, s.id)
        enabled_exts = enabled_school_extensions(db, s.id)
        branches_list: list[dict] = []
        if "multi_branch" in enabled_exts:
            allowed_b = permitted_branch_ids(db, m)
            b_stmt = select(Branch).filter_by(school_id=s.id, active=True)
            if allowed_b is not None:
                b_stmt = b_stmt.filter(Branch.id.in_(allowed_b))
            branches_list = [
                {"id": str(b.id), "code": b.code, "name": b.name, "is_primary": b.is_primary}
                for b in db.scalars(
                    b_stmt.order_by(Branch.is_primary.desc(), Branch.name.asc())
                ).all()
            ]
        active_school = {
            "id": str(s.id),
            "name": s.name,
            "slug": s.slug,
            "timezone": s.timezone,
            "member": str(m.id),
            "roles": sorted(roles(db, m)),
            "permissions": perms,
            "capabilities": caps,
            "enabled_extensions": enabled_exts,
            "branches": branches_list,
        }

    return {
        "user": {
            "id": str(actor.id),
            "name": actor.name,
            "email": actor.email,
        },
        "school_id": str(selected_id) if selected_id else None,
        "active_school": active_school,
        "schools": [
            {
                "id": str(s.id),
                "name": s.name,
                "timezone": s.timezone,
                "member": str(m.id),
                "roles": sorted(roles(db, m)),
            }
            for m, s in rows
        ],
        "global_preferences": {
            "theme": pref.theme if pref else None,
            "density": pref.density if pref else "comfortable",
            "reduced_motion": pref.reduced_motion if pref else "system",
        },
        "workspace_preferences": _serialize_workspace_pref(wp),
        "unread_notifications": unread_notification_count(db, actor.id, selected_id),
    }


@router.get("/preferences")
def get_preferences(
    db: DB,
    actor: Actor,
    school_id: UUID | None = Query(None),
):
    rows, pref, selected_id = _resolve_active_school(db, actor, school_id)
    if school_id is not None:
        require(
            any(s.id == school_id for _, s in rows),
            403,
            "School unavailable. Choose an active membership.",
        )
    active_pair = next(((m, s) for m, s in rows if s.id == selected_id), None)
    wp = (
        db.scalar(
            select(WorkspacePreference).filter_by(
                school_id=active_pair[1].id, member_id=active_pair[0].id
            )
        )
        if active_pair
        else None
    )
    return {
        "school_id": str(selected_id) if selected_id else None,
        "global": {
            "theme": pref.theme if pref else None,
            "density": pref.density if pref else "comfortable",
            "reduced_motion": pref.reduced_motion if pref else "system",
        },
        "workspace": _serialize_workspace_pref(wp),
    }


@router.patch("/preferences")
def update_preferences(data: WorkspacePreferenceUpdate, db: DB, actor: Actor):
    lock(db, str(actor.id))
    pref = db.scalar(select(Preference).filter_by(user_id=actor.id))
    if not pref:
        pref = Preference(user_id=actor.id)
        db.add(pref)

    if data.theme is not None:
        pref.theme = data.theme
    if data.density is not None:
        pref.density = data.density
    if data.reduced_motion is not None:
        pref.reduced_motion = data.reduced_motion

    if data.school_id is not None:
        m = db.scalar(
            select(Membership)
            .filter_by(user_id=actor.id, school_id=data.school_id, active=True)
            .with_for_update()
        )
        require(m, 403, "School unavailable. Choose an active membership.")
        if pref.school_id != data.school_id:
            pref.school_id = data.school_id
            audit(db, "school.selected", m, actor, data.school_id)

    has_workspace_fields = (
        any(
            val is not None
            for val in (
                data.pinned_actions,
                data.widget_order,
                data.hidden_widgets,
                data.widget_sizes,
                data.sidebar_collapsed,
                data.default_destination,
                data.recent_destinations,
                data.users_view_prefs,
            )
        )
        or "selected_branch_id" in data.model_fields_set
        or "default_destination" in data.model_fields_set
    )
    if has_workspace_fields:
        sid = data.target_school_id or data.school_id or pref.school_id
        if sid is None:
            rows = db.scalars(
                select(Membership).filter_by(user_id=actor.id, active=True)
            ).all()
            require(len(rows) == 1, 422, "Select a school before saving workspace layout.")
            sid = rows[0].school_id
        m = membership(sid, actor, db)
        wp = db.scalar(
            select(WorkspacePreference)
            .filter_by(school_id=sid, member_id=m.id)
            .with_for_update()
        )
        if not wp:
            wp = WorkspacePreference(school_id=sid, member_id=m.id)
            db.add(wp)
        if data.pinned_actions is not None:
            wp.pinned_actions = list(dict.fromkeys(data.pinned_actions))
        if data.widget_order is not None:
            wp.widget_order = list(dict.fromkeys(data.widget_order))
        if data.hidden_widgets is not None:
            wp.hidden_widgets = list(dict.fromkeys(data.hidden_widgets))
        if data.widget_sizes is not None:
            existing_sizes = dict(wp.widget_sizes or {})
            existing_sizes.update(data.widget_sizes)
            wp.widget_sizes = existing_sizes
        if data.sidebar_collapsed is not None:
            wp.sidebar_collapsed = data.sidebar_collapsed
        if "default_destination" in data.model_fields_set:
            wp.default_destination = data.default_destination
        if data.recent_destinations is not None:
            wp.recent_destinations = [
                item.model_dump() for item in data.recent_destinations[:10]
            ]
        if data.users_view_prefs is not None:
            wp.users_view_prefs = data.users_view_prefs.model_dump()
        if "selected_branch_id" in data.model_fields_set:
            if data.selected_branch_id is not None:
                br = db.scalar(
                    select(Branch).filter_by(
                        school_id=sid, id=data.selected_branch_id, active=True
                    )
                )
                require(br is not None, 404, "Branch not found")
                require_branch_access(db, m, br.id)
            wp.selected_branch_id = data.selected_branch_id

    return {"ok": True}


@router.post("/preferences/reset")
def reset_preferences(
    db: DB,
    actor: Actor,
    school_id: UUID | None = Query(None),
):
    _, pref, selected_id = _resolve_active_school(db, actor, school_id)
    sid = school_id or selected_id
    require(sid is not None, 422, "Select an active school to reset preferences.")
    m = membership(sid, actor, db)
    lock(db, str(actor.id))
    wp = db.scalar(
        select(WorkspacePreference)
        .filter_by(school_id=sid, member_id=m.id)
        .with_for_update()
    )
    if wp:
        wp.pinned_actions = None
        wp.widget_order = None
        wp.hidden_widgets = []
        wp.widget_sizes = {}
        wp.sidebar_collapsed = False
        wp.default_destination = None
        audit(db, "workspace.preferences_reset", wp, actor, sid)
    return {"ok": True}
