"""
Loaders for AIRAH reference data: activity types, glass types, wall types, roof types.

All data is sourced from the AIRAH Technical Handbook and stored in JSON files
in this directory. Functions use module-level caching to avoid repeated file I/O.
"""

from __future__ import annotations

import json
from pathlib import Path

_DATA_DIR = Path(__file__).parent

_activity_types: dict | None = None
_glass_types: dict | None = None
_wall_types: dict | None = None
_roof_types: dict | None = None


def _load(filename: str) -> dict:
    with open(_DATA_DIR / filename, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Activity types
# ---------------------------------------------------------------------------

def get_activity_types() -> dict:
    """Return all activity type entries keyed by snake_case identifier."""
    global _activity_types
    if _activity_types is None:
        _activity_types = _load("activity_types.json")
    return _activity_types


def get_activity_type(key: str) -> dict:
    """Return a single activity type entry by key."""
    data = get_activity_types()
    if key not in data:
        raise ValueError(
            f"Activity type '{key}' not found. "
            f"Available keys: {sorted(data.keys())}"
        )
    return data[key]


# ---------------------------------------------------------------------------
# Glass types
# ---------------------------------------------------------------------------

def get_glass_types() -> dict:
    """Return all glass type entries keyed by identifier."""
    global _glass_types
    if _glass_types is None:
        _glass_types = _load("glass_types.json")
    return _glass_types


def get_glass_type(key: str) -> dict:
    """Return a single glass type entry by key."""
    data = get_glass_types()
    if key not in data:
        raise ValueError(
            f"Glass type '{key}' not found. "
            f"Available keys: {sorted(data.keys())}"
        )
    return data[key]


# ---------------------------------------------------------------------------
# Wall types
# ---------------------------------------------------------------------------

def get_wall_types() -> dict:
    """Return all wall and partition entries keyed by identifier."""
    global _wall_types
    if _wall_types is None:
        _wall_types = _load("wall_types.json")
    return _wall_types


def get_wall_types_by_category(category: str) -> dict:
    """Return wall/partition entries filtered by category."""
    return {k: v for k, v in get_wall_types().items() if v["category"] == category}


def get_wall_type(key: str) -> dict:
    """Return a single wall type entry by key."""
    data = get_wall_types()
    if key not in data:
        raise ValueError(
            f"Wall type '{key}' not found. "
            f"Available keys: {sorted(data.keys())}"
        )
    return data[key]


# ---------------------------------------------------------------------------
# Roof types
# ---------------------------------------------------------------------------

def get_roof_types() -> dict:
    """Return all roof type entries keyed by identifier."""
    global _roof_types
    if _roof_types is None:
        _roof_types = _load("roof_types.json")
    return _roof_types


def get_roof_types_by_category(category: str) -> dict:
    """Return roof entries filtered by category."""
    return {k: v for k, v in get_roof_types().items() if v["category"] == category}


def get_roof_type(key: str) -> dict:
    """Return a single roof type entry by key."""
    data = get_roof_types()
    if key not in data:
        raise ValueError(
            f"Roof type '{key}' not found. "
            f"Available keys: {sorted(data.keys())}"
        )
    return data[key]
