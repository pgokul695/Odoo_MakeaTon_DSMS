from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

ExtensionStatus = Literal["planned", "available"]


@dataclass(frozen=True)
class ExtensionDefinition:
    """First-party optional extension metadata registered in the modular monolith."""

    id: str
    name: str
    description: str
    status: ExtensionStatus
    dependencies: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    action_ids: tuple[str, ...] = ()
    widget_ids: tuple[str, ...] = ()
    config_schema: type[BaseModel] | None = None
    responsibility_contract: str = ""
    test_only: bool = False
    visible: bool = True


EXTENSIONS: dict[str, ExtensionDefinition] = {
    "garage": ExtensionDefinition(
        id="garage",
        name="Garage & Workshop Management",
        description=(
            "Work orders, repair jobs, preventive maintenance scheduling, spare parts "
            "inventory, and post-repair roadworthiness inspections."
        ),
        status="available",
        dependencies=(),
        capabilities=(
            "garage.work_orders",
            "garage.preventive_maintenance",
            "garage.parts_inventory",
        ),
        permissions=(
            "garage.read",
            "garage.work_orders.create",
            "garage.work_orders.assign",
            "garage.work_orders.update",
            "garage.work_orders.complete",
            "garage.inspections.manage",
            "garage.inventory.read",
            "garage.inventory.manage",
        ),
        roles=("mechanic", "garage_manager"),
        responsibility_contract=(
            "When enabled and an active mechanic is available, maintenance tasks "
            "assign to the mechanic; otherwise they fall back to the assigned "
            "instructor/vehicle custodian or a designated school administrator."
        ),
    ),
    "simulator": ExtensionDefinition(
        id="simulator",
        name="Simulator Management",
        description="Driving simulator bays, session booking, and competency tracking.",
        status="available",
        capabilities=("simulator.sessions",),
        permissions=("simulator.read", "simulator.manage"),
    ),
    "referrals_advanced": ExtensionDefinition(
        id="referrals_advanced",
        name="Advanced Referrals",
        description="Multi-tier referral attribution, promo codes, and reward payouts.",
        status="planned",
        capabilities=("referrals.incentives",),
        visible=False,
    ),
    "multi_branch": ExtensionDefinition(
        id="multi_branch",
        name="Multi-Branch Operations",
        description="Cross-branch scheduling, fleet transfers, and consolidated reporting.",
        status="available",
        capabilities=("school.multi_branch",),
        permissions=("branches.read", "branches.manage"),
    ),
    "accounting_advanced": ExtensionDefinition(
        id="accounting_advanced",
        name="Advanced Accounting",
        description="GST ledgers, credit notes, instructor payroll exports, and reconciliations.",
        status="available",
        capabilities=("finance.ledgers",),
        permissions=("accounting.read", "accounting.manage"),
    ),
    "payroll": ExtensionDefinition(
        id="payroll",
        name="Staff Management & Payroll",
        description="Instructor teaching-hour compensation, attendance, and payouts.",
        status="available",
        capabilities=("staff.payroll",),
        permissions=("payroll.read", "payroll.manage"),
    ),
}


def list_extensions(*, include_test_only: bool = False) -> list[ExtensionDefinition]:
    """Return registered extensions, excluding test-only and hidden entries by default."""
    return [
        ext
        for ext in EXTENSIONS.values()
        if ext.visible and (include_test_only or not ext.test_only)
    ]


def get_extension(
    extension_id: str, *, include_test_only: bool = False
) -> ExtensionDefinition | None:
    ext = EXTENSIONS.get(extension_id)
    if not ext or (ext.test_only and not include_test_only):
        return None
    return ext
