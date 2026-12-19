from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select

from app.core.capabilities import effective_capabilities, enabled_school_extensions
from app.core.config import settings
from app.core.extensions import get_extension, list_extensions
from app.core.permissions import Actor, Manager, Member, roles
from app.core.security import audit, lock, require
from app.db.models import Membership, Role, SchoolExtension, WorkOrder
from app.db.session import DB
from app.modules.notifications import notify

router = APIRouter(prefix="/schools/{school_id}")


class ExtensionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    config: dict[str, Any] | None = None


@router.get("/capabilities")
def school_capabilities(db: DB, m: Member):
    return {
        "school_id": str(m.school_id),
        "capabilities": effective_capabilities(db, m.school_id),
        "enabled_extensions": enabled_school_extensions(db, m.school_id),
    }


@router.get("/extensions")
def school_extensions(db: DB, m: Member):
    require(
        roles(db, m) & {"owner", "admin"},
        403,
        "Only school owners and administrators can inspect extensions",
    )
    include_test = settings.app_env == "test"
    saved = {
        row.extension_id: row
        for row in db.scalars(
            select(SchoolExtension).filter_by(school_id=m.school_id)
        ).all()
    }
    items = []
    for ext in list_extensions(include_test_only=include_test):
        row = saved.get(ext.id)
        items.append(
            {
                "id": ext.id,
                "name": ext.name,
                "description": ext.description,
                "status": ext.status,
                "dependencies": list(ext.dependencies),
                "capabilities": list(ext.capabilities),
                "permissions": list(ext.permissions),
                "roles": list(ext.roles),
                "responsibility_contract": ext.responsibility_contract,
                "enabled": bool(row and row.enabled and ext.status == "available"),
                "config": row.config if row else {},
                "config_version": row.config_version if row else 1,
            }
        )
    return {"items": items}


@router.put("/extensions/{extension_id}")
def update_extension(
    extension_id: str,
    data: ExtensionUpdate,
    db: DB,
    m: Manager,
    actor: Actor,
):
    sid = m.school_id
    include_test = settings.app_env == "test"
    ext = get_extension(extension_id, include_test_only=include_test)
    require(ext is not None, 404, "Unknown extension")
    if data.enabled:
        require(
            ext.status == "available",
            400,
            f"Extension '{ext.name}' is planned and not yet available.",
        )

    lock(db, f"ext:{sid}")
    saved = {
        row.extension_id: row
        for row in db.scalars(
            select(SchoolExtension).filter_by(school_id=sid).with_for_update()
        ).all()
    }

    if data.enabled:
        for dep in ext.dependencies:
            dep_row = saved.get(dep)
            require(
                dep_row and dep_row.enabled,
                409,
                f"Requires extension '{dep}' to be enabled first.",
            )
    else:
        if extension_id == "garage":
            active_wo = db.scalar(
                select(WorkOrder.id).filter(
                    WorkOrder.school_id == sid,
                    WorkOrder.status.in_(
                        [
                            "OPEN",
                            "ASSIGNED",
                            "IN_PROGRESS",
                            "WAITING_FOR_PARTS",
                            "REPAIR_COMPLETED",
                            "AWAITING_INSPECTION",
                        ]
                    ),
                )
            )
            require(
                active_wo is None,
                409,
                "Cannot disable Garage extension while open or active work orders exist.",
            )
        for other_id, other_row in saved.items():
            if other_id != extension_id and other_row.enabled:
                other_def = get_extension(other_id, include_test_only=include_test)
                if other_def and extension_id in other_def.dependencies:
                    require(
                        False,
                        409,
                        f"Cannot disable '{extension_id}' while '{other_id}' is enabled.",
                    )

    validated_config: dict[str, Any] = {}
    if data.config is not None:
        if ext.config_schema is not None:
            try:
                validated_config = ext.config_schema.model_validate(
                    data.config
                ).model_dump()
            except ValidationError:
                require(False, 422, "Invalid extension configuration")
        else:
            require(data.config == {}, 422, "This extension accepts no configuration")

    row = saved.get(extension_id)
    if not row:
        row = SchoolExtension(school_id=sid, extension_id=extension_id)
        db.add(row)
        db.flush()

    changed = row.enabled != data.enabled or (
        data.config is not None and row.config != validated_config
    )
    row.enabled = data.enabled
    if data.config is not None:
        row.config = validated_config
        row.config_version += 1

    if changed:
        event = "extension.enabled" if data.enabled else "extension.disabled"
        audit(
            db,
            event,
            row,
            actor,
            sid,
            extension_id=extension_id,
            enabled=data.enabled,
        )
        manager_user_ids = db.scalars(
            select(Membership.user_id)
            .join(
                Role,
                (Role.school_id == Membership.school_id)
                & (Role.member_id == Membership.id),
            )
            .filter(
                Membership.school_id == sid,
                Membership.active.is_(True),
                Role.role.in_(["owner", "admin"]),
            )
            .distinct()
        ).all()
        action_word = "enabled" if data.enabled else "disabled"
        for uid in manager_user_ids:
            notify(
                db,
                uid,
                event,
                f"Extension {action_word}: {ext.name}",
                f"{actor.name} {action_word} {ext.name}.",
                school_id=sid,
                route="/settings/extensions",
                entity_type="school_extensions",
                entity_id=row.id,
            )

    return {
        "id": ext.id,
        "enabled": row.enabled,
        "config": row.config,
        "config_version": row.config_version,
        "capabilities": effective_capabilities(db, sid),
    }
