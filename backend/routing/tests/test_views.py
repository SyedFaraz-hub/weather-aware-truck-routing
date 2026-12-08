import json
from unittest import mock

from django.test import SimpleTestCase

from routing import planner, providers


class ViewTests(SimpleTestCase):
    def post(self, body):
        return self.client.post("/api/plan/", data=json.dumps(body), content_type="application/json")

    def test_health(self):
        self.assertEqual(self.client.get("/api/health/").json(), {"status": "ok"})

    def test_plan_requires_post(self):
        self.assertEqual(self.client.get("/api/plan/").status_code, 405)

    def test_bad_json(self):
        r = self.client.post("/api/plan/", data="{nope", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_validation_error_is_400_with_message(self):
        r = self.post({"origin": "", "destination": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("required", r.json()["error"])

    def test_provider_failure_is_reported(self):
        with mock.patch.object(planner, "plan_trip", side_effect=providers.ProviderError("weather down", 502)), mock.patch.object(
            planner, "parse_params"
        ):
            r = self.post({"origin": "a", "destination": "b"})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["error"], "weather down")

    def test_geocode_endpoint(self):
        with mock.patch.object(providers, "geocode_search", return_value=[providers.Place("Dallas, TX", 32.78, -96.8)]):
            r = self.client.get("/api/geocode/?q=dallas")
        self.assertEqual(r.json()["results"][0]["label"], "Dallas, TX")

    def test_latlon_input_skips_geocoder(self):
        place = providers.parse_latlon("41.8781, -87.6298")
        self.assertEqual((place.lat, place.lon), (41.8781, -87.6298))
        self.assertIsNone(providers.parse_latlon("Chicago"))
