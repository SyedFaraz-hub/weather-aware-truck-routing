"""Small geometry helpers: distances, locating a point along a polyline, simplifying."""

from __future__ import annotations

import math
from bisect import bisect_right

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

Coord = tuple  # (lat, lon)


def haversine_mi(a: Coord, b: Coord) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def cumulative(values: list[float]) -> list[float]:
    """Running totals with a leading zero (len == len(values) + 1)."""
    out = [0.0]
    for v in values:
        out.append(out[-1] + v)
    return out


def locate(cum: list[float], target: float) -> tuple[int, float]:
    """Find the segment ``i`` containing ``target`` and the fraction along it.

    ``cum`` is non-decreasing with ``len(cum) == n_points``; segment ``i`` runs
    between point ``i`` and ``i + 1``.
    """
    n_segments = len(cum) - 1
    if n_segments <= 0:
        return 0, 0.0
    target = min(max(target, 0.0), cum[-1])
    i = min(max(bisect_right(cum, target) - 1, 0), n_segments - 1)
    span = cum[i + 1] - cum[i]
    frac = 0.0 if span <= 0 else (target - cum[i]) / span
    return i, min(max(frac, 0.0), 1.0)


def lerp(a: Coord, b: Coord, frac: float) -> Coord:
    return (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)


def point_at(coords: list[Coord], cum_dist: list[float], target: float) -> Coord:
    i, frac = locate(cum_dist, target)
    if len(coords) == 1:
        return coords[0]
    return lerp(coords[i], coords[i + 1], frac)


def slice_polyline(coords: list[Coord], cum_dist: list[float], start: float, end: float) -> list[Coord]:
    """Sub-polyline between two distances along the route (same units as ``cum_dist``)."""
    if end <= start:
        return [point_at(coords, cum_dist, start)]
    first_i, _ = locate(cum_dist, start)
    last_i, _ = locate(cum_dist, end)
    out = [point_at(coords, cum_dist, start)]
    out.extend(coords[first_i + 1 : last_i + 1])
    out.append(point_at(coords, cum_dist, end))
    return out


def _perp_distance(p: Coord, a: Coord, b: Coord) -> float:
    """Planar distance (degrees, longitude scaled by latitude) from p to segment ab."""
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    px, py = p[1] * k, p[0]
    ax, ay = a[1] * k, a[0]
    bx, by = b[1] * k, b[0]
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplify(coords: list[Coord], tolerance_deg: float) -> list[Coord]:
    """Douglas-Peucker (iterative, so very long routes don't hit recursion limits)."""
    n = len(coords)
    if n <= 2 or tolerance_deg <= 0:
        return list(coords)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        lo, hi = stack.pop()
        worst, worst_i = 0.0, -1
        for i in range(lo + 1, hi):
            d = _perp_distance(coords[i], coords[lo], coords[hi])
            if d > worst:
                worst, worst_i = d, i
        if worst > tolerance_deg and worst_i != -1:
            keep[worst_i] = True
            stack.append((lo, worst_i))
            stack.append((worst_i, hi))
    return [c for c, k in zip(coords, keep) if k]


def mean_distance_to_polyline_mi(points: list[Coord], line: list[Coord]) -> float:
    """Average haversine distance from each point to its nearest vertex of ``line``.

    ``line`` should be densely sampled. Used to decide whether two routes are
    really different.
    """
    if not points or not line:
        return 0.0
    total = 0.0
    for p in points:
        total += min(haversine_mi(p, q) for q in line)
    return total / len(points)


def resample(coords: list[Coord], cum_dist: list[float], count: int) -> list[Coord]:
    total = cum_dist[-1]
    if count <= 1 or total <= 0:
        return [coords[0]]
    return [point_at(coords, cum_dist, total * i / (count - 1)) for i in range(count)]
