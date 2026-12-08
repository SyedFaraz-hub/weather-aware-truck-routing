# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver pick the safest of three routes based on weather, load weight and travel time.

![Screenshot](docs/screenshot.png)

*(Screenshot rendered from a synthetic storm fixture, with map tiles blocked in the test browser.)*

## What it does

Enter an origin, destination, departure time and load weight. The app:

1. **Geocodes** both places (Photon, falling back to Nominatim and Open-Meteo geocoding; `lat,lon` also works).
2. **Generates three route options** with OSRM. If the router returns fewer than three distinct alternatives, it adds routes through via-points on either side of the corridor and keeps only those that really differ.
3. **Samples weather** at checkpoints every **10 / 25 / 50 miles** (your choice), using the truck's **estimated arrival time at each checkpoint**. Weather comes from Open-Meteo, fetched in batches for all checkpoints of all routes.
4. **Scores every checkpoint** with the brief's risk and load rules (below).
5. **Recommends the best route** (fewest Severe miles, then High miles, then lowest average risk, then shortest time) and explains which criterion decided it.
6. **Shows everything on a map**: all routes, the selected route coloured by risk, clickable checkpoints (ETA, wind, rain, snow, temperature, risk), and a **weather heatmap with a 0-48 hour forecast slider**.

## Risk rules

| Condition | Low | Moderate | High | Severe | No Travel |
|-----------|-----|----------|------|--------|-----------|
| Wind (mph) | < 25 | 25-34 | 35-44 | 45-54 | >= 55 |
| Rain (in/hr) | < 0.10 | 0.10-0.25 | 0.25-0.50 | 0.50-1.00 | > 1.00 |
| Snow (in/hr) | < 0.5 | 0.5-1.0 | 1.0-2.0 | 2.0-3.0 | > 3.0 |

Load rules (applied to wind):

- Wind >= 55 mph: **No Travel** for any load.
- 45-54 mph and load > 30,000 lb: **No Travel**.
- 35-44 mph and load > 40,000 lb: **Severe**.

A checkpoint's level is the worst of wind, rain and snow after the load rules are applied. The code is in [`backend/routing/risk.py`](backend/routing/risk.py).

### Decisions where the brief is ambiguous

- **Shared band edges.** For rain and snow the brief writes "> 1.00" and "> 3.0" for No Travel, so upper bounds belong to the lower band: exactly 0.25 in/hr of rain is Moderate, 0.26 is High, exactly 1.00 is Severe. The first value of each non-Low band is its lower bound (0.10 rain is Moderate). Wind uses whole-mph bands, so 25, 35, 45 and 55 mph start the next level.
- **No Travel in the ranking.** "No Travel" is the level above Severe, so for ranking its miles count as *Severe (or worse)* miles, and criterion 2 counts *High (or worse)* miles. Otherwise a route full of No Travel weather but no "Severe" miles would beat a merely Severe route.
- **Miles per level.** Each checkpoint owns the stretch halfway to its neighbours. Mileage is compared to the nearest mile so forecast noise below that doesn't decide a ranking.
- **Weather at a checkpoint** is the forecast hour nearest the truck's ETA there (Open-Meteo hourly data, UTC). Rain is `rain + showers`; snow is `snowfall`; wind is 10 m sustained wind (gusts are shown but not scored).
- **Travel time.** OSRM's public profile models a passenger car, so durations are multiplied by 1.12 for a loaded truck (`DEFAULT_SPEED_FACTOR` in `planner.py`).
- **Heatmap hours** are measured from the departure time (+0 h to +48 h) and show the risk level at each corridor point for that hour, using the same load rules.

## Architecture

```
frontend/   React 18 + Vite + Leaflet (react-leaflet). Custom canvas heat layer.
backend/    Django 5 JSON API (no database).
  routing/risk.py       risk thresholds + load rules (pure functions)
  routing/geo.py        haversine, interpolation along a polyline, simplification
  routing/providers.py  geocoding, OSRM routes, Open-Meteo weather (the only network code)
  routing/planner.py    checkpoints + ETAs, evaluation, ranking, recommendation
  routing/views.py      /api/plan/, /api/geocode/, /api/health/
  routing/tests/        unit tests (offline, with fakes for the three providers)
api/index.py   Vercel entry point for the Django WSGI app
vercel.json    static frontend build + Python function for /api/*
```

The planner takes its providers as arguments, so the whole pipeline is tested offline with fake routes and weather. Weather for all checkpoints is fetched in a few batched requests (40 points each, in parallel) and cached for 15 minutes.

### API

`POST /api/plan/`

```json
{ "origin": "Denver, CO", "destination": "Salt Lake City, UT",
  "departure": "2026-12-10T14:00:00Z", "load_lb": 42000, "interval_mi": 25 }
```

Returns three routes with geometry, per-level risk segments, checkpoints (ETA, wind/gust, rain, snow, temperature, level, drivers, load rule applied), mileage by level, average risk, rank, and per-hour heatmap levels, plus a `recommendation` with the deciding criterion and any warnings.

`GET /api/geocode/?q=denver` returns place suggestions. `GET /api/health/` is a liveness check.

## Run locally

```bash
# backend (Python 3.11+)
cd backend
pip install -r ../requirements.txt
python manage.py runserver 8000

# frontend (Node 18+), in another terminal
cd frontend
npm install
npm run dev          # http://localhost:5173, proxies /api to :8000
```

No API keys are needed. Optionally set `HTTP_USER_AGENT` to add a contact string to outgoing requests (the public services ask for one).

## Tests

```bash
cd backend && python manage.py test routing     # 38 tests: risk bands and load rules, sampling/ETAs,
                                                # ranking, heatmap hours, validation, endpoints
cd frontend && npm test                          # helper tests (merge/format)
```

## Deploy (Vercel)

The repo root is the Vercel project: `vercel.json` builds the frontend (`frontend/dist`) and serves Django from `api/index.py` for `/api/*` (60 s function limit; a typical request takes a few seconds).

## Limitations and next steps

- OSRM's public demo server and Photon are free, rate-limited services; for production use a paid or self-hosted router (OSRM/Valhalla with a truck profile) and geocoder, and put the weather call behind a longer cache.
- Forecasts only reach about 12 days ahead; later departures are rejected.
- Only wind, rain and snow are scored (no visibility, ice or road-surface data).
- Times are shown in the browser's time zone.
