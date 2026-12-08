from django.test import SimpleTestCase

from routing import risk
from routing.risk import HIGH, LOW, MODERATE, NO_TRAVEL, SEVERE


class WindBandsTests(SimpleTestCase):
    def test_wind_bands(self):
        cases = {0: LOW, 24.9: LOW, 25: MODERATE, 34.9: MODERATE, 35: HIGH, 44.9: HIGH, 45: SEVERE, 54.9: SEVERE, 55: NO_TRAVEL, 80: NO_TRAVEL}
        for mph, level in cases.items():
            with self.subTest(mph=mph):
                self.assertEqual(risk.classify_wind(mph), level)


class RainSnowBandsTests(SimpleTestCase):
    def test_rain_bands(self):
        cases = {0: LOW, 0.099: LOW, 0.10: MODERATE, 0.25: MODERATE, 0.26: HIGH, 0.50: HIGH, 0.51: SEVERE, 1.00: SEVERE, 1.01: NO_TRAVEL}
        for rate, level in cases.items():
            with self.subTest(rate=rate):
                self.assertEqual(risk.classify_rain(rate), level)

    def test_snow_bands(self):
        cases = {0: LOW, 0.49: LOW, 0.5: MODERATE, 1.0: MODERATE, 1.01: HIGH, 2.0: HIGH, 2.01: SEVERE, 3.0: SEVERE, 3.01: NO_TRAVEL}
        for rate, level in cases.items():
            with self.subTest(rate=rate):
                self.assertEqual(risk.classify_snow(rate), level)


class LoadRuleTests(SimpleTestCase):
    def test_extreme_wind_is_no_travel_for_any_load(self):
        self.assertEqual(risk.assess(55, 0, 0, 0).level, NO_TRAVEL)
        self.assertEqual(risk.assess(70, 0, 0, 10_000).level, NO_TRAVEL)

    def test_45_to_54_wind_heavy_load_is_no_travel(self):
        self.assertEqual(risk.assess(50, 0, 0, 30_001).level, NO_TRAVEL)
        self.assertIsNotNone(risk.assess(50, 0, 0, 30_001).load_rule)

    def test_45_to_54_wind_light_load_stays_severe(self):
        self.assertEqual(risk.assess(50, 0, 0, 30_000).level, SEVERE)  # exactly 30,000 is not "> 30,000"
        self.assertEqual(risk.assess(50, 0, 0, 20_000).level, SEVERE)

    def test_35_to_44_wind_over_40k_is_severe(self):
        self.assertEqual(risk.assess(40, 0, 0, 40_001).level, SEVERE)
        self.assertEqual(risk.assess(40, 0, 0, 40_000).level, HIGH)  # not "> 40,000"
        self.assertEqual(risk.assess(40, 0, 0, 15_000).level, HIGH)

    def test_load_rule_never_applies_below_35_mph(self):
        self.assertEqual(risk.assess(30, 0, 0, 80_000).level, MODERATE)

    def test_load_rule_never_lowers_a_level(self):
        a = risk.assess(40, 2.5, 0, 45_000)  # rain is already NO_TRAVEL
        self.assertEqual(a.level, NO_TRAVEL)


class AssessTests(SimpleTestCase):
    def test_overall_level_is_worst_condition_and_names_drivers(self):
        a = risk.assess(10, 0.3, 1.5, 20_000)
        self.assertEqual((a.wind_level, a.rain_level, a.snow_level), (LOW, HIGH, HIGH))
        self.assertEqual(a.level, HIGH)
        self.assertEqual(set(a.drivers), {"rain", "snow"})

    def test_calm_weather_has_no_drivers(self):
        a = risk.assess(5, 0, 0, 50_000)
        self.assertEqual(a.level, LOW)
        self.assertEqual(a.drivers, ())
