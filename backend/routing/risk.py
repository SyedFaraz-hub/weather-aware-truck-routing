"""Weather risk classification for a truck at a single checkpoint.

Levels (ordered): low < moderate < high < severe < no_travel.

Threshold table from the assessment brief::

    Condition   Low        Moderate    High        Severe      No Travel
    Wind        <25 mph    25-34       35-44       45-54       >=55
    Rain        <0.10      0.10-0.25   0.25-0.50   0.50-1.00   >1.00   (in/hr)
    Snow        <0.5       0.5-1.0     1.0-2.0     2.0-3.0     >3.0    (in/hr)

Boundary decisions (the brief leaves the shared edges ambiguous):

* Wind is a whole-mph table, so each band starts at its lower bound
  (25, 35, 45, 55 mph are the first values of the next level up).
* Rain and snow follow the brief's own "No Travel" wording (``> 1.00``,
  ``> 3.0``): an upper bound belongs to the lower band, e.g. exactly
  0.25 in/hr rain is Moderate, 0.26 is High, exactly 1.00 is Severe.
  The "Low" row is "<" so the first value of Moderate is the lower bound.

Load rules (applied to wind, using the truck's load weight):

* wind >= 55 mph          -> No Travel for any load
* 45 <= wind < 55 and load > 30,000 lb -> No Travel
* 35 <= wind < 45 and load > 40,000 lb -> Severe (never lowers a level)
"""

from __future__ import annotations

from dataclasses import dataclass, field

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)
LEVEL_NAMES = ("low", "moderate", "high", "severe", "no_travel")

# Wind: level = number of lower bounds the speed has reached.
WIND_LOWER_BOUNDS = (25.0, 35.0, 45.0, 55.0)
# Rain / snow: level = number of upper bounds the rate has *exceeded* after the
# first bound (which is a lower bound of "moderate").
RAIN_MODERATE_FROM = 0.10
RAIN_UPPER_BOUNDS = (0.25, 0.50, 1.00)
SNOW_MODERATE_FROM = 0.5
SNOW_UPPER_BOUNDS = (1.0, 2.0, 3.0)

LOAD_NO_TRAVEL_WIND_LB = 30_000
LOAD_SEVERE_WIND_LB = 40_000


def classify_wind(mph: float) -> int:
    return sum(1 for bound in WIND_LOWER_BOUNDS if mph >= bound)


def _classify_rate(rate: float, moderate_from: float, upper_bounds: tuple) -> int:
    if rate < moderate_from:
        return LOW
    return MODERATE + sum(1 for bound in upper_bounds if rate > bound)


def classify_rain(inches_per_hour: float) -> int:
    return _classify_rate(inches_per_hour, RAIN_MODERATE_FROM, RAIN_UPPER_BOUNDS)


def classify_snow(inches_per_hour: float) -> int:
    return _classify_rate(inches_per_hour, SNOW_MODERATE_FROM, SNOW_UPPER_BOUNDS)


def apply_load_rules(wind_mph: float, wind_level: int, load_lb: float) -> tuple[int, str | None]:
    """Return ``(adjusted_wind_level, rule_text_or_None)``."""
    if wind_mph >= 55:
        return NO_TRAVEL, "Wind >= 55 mph: no travel for any load"
    if 45 <= wind_mph < 55 and load_lb > LOAD_NO_TRAVEL_WIND_LB:
        return NO_TRAVEL, "Wind 45-54 mph with load > 30,000 lb: no travel"
    if 35 <= wind_mph < 45 and load_lb > LOAD_SEVERE_WIND_LB and wind_level < SEVERE:
        return SEVERE, "Wind 35-44 mph with load > 40,000 lb: severe"
    return wind_level, None


@dataclass(frozen=True)
class Assessment:
    level: int
    wind_level: int
    rain_level: int
    snow_level: int
    drivers: tuple = field(default_factory=tuple)
    load_rule: str | None = None

    @property
    def level_name(self) -> str:
        return LEVEL_NAMES[self.level]


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> Assessment:
    """Classify one checkpoint. The overall level is the worst single condition."""
    base_wind = classify_wind(wind_mph)
    wind_level, load_rule = apply_load_rules(wind_mph, base_wind, load_lb)
    rain_level = classify_rain(rain_in_hr)
    snow_level = classify_snow(snow_in_hr)
    level = max(wind_level, rain_level, snow_level)
    drivers = tuple(
        name
        for name, lvl in (("wind", wind_level), ("rain", rain_level), ("snow", snow_level))
        if lvl == level and level > LOW
    )
    return Assessment(level, wind_level, rain_level, snow_level, drivers, load_rule)
