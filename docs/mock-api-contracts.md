# Mock MoRTH API Contracts (`services/mock-morth/`)

All endpoints below are unofficial local simulation contracts running on port `8001` (`MORTH_API_BASE_URL`).

## Endpoints
- `GET /health` -> `{"status": "ok"}`
- `GET /api/v1/vahan/vehicles/{registration_number}` (also mounted at `/vahan/vehicles/{registration_number}`): Returns synthetic vehicle details (`ZZ00XX0001`..`ZZ00XX0004`).
- `POST /api/v1/sarathi/dl/lookup`: Accepts `{ licence_number, date_of_birth }`, validates synthetic DOB (`SYN-DL-2022-0001`, etc.).
- `POST /api/v1/sarathi/ll/lookup`: Simulated learner licence lookup (`SYN-LL-2026-0001`).
- `GET /api/v1/sarathi/applications/{application_id}`: Simulated application status (`SYN-APP-2026-001`).
- `GET /api/v1/sarathi/appointments/{appointment_id}`: Simulated RTO appointment (`SYN-APT-2026-001`).
- `GET /api/v1/echallan/vehicles/{registration_number}` & `GET /api/v1/echallan/{challan_number}`: Synthetic traffic challans (`ZZ00XX0002`, `ZZ00XX0003`).

## Development-Only Simulation Controls (`/api/v1/simulation/*`)
Disabled (`403`) when `APP_ENV=production` or `SIMULATION_ENABLED=false`:
- `POST /api/v1/simulation/reset`: Restores deterministic JSON fixtures.
- `POST /api/v1/simulation/fault`: Sets `none | timeout | server_error | unavailable`.
- `POST /api/v1/simulation/challans`: Injects a synthetic challan.
- `PATCH /api/v1/simulation/vehicles/{registration_number}` & `PATCH /api/v1/simulation/applications/{application_id}`.
