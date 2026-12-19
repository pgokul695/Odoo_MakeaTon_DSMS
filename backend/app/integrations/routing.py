from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Protocol
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import TravelMatrixCache

EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True)
class GeoPoint:
    lat: float
    lon: float
    label: str | None = None

    def __post_init__(self) -> None:
        validate_coordinates(self.lat, self.lon)

    @property
    def key(self) -> str:
        return f"{self.lat:.6f},{self.lon:.6f}"


def validate_coordinates(lat: float, lon: float) -> None:
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Coordinates out of range: ({lat}, {lon})")
    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        raise ValueError("Coordinates must be finite numbers")


def haversine_meters(a: GeoPoint, b: GeoPoint) -> float:
    lat1, lon1 = math.radians(a.lat), math.radians(a.lon)
    lat2, lon2 = math.radians(b.lat), math.radians(b.lon)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 2.0 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


@dataclass(frozen=True)
class TravelEdge:
    distance_m: int | None
    duration_s: int | None
    provider: str
    is_approximate: bool
    unreachable: bool = False


@dataclass
class TravelMatrix:
    points: list[GeoPoint]
    profile: str
    provider: str
    distances_m: list[list[int | None]]
    durations_s: list[list[int | None]]
    is_approximate: bool
    unreachable_pairs: list[tuple[int, int]]
    retrieved_at: datetime


class RoutingProvider(Protocol):
    provider_name: str
    is_approximate: bool

    def compute_matrix(self, points: list[GeoPoint], profile: str = "driving") -> TravelMatrix:
        ...

    def get_route_geometry(
        self, waypoints: list[GeoPoint], profile: str = "driving"
    ) -> dict | None:
        ...


class GeocodingProvider(Protocol):
    provider_name: str

    def geocode(self, address: str) -> GeoPoint | None:
        ...


class NoopGeocodingProvider:
    """Default boundary when no external geocoder is configured; never invents coordinates."""

    provider_name = "noop"

    def geocode(self, address: str) -> GeoPoint | None:
        return None


