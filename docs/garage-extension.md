# Garage Management Extension

- **Extension ID**: `garage` (`status="available"` in `backend/app/core/extensions.py`).
- **Capability & Role Gating**: `garage.*` permissions are revoked automatically whenever `garage` is disabled (`backend/app/core/capabilities.py`). Disabling `garage` is blocked (`409`) while open or active `WorkOrder`s exist.
- **Work Order Lifecycle**: `OPEN` -> `ASSIGNED` -> `IN_PROGRESS` / `WAITING_FOR_PARTS` -> `REPAIR_COMPLETED` / `AWAITING_INSPECTION` -> `CLOSED` (or `CANCELLED`). Repair completion leaves vehicles with `requires_inspection=True` in `inspection_required` until a post-repair passing `VehicleInspection` is recorded.
- **Parts Inventory**: `InventoryPart` and `InventoryMovement` use `SELECT ... FOR UPDATE` to prevent negative stock (`409`).
- **UI**: `/garage` (`frontend/src/app/(protected)/garage/page.tsx`).
