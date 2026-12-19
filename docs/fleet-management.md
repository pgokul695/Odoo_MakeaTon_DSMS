# Fleet Management

- **Vehicles (`backend/app/modules/fleet.py`)**: Supports manual creation, document-reviewed entry, and synthetic VAHAN import (`POST /vehicles/import-from-transport`, preserving `synthetic=True`).
- **Custodianship (`VehicleCustodianAssignment`)**: Tracks `primary_custodian` and `secondary_custodian` history per vehicle.
- **Inspections & Breakdowns**: Serious defects or non-operational breakdowns automatically create `ResourceAvailabilityRestriction` records and update `operational_status`. Breakdowns use the responsibility fallback chain: active `mechanic` (if `garage` enabled) -> `garage_manager` -> active `primary_custodian` -> `office` -> `admin`/`owner`.
- **Expenses & Challans**: All expenses use integer paise (`amount_paise`). Traffic challans sync idempotently via `challan_number` while keeping `external_status` separate from internal `investigation_status`.
- **UI**: `/fleet` (`frontend/src/app/(protected)/fleet/page.tsx`).
