from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from routing import planner, providers
from routing.tests import fakes

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
DEPART = NOW + timedelta(hours=6)


def params(**kw):
    base = dict(origin="A", destination="B", departure=DEPART, load_lb=20_000, interval_mi=25)
    base.update(kw)
    return planner.PlanParams(**base)


def router_with(*routes):
    return lambda o, d, n: list(routes)


class SamplingTests(SimpleTestCase):
    def setUp(self):
        self.route = fakes.straight_route(35.0, -100.0, 35.0, -98.0)  # ~113 mi at 60 mph

    def test_checkpoints_every_interval_and_at_destination(self):
        samples = planner.sample_route(self.route, 25, DEPART, 1.0)
        miles = [round(s.mile, 1) for s in samples]
        self.assertEqual(miles[:5], [0.0, 25.0, 50.0, 75.0, 100.0])
        self.assertAlmostEqual(samples[-1].mile, self.route.distance_mi, places=3)

    def test_interval_choices_change_checkpoint_count(self):
        counts = {n: len(planner.sample_route(self.route, n, DEPART, 1.0)) for n in (10, 25, 50)}
        self.assertGreater(counts[10], counts[25])
        self.assertGreater(counts[25], counts[50])

    def test_etas_increase_and_match_speed(self):
        samples = planner.sample_route(self.route, 25, DEPART, 1.0)
        etas = [s.eta for s in samples]
        self.assertEqual(etas, sorted(etas))
        self.assertEqual(samples[0].eta, DEPART)
        # 25 miles at 60 mph = 25 minutes
        self.assertAlmostEqual((samples[1].eta - DEPART).total_seconds() / 60, 25, delta=0.2)

    def test_speed_factor_scales_etas(self):
        slow = planner.sample_route(self.route, 25, DEPART, 1.5)
        self.assertAlmostEqual((slow[1].eta - DEPART).total_seconds() / 60, 37.5, delta=0.3)

    def test_coverage_spans_the_whole_route_without_gaps(self):
        samples = planner.sample_route(self.route, 25, DEPART, 1.0)
        self.assertEqual(samples[0].covers_from, 0.0)
        self.assertAlmostEqual(samples[-1].covers_to, self.route.distance_mi, places=3)
        for a, b in zip(samples, samples[1:]):
            self.assertAlmostEqual(a.covers_to, b.covers_from, places=6)


