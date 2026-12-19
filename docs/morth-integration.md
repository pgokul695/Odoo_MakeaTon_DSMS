# MoRTH Transport Integration Architecture

## Reference & Legal Distinction
- **Policy Reference**: MoRTH National Transport Repository Data Sharing Policy (August 2025), Section 2 and Annexure VIII (VAHAN, SARATHI, eChallan shareable parameter categories).
- **Important**: The local `services/mock-morth/` service is an **unofficial synthetic simulator** for development and testing. It does not connect to live Parivahan, NAPIX, or RTO systems, and must never be represented as official government verification.

## Backend Provider Abstraction (`backend/app/integrations/morth.py`)
- `TransportProvider` protocol defines normalized methods: `health`, `lookup_vehicle`, `lookup_driving_licence`, `lookup_learner_licence`, `get_application_status`, `get_appointment`, `get_vehicle_challans`.
- `MockTransportProvider` uses `httpx.Client` with `5.0s` timeout, up to 2 bounded retries on transient `502`/`503`/`504` errors, `X-Request-ID` correlation headers, and graceful `TransportIntegrationError` handling.
- Future authorized NAPIX integration will implement `TransportProvider` behind the same normalized Pydantic schemas once credentials and official API specifications are approved.

## Synchronization & Reconciliation (`backend/app/modules/transport.py`)
- `_reconcile_record()` idempotently upserts `TransportRecord` keyed by `(school_id, record_type, external_key)`.
- Missing/null external fields never overwrite valid existing local values.
- Every sync writes a `TransportSyncEvent` (`CREATED`, `UPDATED`, `UNCHANGED`) with `changed_fields` and `previous_snapshot`.
- Human review (`POST /transport/records/{id}/review`) is required before applying licence statuses to a `Learner` record.