class GeographicFallbackRoutingProvider:
    """
    Deterministic geographic-distance approximation used when no road-network
    OSRM server is available. Applies a configurable circuity factor so
    straight-line distance is never presented as road distance.
    """

    provider_name = "geographic_fallback"
    is_approximate = True

    def __init__(
        self,
        circuity_factor: float | None = None,
        car_speed_kmh: float | None = None,
        scooter_speed_kmh: float | None = None,
    ) -> None:
        self.circuity_factor = circuity_factor or settings.routing_fallback_circuity
        self.car_speed_kmh = car_speed_kmh or settings.routing_car_speed_kmh
        self.scooter_speed_kmh = scooter_speed_kmh or settings.routing_scooter_speed_kmh

    def _speed_mps(self, profile: str) -> float:
        kmh = self.scooter_speed_kmh if profile == "scooter" else self.car_speed_kmh
        return max(1.0, kmh) * 1000.0 / 3600.0

    def estimate_edge(self, origin: GeoPoint, dest: GeoPoint, profile: str = "driving") -> TravelEdge:
        if origin.key == dest.key:
            return TravelEdge(
                distance_m=0,
                duration_s=0,
                provider=self.provider_name,
                is_approximate=True,
                unreachable=False,
            )
        straight_m = haversine_meters(origin, dest)
        road_m = max(1, int(round(straight_m * self.circuity_factor)))
        duration_s = max(60, int(round(road_m / self._speed_mps(profile))))
        return TravelEdge(
            distance_m=road_m,
            duration_s=duration_s,
            provider=self.provider_name,
            is_approximate=True,
            unreachable=False,
        )

    def compute_matrix(self, points: list[GeoPoint], profile: str = "driving") -> TravelMatrix:
        n = len(points)
        dists: list[list[int | None]] = [[0] * n for _ in range(n)]
        durs: list[list[int | None]] = [[0] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                edge = self.estimate_edge(points[i], points[j], profile=profile)
                dists[i][j] = edge.distance_m
                durs[i][j] = edge.duration_s
        return TravelMatrix(
            points=points,
            profile=profile,
            provider=self.provider_name,
            distances_m=dists,
            durations_s=durs,
            is_approximate=True,
            unreachable_pairs=[],
            retrieved_at=datetime.now(timezone.utc),
        )

    def get_route_geometry(
        self, waypoints: list[GeoPoint], profile: str = "driving"
    ) -> dict | None:
        return None


class OsrmRoutingProvider:
    """
    OSRM HTTP provider using the Table API (/table/v1/{profile}/...) for
    pairwise asymmetric matrices and Route API (/route/v1/{profile}/...) for geometry.
    """

    provider_name = "osrm"
    is_approximate = False

    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float = 5.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (base_url or settings.osrm_base_url).rstrip("/")
        if not self.base_url:
            raise ValueError("OSRM base URL is not configured")
        self.timeout_seconds = timeout_seconds
        self._client = client

    @staticmethod
    def _osrm_profile(profile: str) -> str:
        return "bike" if profile == "scooter" else "driving"

    def compute_matrix(self, points: list[GeoPoint], profile: str = "driving") -> TravelMatrix:
        n = len(points)
        if n == 0:
            return TravelMatrix(
                points=[],
                profile=profile,
                provider=self.provider_name,
                distances_m=[],
                durations_s=[],
                is_approximate=False,
                unreachable_pairs=[],
                retrieved_at=datetime.now(timezone.utc),
            )
        coords = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in points)
        osrm_prof = quote(self._osrm_profile(profile))
        url = f"{self.base_url}/table/v1/{osrm_prof}/{coords}?annotations=duration,distance"
        if self._client is not None:
            resp = self._client.get(url, timeout=self.timeout_seconds)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as c:
                resp = c.get(url)
        resp.raise_for_status()
        payload = resp.json()
        raw_durs = payload.get("durations") or []
        raw_dists = payload.get("distances") or []
        dists: list[list[int | None]] = [[None] * n for _ in range(n)]
        durs: list[list[int | None]] = [[None] * n for _ in range(n)]
        unreachable: list[tuple[int, int]] = []
        for i in range(n):
            for j in range(n):
                if i == j:
                    dists[i][j] = 0
                    durs[i][j] = 0
                    continue
                d_val = raw_dists[i][j] if i < len(raw_dists) and j < len(raw_dists[i]) else None
                t_val = raw_durs[i][j] if i < len(raw_durs) and j < len(raw_durs[i]) else None
                if d_val is None or t_val is None:
                    unreachable.append((i, j))
                else:
                    dists[i][j] = int(round(d_val))
                    durs[i][j] = int(round(t_val))
        return TravelMatrix(
            points=points,
            profile=profile,
            provider=self.provider_name,
            distances_m=dists,
            durations_s=durs,
            is_approximate=False,
            unreachable_pairs=unreachable,
            retrieved_at=datetime.now(timezone.utc),
        )

    def get_route_geometry(
        self, waypoints: list[GeoPoint], profile: str = "driving"
    ) -> dict | None:
        if len(waypoints) < 2:
            return None
        coords = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in waypoints)
        osrm_prof = quote(self._osrm_profile(profile))
        url = f"{self.base_url}/route/v1/{osrm_prof}/{coords}?overview=simplified&geometries=geojson"
        if self._client is not None:
            resp = self._client.get(url, timeout=self.timeout_seconds)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as c:
                resp = c.get(url)
        resp.raise_for_status()
        payload = resp.json()
        routes = payload.get("routes") or []
        if not routes:
            return None
        return routes[0].get("geometry")


