"""Offline stand-ins for the geocoder, router and weather service."""

from datetime import datetime, timedelta, timezone

from routing import geo, providers


def straight_route(lat0, lon0, lat1, lon1, n=200, mph=60.0, via="I-FAKE"):
    coords = [(lat0 + (lat1 - lat0) * i / n, lon0 + (lon1 - lon0) * i / n) for i in range(n + 1)]
    seg_mi = [geo.haversine_mi(coords[i], coords[i + 1]) for i in range(n)]
    dist = [m * geo.METERS_PER_MILE for m in seg_mi]
    dur = [m / mph * 3600 for m in seg_mi]
    return providers.RawRoute(coords, dist, dur, sum(dist), sum(dur), via)


def uniform_hourly(start, hours=120, wind=5.0, rain=0.0, snow=0.0):
    return providers.Hourly(
        start=start,
        wind_mph=[wind] * hours,
        gust_mph=[wind * 1.4] * hours,
        rain_in=[rain] * hours,
        snow_in=[snow] * hours,
        temp_f=[40.0] * hours,
    )


def day_start(departure):
    return departure.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def geocoder(query):
    table = {"A": providers.Place("A", 35.0, -100.0), "B": providers.Place("B", 35.0, -98.0)}
    return table[query]


def weather_by_route_wind(wind_for):
    """weather_fn whose wind speed is wind_for(lat, lon, start_dt)."""

    def fn(points, start_date, end_date):
        start = datetime.fromisoformat(start_date).replace(tzinfo=timezone.utc)
        out = {}
        for lat, lon in points:
            wind = wind_for(lat, lon)
            out[providers.weather_key(lat, lon)] = uniform_hourly(start, wind=wind)
        return out

    return fn
