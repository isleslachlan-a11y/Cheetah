"""
Provides access to solar gain and design condition reference data.

Both JSON files live alongside this module in data/. Add new locations by
appending an entry (in alphabetical order) to each JSON file — no code changes
needed here.
"""

import json
from pathlib import Path

_DATA_DIR = Path(__file__).parent

_solar_gains: dict | None = None
_design_conditions: dict | None = None


def _load_solar_gains() -> dict:
    global _solar_gains
    if _solar_gains is None:
        with open(_DATA_DIR / "solar_gains.json", encoding="utf-8") as f:
            raw = json.load(f)
        _solar_gains = {k: v for k, v in raw.items() if not k.startswith("_")}
    return _solar_gains


def _load_design_conditions() -> dict:
    global _design_conditions
    if _design_conditions is None:
        with open(_DATA_DIR / "design_conditions.json", encoding="utf-8") as f:
            raw = json.load(f)
        _design_conditions = {k: v for k, v in raw.items() if not k.startswith("_")}
    return _design_conditions


def get_locations() -> list[str]:
    """Return a sorted list of all locations present in both data files."""
    solar = set(_load_solar_gains().keys())
    conditions = set(_load_design_conditions().keys())
    return sorted(solar & conditions)


def get_solar_gains(location: str) -> dict[str, float]:
    """
    Return solar gain values (W/m²) for a location, keyed by orientation.

    Orientations: N, NE, E, SE, S, SW, W, NW.
    Values are None where data has not yet been populated.

    Raises KeyError if location is not found.
    """
    data = _load_solar_gains()
    if location not in data:
        raise KeyError(f"Location '{location}' not found in solar_gains.json. "
                       f"Available: {sorted(data.keys())}")
    return data[location]


def get_design_conditions(location: str) -> dict:
    """
    Return summer and winter design conditions for a location.

    Keys: summer_db, summer_wb, summer_enthalpy, summer_humidity_ratio,
          winter_db, winter_enthalpy, winter_humidity_ratio.
    Values are None where data has not yet been populated.

    Raises KeyError if location is not found.
    """
    data = _load_design_conditions()
    if location not in data:
        raise KeyError(f"Location '{location}' not found in design_conditions.json. "
                       f"Available: {sorted(data.keys())}")
    return data[location]
