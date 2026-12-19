# Road Routing Providers & Travel Matrix Cache

## Provider Architecture (`backend/app/integrations/routing.py`)
- **`RoutingProvider` Protocol**: Decouples business and solver logic from any specific map/routing engine via `compute_matrix(points, profile)` and `get_route_geometry(waypoints, profile)`.
- **`OsrmRoutingProvider`**:
  - Calls OSRM `/table/v1/{profile}/...` (`annotations=duration,distance`) for batch asymmetric matrices in one HTTP call, and `/route/v1/{profile}/...` for optional GeoJSON geometry.
  - Configured via `OSRM_BASE_URL` with a bounded `5.0s` timeout.
  - Maps `two_wheeler` to OSRM `bike` profile and `car` to `driving`.
- **`GeographicFallbackRoutingProvider`**:
  - Deterministic Haversine × configurable circuity multiplier (`ROUTING_FALLBACK_CIRCUITY=1.35`) with configurable profile speeds (`ROUTING_CAR_SPEED_KMH=28.0`, `ROUTING_SCOOTER_SPEED_KMH=24.0`).
  - Always tags outputs `is_approximate=True`; straight-line distance is never presented as road distance.
- **`GeocodingProvider` (`NoopGeocodingProvider`)**: Boundary for future geocoding; never invents coordinates for ungeocoded addresses or sends learner PII to external services.

## Travel Matrix Cache (`travel_matrix_cache`)
- PostgreSQL table `travel_matrix_cache` + bounded in-memory LRU (`2048` entries) keyed by `(origin_key, dest_key, profile, provider)`.
- Preserves directional asymmetry (`A->B` vs `B->A`), explicit `unreachable` flags, approximation status, and configurable TTL (`ROUTING_MATRIX_TTL_HOURS=168`).