class PlanTripTests(SimpleTestCase):
    def run_plan(self, routes, wind_for, **kw):
        return planner.plan_trip(
            params(**kw),
            geocoder=fakes.geocoder,
            router=router_with(*routes),
            weather_fn=fakes.weather_by_route_wind(wind_for),
            now=NOW,
        )

    def test_calm_weather_is_all_low(self):
        r = fakes.straight_route(35.0, -100.0, 35.0, -98.0)
        plan = self.run_plan([r], lambda lat, lon: 5.0)
        route = plan["routes"][0]
        self.assertEqual(route["summary"]["max_level_name"], "low")
        self.assertAlmostEqual(sum(route["summary"]["miles_by_level"].values()), route["distance_mi"], delta=0.2)
        self.assertEqual(len(route["heatmap"][0]["levels"]), 49)
        self.assertEqual(route["summary"]["avg_risk"], 0)

    def test_severe_stretch_is_measured_in_miles(self):
        r = fakes.straight_route(35.0, -100.0, 35.0, -98.0)
        # windy only in the western half of the corridor
        plan = self.run_plan([r], lambda lat, lon: 50.0 if lon < -99.0 else 5.0, load_lb=10_000)
        m = plan["routes"][0]["summary"]["miles_by_level"]
        self.assertAlmostEqual(m["severe"], plan["routes"][0]["distance_mi"] / 2, delta=13)
        self.assertEqual(m["no_travel"], 0)

    def test_load_rule_changes_outcome(self):
        r = fakes.straight_route(35.0, -100.0, 35.0, -98.0)
        light = self.run_plan([r], lambda lat, lon: 50.0, load_lb=10_000)["routes"][0]["summary"]
        heavy = self.run_plan([r], lambda lat, lon: 50.0, load_lb=40_000)["routes"][0]["summary"]
        self.assertEqual(light["max_level_name"], "severe")
        self.assertEqual(heavy["max_level_name"], "no_travel")
        self.assertTrue(heavy["blocked"])

    def test_recommends_route_with_fewest_severe_miles_even_if_slower(self):
        fast = fakes.straight_route(35.0, -100.0, 35.0, -98.0, mph=65, via="fast")
        slow = fakes.straight_route(35.2, -100.0, 35.2, -98.0, mph=50, via="slow")  # different latitude -> different weather
        plan = self.run_plan([fast, slow], lambda lat, lon: 50.0 if lat < 35.1 else 5.0, load_lb=10_000)
        self.assertEqual(plan["recommendation"]["route_id"], "Route B")
        self.assertTrue(plan["routes"][1]["recommended"])
        self.assertEqual([r["rank"] for r in plan["routes"]], [2, 1])
        self.assertIn("Severe", plan["recommendation"]["reasons"][0])

    def test_no_travel_miles_count_as_severe_or_worse(self):
        # Route A: lots of No Travel, no Severe. Route B: some Severe. B must win.
        a = fakes.straight_route(35.0, -100.0, 35.0, -98.0, mph=65, via="a")
        b = fakes.straight_route(35.2, -100.0, 35.2, -98.0, mph=50, via="b")

        def wind(lat, lon):
            return 58.0 if lat < 35.1 else 50.0  # a -> no travel (any load), b -> severe (light load)

        plan = self.run_plan([a, b], wind, load_lb=10_000)
        self.assertEqual(plan["recommendation"]["route_id"], "Route B")

    def test_ties_on_risk_fall_back_to_travel_time(self):
        fast = fakes.straight_route(35.0, -100.0, 35.0, -98.0, mph=65)
        slow = fakes.straight_route(35.2, -100.0, 35.2, -98.0, mph=50)
        plan = self.run_plan([slow, fast], lambda lat, lon: 5.0)
        self.assertEqual(plan["recommendation"]["route_id"], "Route B")  # the faster one, listed second

    def test_all_routes_blocked_adds_warning(self):
        r = fakes.straight_route(35.0, -100.0, 35.0, -98.0)
        plan = self.run_plan([r], lambda lat, lon: 60.0)
        self.assertTrue(any("No Travel" in w for w in plan["recommendation"]["warnings"]))

    def test_heatmap_uses_forecast_hour_after_departure(self):
        r = fakes.straight_route(35.0, -100.0, 35.0, -98.0)

        def weather_fn(points, start_date, end_date):
            start = datetime.fromisoformat(start_date).replace(tzinfo=timezone.utc)
            out = {}
            for lat, lon in points:
                h = fakes.uniform_hourly(start)
                # storm exactly 10 hours after departure
                idx = int((DEPART - start).total_seconds() // 3600) + 10
                h.wind_mph[idx] = 60.0
                out[providers.weather_key(lat, lon)] = h
            return out

        plan = planner.plan_trip(params(), geocoder=fakes.geocoder, router=router_with(r), weather_fn=weather_fn, now=NOW)
        levels = plan["routes"][0]["heatmap"][0]["levels"]
        self.assertEqual(levels[10], 4)
        self.assertEqual(levels[9], 0)
        self.assertEqual(levels[11], 0)

    def test_checkpoint_uses_weather_at_its_own_eta(self):
        r = fakes.straight_route(35.0, -100.0, 35.0, -97.0, mph=30)  # ~170 miles, ~5.7 h

        def weather_fn(points, start_date, end_date):
            start = datetime.fromisoformat(start_date).replace(tzinfo=timezone.utc)
            out = {}
            for lat, lon in points:
                h = fakes.uniform_hourly(start)
                idx = int((DEPART - start).total_seconds() // 3600) + 3  # windy 3 h after departure only
                h.wind_mph[idx] = 50.0
                out[providers.weather_key(lat, lon)] = h
            return out

        plan = planner.plan_trip(params(speed_factor=1.0), geocoder=fakes.geocoder, router=router_with(r), weather_fn=weather_fn, now=NOW)
        cps = plan["routes"][0]["checkpoints"]
        windy = [c for c in cps if c["wind_mph"] >= 45]
        self.assertTrue(windy)
        for c in windy:
            eta = datetime.fromisoformat(c["eta"].replace("Z", "+00:00"))
            self.assertAlmostEqual((eta - DEPART).total_seconds() / 3600, 3, delta=0.5)
        self.assertLess(len(windy), len(cps))  # not every checkpoint is hit by the storm


class ParamsTests(SimpleTestCase):
    good = {"origin": "A", "destination": "B", "departure": "2026-12-09T08:00:00Z", "load_lb": 25000, "interval_mi": 25}

    def test_valid_payload(self):
        p = planner.parse_params(self.good, now=NOW)
        self.assertEqual((p.load_lb, p.interval_mi), (25000, 25))

    def test_rejects_bad_input(self):
        for patch in (
            {"origin": ""},
            {"load_lb": "abc"},
            {"load_lb": 90_000},
            {"load_lb": -1},
            {"interval_mi": 30},
            {"departure": "tomorrow"},
            {"departure": "2026-12-01T08:00:00Z"},
            {"departure": "2027-02-01T08:00:00Z"},
        ):
            with self.subTest(patch=patch), self.assertRaises(planner.PlanError):
                planner.parse_params({**self.good, **patch}, now=NOW)
