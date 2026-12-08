"""Thin clients for the third-party services (all free, no API keys).

* Geocoding: Photon (komoot) -> Nominatim -> Open-Meteo geocoding, first hit wins.
* Routing:   OSRM public demo server (``alternatives`` plus a via-point fallback so
             we can always offer three genuinely different routes).
* Weather:   Open-Meteo hourly forecast, requested for many points in one call.

Everything the planner needs is expressed through the small dataclasses below, so
the planner can be unit-tested with fakes and never touches the network.
"""

from __future__ import annotations

import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import requests
from django.core.cache import cache

from . import geo

# Public services ask for an identifying User-Agent; set HTTP_USER_AGENT to add a contact.
USER_AGENT = os.environ.get("HTTP_USER_AGENT", "truck-weather-routing/1.0 (coding assessment)")
TIMEOUT = 12

_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})


class ProviderError(Exception):
    """An upstream service failed or returned something we can't use."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _get_json(url: str, params: dict | None = None, retries: int = 2):
    last = None
    for attempt in range(retries + 1):
        try:
            resp = _session.get(url, params=params, timeout=TIMEOUT)
            if resp.status_code == 429 or resp.status_code >= 500:
                last = f"HTTP {resp.status_code}"
                time.sleep(0.6 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                raise ProviderError(f"{url.split('/')[2]} returned HTTP {resp.status_code}")
            return resp.json()
        except requests.RequestException as exc:  # network error / timeout
            last = str(exc)
            time.sleep(0.4 * (attempt + 1))
        except ValueError as exc:
            raise ProviderError(f"{url.split('/')[2]} returned invalid JSON") from exc
    raise ProviderError(f"{url.split('/')[2]} is unavailable ({last})")


# --------------------------------------------------------------------------- geocoding


@dataclass(frozen=True)
class Place:
    label: str
    lat: float
    lon: float


_LATLON = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[, ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


def parse_latlon(text: str) -> Place | None:
    m = _LATLON.match(text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        return Place(f"{lat:.4f}, {lon:.4f}", lat, lon)
    return None


def _photon(query: str, limit: int) -> list[Place]:
    data = _get_json("https://photon.komoot.io/api/", {"q": query, "limit": limit, "lang": "en"}, retries=1)
    places = []
    for feat in data.get("features", []):
        p = feat.get("properties", {})
        lon, lat = feat["geometry"]["coordinates"][:2]
        street = " ".join(x for x in (p.get("housenumber"), p.get("street")) if x)
        parts = [p.get("name") or street, p.get("city") or p.get("county"), p.get("state"), p.get("country")]
        label = ", ".join(dict.fromkeys(x for x in parts if x))
        places.append(Place(label or query, lat, lon))
    return places


def _nominatim(query: str, limit: int) -> list[Place]:
    data = _get_json(
        "https://nominatim.openstreetmap.org/search",
        {"q": query, "format": "jsonv2", "limit": limit},
        retries=1,
    )
    return [Place(d["display_name"], float(d["lat"]), float(d["lon"])) for d in data]


def _open_meteo_geocode(query: str, limit: int) -> list[Place]:
    data = _get_json(
        "https://geocoding-api.open-meteo.com/v1/search",
        {"name": query, "count": limit, "language": "en", "format": "json"},
        retries=1,
    )
    out = []
    for d in data.get("results", []) or []:
        label = ", ".join(x for x in (d.get("name"), d.get("admin1"), d.get("country")) if x)
        out.append(Place(label, d["latitude"], d["longitude"]))
    return out


def geocode_search(query: str, limit: int = 5) -> list[Place]:
    query = (query or "").strip()
    if not query:
        return []
    direct = parse_latlon(query)
    if direct:
        return [direct]
    key = f"geo:{query.lower()}:{limit}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    errors = []
    for fn in (_photon, _nominatim, _open_meteo_geocode):
        try:
            places = fn(query, limit)
        except ProviderError as exc:
            errors.append(str(exc))
            continue
        if places:
            cache.set(key, places, 24 * 3600)
            return places
    if errors and len(errors) == 3:
        raise ProviderError("Geocoding services are unavailable: " + "; ".join(errors))
    return []


def geocode(query: str) -> Place:
    places = geocode_search(query, limit=1)
    if not places:
        raise ProviderError(f"Could not find a location for '{query}'", status=422)
    return places[0]


# --------------------------------------------------------------------------- routing


@dataclass
class RawRoute:
    coords: list  # [(lat, lon), ...] full resolution
    seg_dist_m: list  # len(coords) - 1
    seg_dur_s: list  # len(coords) - 1
    distance_m: float
    duration_s: float
    via: str = ""
    cum_dist_mi: list = field(default_factory=list)
    cum_dur_s: list = field(default_factory=list)

    def __post_init__(self):
        self.cum_dist_mi = geo.cumulative([d / geo.METERS_PER_MILE for d in self.seg_dist_m])
        self.cum_dur_s = geo.cumulative(self.seg_dur_s)

    @property
    def distance_mi(self) -> float:
        return self.cum_dist_mi[-1]


OSRM_URL = "https://router.project-osrm.org/route/v1/driving/"


def _parse_osrm_route(route: dict) -> RawRoute:
    coords = [(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
    dists, durs = [], []
    road_len: dict[str, float] = {}
    for leg in route["legs"]:
        ann = leg.get("annotation") or {}
        dists.extend(ann.get("distance", []))
        durs.extend(ann.get("duration", []))
        for step in leg.get("steps", []):
            name = step.get("ref") or step.get("name") or ""
            if name:
                road_len[name] = road_len.get(name, 0.0) + step.get("distance", 0.0)
    if len(dists) != len(coords) - 1 or len(durs) != len(coords) - 1:
        # No (or mismatched) annotations: derive per-segment values from geometry and
        # spread the route totals proportionally. Less precise but always consistent.
        hav = [geo.haversine_mi(coords[i], coords[i + 1]) for i in range(len(coords) - 1)]
        total = sum(hav) or 1.0
        dists = [h / total * route["distance"] for h in hav]
        durs = [h / total * route["duration"] for h in hav]
    top = [n for n, _ in sorted(road_len.items(), key=lambda kv: -kv[1])[:2]]
    return RawRoute(coords, dists, durs, route["distance"], route["duration"], " / ".join(top))


def _osrm(points: list[tuple], alternatives: bool) -> list[RawRoute]:
    path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    data = _get_json(
        OSRM_URL + path,
        {
            "alternatives": "3" if alternatives else "false",
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
            "annotations": "distance,duration",
        },
    )
    if data.get("code") != "Ok":
        raise ProviderError(f"Routing failed: {data.get('message') or data.get('code')}", status=422)
    return [_parse_osrm_route(r) for r in data["routes"]]


def _is_distinct(candidate: RawRoute, existing: list[RawRoute], min_gap_mi: float) -> bool:
    cand_pts = geo.resample(candidate.coords, candidate.cum_dist_mi, 40)
    for other in existing:
        other_pts = geo.resample(other.coords, other.cum_dist_mi, 250)
        if geo.mean_distance_to_polyline_mi(cand_pts, other_pts) < min_gap_mi:
            return False
    return True


def _via_points(origin: tuple, dest: tuple) -> list[tuple]:
    """Waypoints off to either side of the straight line, to force different corridors."""
    mid_lat, mid_lon = (origin[0] + dest[0]) / 2, (origin[1] + dest[1]) / 2
    d_lat, d_lon = dest[0] - origin[0], dest[1] - origin[1]
    k = math.cos(math.radians(mid_lat)) or 1.0
    # work in a locally flat plane (x = lon * k, y = lat), rotate the direction 90 degrees
    dx, dy = d_lon * k, d_lat
    length = math.hypot(dx, dy) or 1.0
    ux, uy = -dy / length, dx / length
    out = []
    for scale in (0.22, 0.38):
        for sign in (1, -1):
            off = sign * scale * length
            out.append((mid_lat + uy * off, mid_lon + (ux * off) / k))
    return out


def get_routes(origin: Place, dest: Place, count: int = 3) -> list[RawRoute]:
    o, d = (origin.lat, origin.lon), (dest.lat, dest.lon)
    routes = _osrm([o, d], alternatives=True)
    if not routes:
        raise ProviderError("No route found between those locations", status=422)
    chosen = [routes[0]]
    min_gap = max(0.6, min(5.0, routes[0].distance_mi * 0.004))
    for r in routes[1:]:
        if len(chosen) < count and _is_distinct(r, chosen, min_gap):
            chosen.append(r)
    if len(chosen) < count and geo.haversine_mi(o, d) > 8:
        vias = _via_points(o, d)

        def via_route(v):
            try:
                return _osrm([o, v, d], alternatives=False)[0]
            except ProviderError:
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            extras = list(pool.map(via_route, vias))
        base = routes[0].distance_mi
        for r in extras:
            if r is None or len(chosen) >= count:
                continue
            # skip silly detours: far longer than the fastest route
            if r.distance_mi > base * 1.6 + 5:
                continue
            if _is_distinct(r, chosen, min_gap):
                chosen.append(r)
    chosen.sort(key=lambda r: r.duration_s)
    return chosen[:count]


# --------------------------------------------------------------------------- weather


@dataclass
class Hourly:
    """Hourly forecast for one grid point. All arrays share the same length."""

    start: datetime  # UTC time of index 0
    wind_mph: list
    gust_mph: list
    rain_in: list
    snow_in: list
    temp_f: list

    def index_at(self, when: datetime) -> tuple[int, bool]:
        """Nearest hourly index for ``when`` and whether it had to be clamped."""
        hours = (when - self.start).total_seconds() / 3600
        idx = int(math.floor(hours + 0.5))
        last = len(self.wind_mph) - 1
        clamped = idx < 0 or idx > last
        return min(max(idx, 0), last), clamped


def weather_key(lat: float, lon: float) -> tuple:
    return (round(lat, 2), round(lon, 2))


OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m"
CHUNK = 40


def _num(v) -> float:
    return float(v) if v is not None else 0.0


def _parse_hourly(item: dict) -> Hourly:
    h = item["hourly"]
    start = datetime.fromisoformat(h["time"][0]).replace(tzinfo=timezone.utc)
    rain = [_num(a) + _num(b) for a, b in zip(h["rain"], h["showers"])]
    return Hourly(
        start=start,
        wind_mph=[_num(x) for x in h["wind_speed_10m"]],
        gust_mph=[_num(x) for x in h["wind_gusts_10m"]],
        rain_in=rain,
        snow_in=[_num(x) for x in h["snowfall"]],
        temp_f=[_num(x) for x in h["temperature_2m"]],
    )


def _fetch_chunk(points: list[tuple], start: str, end: str) -> list[Hourly]:
    data = _get_json(
        OPEN_METEO_URL,
        {
            "latitude": ",".join(f"{p[0]:.4f}" for p in points),
            "longitude": ",".join(f"{p[1]:.4f}" for p in points),
            "hourly": HOURLY_VARS,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
            "timezone": "GMT",
            "start_date": start,
            "end_date": end,
        },
    )
    items = data if isinstance(data, list) else [data]
    if len(items) != len(points):
        raise ProviderError("Weather service returned an unexpected number of locations")
    return [_parse_hourly(i) for i in items]


def fetch_weather(points: list[tuple], start_date: str, end_date: str) -> dict[tuple, Hourly]:
    """Hourly forecasts for many (lat, lon) points, keyed by ``weather_key``."""
    unique = list(dict.fromkeys(weather_key(*p) for p in points))
    out: dict[tuple, Hourly] = {}
    todo = []
    for key in unique:
        cached = cache.get(f"wx:{key}:{start_date}:{end_date}")
        if cached is not None:
            out[key] = cached
        else:
            todo.append(key)
    chunks = [todo[i : i + CHUNK] for i in range(0, len(todo), CHUNK)]
    if chunks:
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda c: _fetch_chunk(c, start_date, end_date), chunks))
        for chunk, hourly_list in zip(chunks, results):
            for key, hourly in zip(chunk, hourly_list):
                out[key] = hourly
                cache.set(f"wx:{key}:{start_date}:{end_date}", hourly, 15 * 60)
    return out


def forecast_window(departure: datetime, trip_hours: float, extra_hours: int = 49) -> tuple[str, str]:
    """UTC date range that covers the whole trip plus the 0-48 h heatmap slider."""
    start = departure.astimezone(timezone.utc)
    end = start + timedelta(hours=trip_hours + extra_hours)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")