class CachedRoutingService:
    """
    Combines a bounded in-process LRU cache and PostgreSQL TravelMatrixCache
    over a RoutingProvider, preserving directional asymmetry (A->B != B->A).
    """

    def __init__(
        self,
        provider: RoutingProvider | None = None,
        ttl_hours: int | None = None,
        max_memory_entries: int = 2048,
    ) -> None:
        if provider is None:
            if settings.osrm_base_url:
                provider = OsrmRoutingProvider()
            else:
                provider = GeographicFallbackRoutingProvider()
        self.provider = provider
        self.ttl = timedelta(hours=ttl_hours or settings.routing_matrix_ttl_hours)
        self._mem: OrderedDict[tuple[str, str, str, str], TravelEdge] = OrderedDict()
        self._max_mem = max_memory_entries

    def _mem_get(self, key: tuple[str, str, str, str]) -> TravelEdge | None:
        val = self._mem.get(key)
        if val is not None:
            self._mem.move_to_end(key)
        return val

    def _mem_put(self, key: tuple[str, str, str, str], val: TravelEdge) -> None:
        self._mem[key] = val
        self._mem.move_to_end(key)
        while len(self._mem) > self._max_mem:
            self._mem.popitem(last=False)

    def get_matrix(
        self,
        db: Session | None,
        points: list[GeoPoint],
        profile: str = "driving",
    ) -> TravelMatrix:
        n = len(points)
        dists: list[list[int | None]] = [[None] * n for _ in range(n)]
        durs: list[list[int | None]] = [[None] * n for _ in range(n)]
        unreachable: list[tuple[int, int]] = []
        missing_indices: set[int] = set()
        now_utc = datetime.now(timezone.utc)
        cutoff = now_utc - self.ttl
        pname = self.provider.provider_name

        # 1. Check in-memory LRU cache
        missing_pairs: list[tuple[int, int]] = []
        for i in range(n):
            for j in range(n):
                if i == j:
                    dists[i][j] = 0
                    durs[i][j] = 0
                    continue
                k = (points[i].key, points[j].key, profile, pname)
                hit = self._mem_get(k)
                if hit is not None:
                    dists[i][j] = hit.distance_m
                    durs[i][j] = hit.duration_s
                    if hit.unreachable:
                        unreachable.append((i, j))
                else:
                    missing_pairs.append((i, j))

        # 2. Check PostgreSQL TravelMatrixCache for remaining pairs
        still_missing: list[tuple[int, int]] = []
        if missing_pairs and db is not None:
            keys = list({points[idx].key for pair in missing_pairs for idx in pair})
            rows = db.scalars(
                select(TravelMatrixCache).filter(
                    TravelMatrixCache.origin_key.in_(keys),
                    TravelMatrixCache.dest_key.in_(keys),
                    TravelMatrixCache.profile == profile,
                    TravelMatrixCache.provider == pname,
                    TravelMatrixCache.retrieved_at >= cutoff,
                )
            ).all()
            db_map = {(r.origin_key, r.dest_key): r for r in rows}
            for i, j in missing_pairs:
                r = db_map.get((points[i].key, points[j].key))
                if r is not None:
                    edge = TravelEdge(
                        distance_m=r.distance_m,
                        duration_s=r.duration_s,
                        provider=r.provider,
                        is_approximate=r.is_approximate,
                        unreachable=r.unreachable,
                    )
                    self._mem_put((points[i].key, points[j].key, profile, pname), edge)
                    dists[i][j] = edge.distance_m
                    durs[i][j] = edge.duration_s
                    if edge.unreachable:
                        unreachable.append((i, j))
                else:
                    still_missing.append((i, j))
                    missing_indices.add(i)
                    missing_indices.add(j)
        else:
            still_missing = missing_pairs
            for i, j in still_missing:
                missing_indices.add(i)
                missing_indices.add(j)

        # 3. Query provider once for the sub-matrix of missing points
        if still_missing:
            sub_idx = sorted(missing_indices)
            sub_pts = [points[idx] for idx in sub_idx]
            idx_to_sub = {orig: pos for pos, orig in enumerate(sub_idx)}
            computed = self.provider.compute_matrix(sub_pts, profile=profile)
            for i, j in still_missing:
                si, sj = idx_to_sub[i], idx_to_sub[j]
                d_m = computed.distances_m[si][sj]
                t_s = computed.durations_s[si][sj]
                unreach = (si, sj) in computed.unreachable_pairs or d_m is None or t_s is None
                dists[i][j] = None if unreach else d_m
                durs[i][j] = None if unreach else t_s
                if unreach:
                    unreachable.append((i, j))
                edge = TravelEdge(
                    distance_m=dists[i][j],
                    duration_s=durs[i][j],
                    provider=pname,
                    is_approximate=computed.is_approximate,
                    unreachable=unreach,
                )
                self._mem_put((points[i].key, points[j].key, profile, pname), edge)
                if db is not None:
                    existing = db.scalar(
                        select(TravelMatrixCache).filter_by(
                            origin_key=points[i].key,
                            dest_key=points[j].key,
                            profile=profile,
                            provider=pname,
                        )
                    )
                    if existing:
                        existing.distance_m = edge.distance_m
                        existing.duration_s = edge.duration_s
                        existing.is_approximate = edge.is_approximate
                        existing.unreachable = edge.unreachable
                        existing.retrieved_at = now_utc
                    else:
                        db.add(
                            TravelMatrixCache(
                                origin_key=points[i].key,
                                dest_key=points[j].key,
                                origin_lat=points[i].lat,
                                origin_lon=points[i].lon,
                                dest_lat=points[j].lat,
                                dest_lon=points[j].lon,
                                profile=profile,
                                provider=pname,
                                distance_m=edge.distance_m,
                                duration_s=edge.duration_s,
                                is_approximate=edge.is_approximate,
                                unreachable=edge.unreachable,
                                retrieved_at=now_utc,
                            )
                        )
            if db is not None:
                db.flush()

        return TravelMatrix(
            points=points,
            profile=profile,
            provider=pname,
            distances_m=dists,
            durations_s=durs,
            is_approximate=self.provider.is_approximate,
            unreachable_pairs=unreachable,
            retrieved_at=now_utc,
        )
