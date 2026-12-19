# Extension & Capability Architecture

## First-Party Modular Monolith Extensions (`backend/app/core/extensions.py`)

FirstGear supports optional business capabilities per school without dynamic code loading or third-party plugin execution.

Each `ExtensionDefinition` declares:
- `id`, `name`, `description`
- `status`: `"planned"` or `"available"`
- `dependencies`: extension IDs that must be enabled first
- `capabilities`: capability strings unlocked when enabled
- `permissions` and `roles`: additional grants unlocked when enabled
- `config_schema`: optional Pydantic validation model
- `responsibility_contract`: fallback assignment rules when specialized roles are absent

Only extensions with `status="available"` can be enabled via `PUT /api/v1/schools/{school_id}/extensions/{extension_id}`. Planned extensions cannot be activated and are displayed honestly as "Not yet implemented".

## Capability & Permission Resolution (`backend/app/core/capabilities.py`)

- `effective_capabilities(db, school_id)` combines `CORE_CAPABILITIES` with capabilities from enabled, available `SchoolExtension` rows.
- `effective_permissions(db, membership)` combines `ROLE_PERMISSIONS` with enabled extension permissions for authorized roles.
- `GET /api/v1/workspace` and `GET /api/v1/schools/{school_id}/capabilities` expose resolved strings to the frontend.

## Garage Extension Boundary (Planned)

- **Core Fleet (Future Phase 5)**: Vehicle registration, compliance documents (insurance, fitness, PUC), availability, breakdown reporting, basic maintenance logs, and operating expenses.
- **Garage Extension (`garage`, Planned)**: Mechanic & garage manager roles, work orders, repair jobs, preventive maintenance scheduling, spare parts inventory, and post-repair roadworthiness certification.
- **Responsibility Assignment Contract**:
  1. If `garage` is enabled and an active mechanic is available, maintenance tasks assign to the mechanic.
  2. Otherwise, the assigned instructor or vehicle custodian coordinates maintenance.
  3. If none is assigned, fallback routes to a designated school administrator or office staff member.
  4. Coordinating repair never grants roadworthiness certification permission to unqualified roles.
