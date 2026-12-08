"""Turn routes + weather into a risk-scored, ranked trip plan.

Pipeline: geocode -> 3 routes -> checkpoints every N miles (with ETAs) ->
hourly weather at each checkpoint -> risk per checkpoint -> per-route summary ->
ranking (fewest severe miles, then high miles, then average risk, then time).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import geo, providers, risk

ALLOWED_INTERVALS = (10, 25, 50)
MAX_LOAD_LB = 80_000  # US federal gross vehicle weight limit
# The public routing profile models a passenger car. A loaded truck is slower on
# grades and governed at ~65 mph, so scale travel time by this factor.
DEFAULT_SPEED_FACTOR = 1.12
HEATMAP_HOURS = 48
FORECAST_HORIZON_DAYS = 15  # Open-Meteo serves ~16 days ahead
GEOMETRY_TOLERANCE_DEG = 0.0008  # ~90 m, invisible on the map but ~10x fewer points


class PlanError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class PlanParams:
    origin: str
    destination: str
    departure: datetime  # timezone-aware, UTC
    load_lb: float
    interval_mi: int = 25
    speed_factor: float = DEFAULT_SPEED_FACTOR


def parse_params(payload: dict, now: datetime | None = None) -> PlanParams:
    now = now or datetime.now(timezone.utc)
    origin = str(payload.get("origin", "")).strip()
    destination = str(payload.get("destination", "")).strip()
    if not origin or not destination:
        raise PlanError("Origin and destination are required")
    try:
        departure = datetime.fromisoformat(str(payload.get("departure", "")).replace("Z", "+00:00"))
    except ValueError:
        raise PlanError("Departure must be an ISO date/time, e.g. 2026-12-10T08:00") from None
    if departure.tzinfo is None:
        departure = departure.replace(tzinfo=timezone.utc)
    departure = departure.astimezone(timezone.utc)
    if departure < now - timedelta(hours=24):
        raise PlanError("Departure is too far in the past for a forecast")
    if departure > now + timedelta(days=FORECAST_HORIZON_DAYS - 3):
        raise PlanError("Departure is beyond the weather forecast range (about 12 days ahead)")
    try:
        load = float(payload.get("load_lb", ""))
    except (TypeError, ValueError):
        raise PlanError("Load weight must be a number (pounds)") from None
    if not 0 <= load <= MAX_LOAD_LB:
        raise PlanError(f"Load weight must be between 0 and {MAX_LOAD_LB:,} lb")
    try:
        interval = int(payload.get("interval_mi", 25))
    except (TypeError, ValueError):
        raise PlanError("Sample interval must be 10, 25 or 50 miles") from None
    if interval not in ALLOWED_INTERVALS:
        raise PlanError("Sample interval must be 10, 25 or 50 miles")
    return PlanParams(origin, destination, departure, load, interval)


# --------------------------------------------------------------------------- sampling


@dataclass
class Sample:
    mile: float
    lat: float
    lon: float
    eta: datetime
    covers_from: float = 0.0
    covers_to: float = 0.0


def sample_route(route: providers.RawRoute, interval_mi: int, departure: datetime, speed_factor: float) -> list[Sample]:
    """Checkpoints at 0, N, 2N, ... and always at the destination, with ETAs."""
    total = route.distance_mi
    miles = [0.0]
    m = float(interval_mi)
    while m < total - 1e-6:
        miles.append(m)
        m += interval_mi
    if total - miles[-1] > 1e-6 or len(miles) == 1:
        miles.append(total)
    samples = []
    for mile in miles:
        i, frac = geo.locate(route.cum_dist_mi, mile)
        lat, lon = geo.lerp(route.coords[i], route.coords[i + 1], frac)
        seconds = route.cum_dur_s[i] + frac * (route.cum_dur_s[i + 1] - route.cum_dur_s[i])
        samples.append(Sample(mile, lat, lon, departure + timedelta(seconds=seconds * speed_factor)))
    # Each checkpoint "owns" the stretch halfway to its neighbours; this is what the
    # per-level mileage totals are built from.
    bounds = [0.0] + [(a.mile + b.mile) / 2 for a, b in zip(samples, samples[1:])] + [total]
    for s, lo, hi in zip(samples, bounds, bounds[1:]):
        s.covers_from, s.covers_to = lo, hi
    return samples


# --------------------------------------------------------------------------- evaluation


def _round(x: float, n: int = 2) -> float:
    return round(float(x), n)


def evaluate_route(
    route_id: str,
    route: providers.RawRoute,
    samples: list[Sample],
    weather: dict,
    params: PlanParams,
) -> dict:
    checkpoints, hourly_per_cp = [], []
    forecast_limited = False
    for idx, s in enumerate(samples):
        hourly = weather[providers.weather_key(s.lat, s.lon)]
        hi, clamped = hourly.index_at(s.eta)
        forecast_limited |= clamped
        a = risk.assess(hourly.wind_mph[hi], hourly.rain_in[hi], hourly.snow_in[hi], params.load_lb)
        hourly_per_cp.append(hourly)
        checkpoints.append(
            {
                "index": idx,
                "mile": _round(s.mile, 1),
                "lat": _round(s.lat, 5),
                "lon": _round(s.lon, 5),
                "eta": s.eta.isoformat().replace("+00:00", "Z"),
                "wind_mph": _round(hourly.wind_mph[hi], 1),
                "gust_mph": _round(hourly.gust_mph[hi], 1),
                "rain_in_hr": _round(hourly.rain_in[hi]),
                "snow_in_hr": _round(hourly.snow_in[hi]),
                "temp_f": _round(hourly.temp_f[hi], 0),
                "level": a.level,
                "level_name": a.level_name,
                "drivers": list(a.drivers),
                "load_rule": a.load_rule,
                "covers_miles": _round(s.covers_to - s.covers_from, 1),
            }
        )

    miles_by_level = {name: 0.0 for name in risk.LEVEL_NAMES}
    weighted = 0.0
    for cp, s in zip(checkpoints, samples):
        span = s.covers_to - s.covers_from
        miles_by_level[cp["level_name"]] += span
        weighted += cp["level"] * span
    total = route.distance_mi
    worst = max(checkpoints, key=lambda c: (c["level"], -c["mile"]))
    summary = {
        "miles_by_level": {k: _round(v, 1) for k, v in miles_by_level.items()},
        "avg_risk": _round(weighted / total if total else 0.0, 3),
        "max_level": worst["level"],
        "max_level_name": worst["level_name"],
        "worst_checkpoint_mile": worst["mile"],
        "blocked": miles_by_level["no_travel"] > 0,
    }

    # Per-level geometry for drawing the route coloured by risk.
    segments = []
    for cp, s in zip(checkpoints, samples):
        piece = geo.slice_polyline(route.coords, route.cum_dist_mi, s.covers_from, s.covers_to)
        if segments and segments[-1]["level"] == cp["level"]:
            segments[-1]["coords"].extend(piece[1:])
        else:
            segments.append({"level": cp["level"], "coords": piece})
    for seg in segments:
        seg["coords"] = [[_round(la, 5), _round(lo, 5)] for la, lo in geo.simplify(seg["coords"], GEOMETRY_TOLERANCE_DEG)]

    # Heatmap: risk at each corridor point for every hour 0..48 after departure.
    heat_hours = list(range(HEATMAP_HOURS + 1))
    heat_points = []
    for s, hourly in zip(samples, hourly_per_cp):
        levels = []
        for h in heat_hours:
            hi, _ = hourly.index_at(params.departure + timedelta(hours=h))
            levels.append(risk.assess(hourly.wind_mph[hi], hourly.rain_in[hi], hourly.snow_in[hi], params.load_lb).level)
        heat_points.append({"lat": _round(s.lat, 4), "lon": _round(s.lon, 4), "levels": levels})

    arrival = samples[-1].eta
    duration_s = route.cum_dur_s[-1] * params.speed_factor
    geometry = geo.simplify(route.coords, GEOMETRY_TOLERANCE_DEG)
    return {
        "id": route_id,
        "via": route.via or "Route",
        "distance_mi": _round(total, 1),
        "duration_min": round(duration_s / 60),
        "departure": params.departure.isoformat().replace("+00:00", "Z"),
        "arrival": arrival.isoformat().replace("+00:00", "Z"),
        "geometry": [[_round(la, 5), _round(lo, 5)] for la, lo in geometry],
        "risk_segments": segments,
        "checkpoints": checkpoints,
        "summary": summary,
        "heatmap": heat_points,
        "forecast_limited": bool(forecast_limited),
    }


# --------------------------------------------------------------------------- ranking


def severe_or_worse_miles(route: dict) -> float:
    m = route["summary"]["miles_by_level"]
    return m["severe"] + m["no_travel"]


def high_or_worse_miles(route: dict) -> float:
    m = route["summary"]["miles_by_level"]
    return m["high"] + m["severe"] + m["no_travel"]


def ranking_key(route: dict) -> tuple:
    """Lower is better. Mirrors the brief's preference order:

    1. fewest Severe miles  2. fewest High miles  3. lowest average risk
    4. shortest travel time.

    "No Travel" is the level above Severe, so its miles count as Severe (or worse)
    miles; otherwise a route full of No Travel weather could beat a merely Severe
    one. Likewise criterion 2 counts High miles and everything worse. Mileage is
    compared to the nearest mile so forecast noise below that doesn't decide a ranking.
    """
    return (
        round(severe_or_worse_miles(route)),
        round(high_or_worse_miles(route)),
        route["summary"]["avg_risk"],
        route["duration_min"],
    )


CRITERIA = (
    ("Severe (or worse) miles", severe_or_worse_miles, "mi", True),
    ("High (or worse) miles", high_or_worse_miles, "mi", True),
    ("average risk", lambda r: r["summary"]["avg_risk"], "", False),
    ("travel time", lambda r: r["duration_min"], "min", True),
)


def _fmt(value: float, unit: str) -> str:
    return f"{round(value)} {unit}".strip() if unit else f"{value:.2f}"


def recommend(routes: list[dict]) -> dict:
    ordered = sorted(routes, key=ranking_key)
    for rank, r in enumerate(ordered, start=1):
        r["rank"] = rank
        r["recommended"] = rank == 1
    best = ordered[0]
    reasons = []
    if len(ordered) == 1:
        reasons.append("Only one route available.")
    else:
        runner = ordered[1]
        for label, getter, unit, round_it in CRITERIA:
            a, b = getter(best), getter(runner)
            if (round(a) != round(b)) if round_it else (abs(a - b) > 1e-9):
                reasons.append(f"Decided on {label}: {_fmt(a, unit)} vs {_fmt(b, unit)} for {runner['id']}")
                break
        else:
            reasons.append(f"Tied with {runner['id']} on every criterion; ranked by the fastest estimate.")
    warnings = []
    if best["summary"]["blocked"]:
        warnings.append("Every route has at least one No Travel checkpoint. Consider delaying departure.")
    elif best["summary"]["max_level"] >= risk.SEVERE:
        warnings.append("The best route still includes Severe weather. Check the heatmap for a better departure time.")
    return {
        "route_id": best["id"],
        "reasons": reasons,
        "warnings": warnings,
        "order": [r["id"] for r in ordered],
    }


# --------------------------------------------------------------------------- entry point


def plan_trip(params: PlanParams, geocoder=providers.geocode, router=providers.get_routes, weather_fn=providers.fetch_weather, now=None) -> dict:
    origin = geocoder(params.origin)
    dest = geocoder(params.destination)
    raw_routes = router(origin, dest, 3)
    if not raw_routes:
        raise PlanError("No route found", status=422)

    sampled = [sample_route(r, params.interval_mi, params.departure, params.speed_factor) for r in raw_routes]
    longest_h = max(r.cum_dur_s[-1] for r in raw_routes) * params.speed_factor / 3600
    start_date, end_date = providers.forecast_window(params.departure, longest_h, HEATMAP_HOURS + 1)
    horizon = ((now or datetime.now(timezone.utc)) + timedelta(days=FORECAST_HORIZON_DAYS)).strftime("%Y-%m-%d")
    end_date = min(end_date, horizon)
    points = [(s.lat, s.lon) for samples in sampled for s in samples]
    weather = weather_fn(points, start_date, end_date)

    routes = [
        evaluate_route(f"Route {chr(65 + i)}", raw, samples, weather, params)
        for i, (raw, samples) in enumerate(zip(raw_routes, sampled))
    ]
    recommendation = recommend(routes)
    return {
        "request": {
            "origin": params.origin,
            "destination": params.destination,
            "departure": params.departure.isoformat().replace("+00:00", "Z"),
            "load_lb": params.load_lb,
            "interval_mi": params.interval_mi,
        },
        "origin": {"label": origin.label, "lat": origin.lat, "lon": origin.lon},
        "destination": {"label": dest.label, "lat": dest.lat, "lon": dest.lon},
        "routes": routes,
        "recommendation": recommendation,
        "meta": {
            "speed_factor": params.speed_factor,
            "heatmap_hours": HEATMAP_HOURS,
            "forecast_window": [start_date, end_date],
            "level_names": list(risk.LEVEL_NAMES),
            "sources": {"routing": "OSRM", "weather": "Open-Meteo", "geocoding": "Photon / Nominatim"},
        },
    }
