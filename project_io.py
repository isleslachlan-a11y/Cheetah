"""
Project file I/O for the Cheetah Heat Load Calculator.

Handles reading and writing of project JSON files to /projects/.
No Streamlit imports — pure Python only.

Schema (v1 partitioned)
-----------------------
{
  "schema_version": 1,
  "project_id":     "uuid",
  "saved_at":       "ISO8601",
  "project_info":   { proj_name, proj_number, proj_engineer, proj_location },
  "building_defaults": { gp_fresh_air_per_person, ... },
  "design_conditions": { gp_internal_setpoint, ... },
  "rooms":          [ { inputs: {...}, results: {...} }, ... ]
}

Old schema (v1 legacy) used "project" and "global_params" keys.
Both schemas are read transparently; all writes use the new schema.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Directory
# ---------------------------------------------------------------------------

PROJECTS_DIR = Path(__file__).parent / "projects"
PROJECTS_DIR.mkdir(exist_ok=True)

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Error
# ---------------------------------------------------------------------------

class ProjectIOError(Exception):
    pass


# ---------------------------------------------------------------------------
# Section keys — single source of truth
# ---------------------------------------------------------------------------

# Maps section name → list of session-state keys belonging to that section.
# Used by save_section(), state_helpers snapshot, and UI dirty indicators.
SECTION_KEYS: dict[str, list[str]] = {
    "project_info": [
        "proj_name", "proj_number", "proj_engineer", "proj_location",
    ],
    "building_defaults": [
        "gp_fresh_air_per_person", "gp_infiltration_ach",
        "gp_occupant_sensible",    "gp_occupant_latent",
        "gp_equipment_w_person",   "gp_lighting_w_m2",
        "gp_u_wall",   "gp_u_window", "gp_u_roof", "gp_shgc",
        "gp_warmup_factor", "gp_bypass_factor", "gp_off_coil_temp",
    ],
    "design_conditions": [
        "gp_internal_setpoint", "gp_internal_hr", "gp_internal_rh",
        "gp_summer_db", "gp_summer_wb", "gp_summer_enthalpy", "gp_summer_hr",
        "gp_winter_db", "gp_winter_enthalpy", "gp_winter_hr",
    ],
    "rooms": [],  # handled separately via serialise_room()
}

# ---------------------------------------------------------------------------
# Default values (single source of truth — imported by state_helpers)
# ---------------------------------------------------------------------------

_DEFAULT_PROJECT_INFO: dict = {
    "proj_name":     "",
    "proj_number":   "",
    "proj_engineer": "",
    "proj_location": "",
}

_DEFAULT_BUILDING_VALUES: dict = {
    "gp_fresh_air_per_person": 10.0,
    "gp_infiltration_ach":     0.5,
    "gp_occupant_sensible":    75.0,
    "gp_occupant_latent":      55.0,
    "gp_equipment_w_person":   120.0,
    "gp_lighting_w_m2":        10.0,
    "gp_u_wall":               0.8,
    "gp_u_window":             6.0,
    "gp_u_roof":               0.5,
    "gp_shgc":                 0.6,
    "gp_warmup_factor":        0.10,
    "gp_bypass_factor":        0.15,
    "gp_off_coil_temp":        12.0,
}

_DEFAULT_DESIGN_VALUES: dict = {
    "gp_internal_setpoint":    23.0,
    "gp_internal_hr":          0.0087,
    "gp_internal_rh":          50.0,
    "gp_summer_db":            32.0,
    "gp_summer_wb":            25.5,
    "gp_summer_enthalpy":      78.088,
    "gp_summer_hr":            0.01794,
    "gp_winter_db":            7.0,
    "gp_winter_enthalpy":      14.83,
    "gp_winter_hr":            0.00309,
}

# Combined defaults — single source of truth for all session-state keys.
# Imported by state_helpers and used to guard against zero/None corruption.
DEFAULTS: dict = {
    **_DEFAULT_PROJECT_INFO,
    **_DEFAULT_BUILDING_VALUES,
    **_DEFAULT_DESIGN_VALUES,
}


# ---------------------------------------------------------------------------
# Default project dict
# ---------------------------------------------------------------------------

def new_project() -> dict:
    """Return a blank project dict in the current (partitioned) schema."""
    return {
        "schema_version": SCHEMA_VERSION,
        "project_id":     str(uuid.uuid4()),
        "saved_at":       "",
        "project_info":   dict(_DEFAULT_PROJECT_INFO),
        "building_defaults": dict(_DEFAULT_BUILDING_VALUES),
        "design_conditions": dict(_DEFAULT_DESIGN_VALUES),
        "rooms":          [],
    }


# ---------------------------------------------------------------------------
# File naming helpers
# ---------------------------------------------------------------------------

def _safe_segment(s: str) -> str:
    """Replace spaces with underscores and strip non-alphanumeric characters."""
    s = s.strip().replace(" ", "_")
    s = re.sub(r"[^a-zA-Z0-9_\-]", "", s)
    return s[:60]


def _resolve_filepath_stem(stem: str, project_id: str) -> Path:
    """
    Return the Path for the given filename stem, resolving collisions.
    If the file already belongs to project_id, return it directly (overwrite).
    Otherwise append a counter.
    """
    target = PROJECTS_DIR / f"{stem}.json"

    if not target.exists():
        return target

    try:
        existing_id = json.loads(target.read_text(encoding="utf-8")).get("project_id")
        if existing_id == project_id:
            return target
    except Exception:
        pass

    counter = 2
    while True:
        candidate = PROJECTS_DIR / f"{stem}_{counter}.json"
        if not candidate.exists():
            return candidate
        try:
            existing_id = json.loads(candidate.read_text(encoding="utf-8")).get("project_id")
            if existing_id == project_id:
                return candidate
        except Exception:
            pass
        counter += 1


def get_project_filepath(project_data: dict, custom_name: str | None = None) -> Path:
    """
    Return the Path where project_data should be saved.
    Handles both old ('project') and new ('project_info') schemas.
    """
    project_id = project_data.get("project_id", str(uuid.uuid4()))

    if custom_name:
        stem = _safe_segment(custom_name.removesuffix(".json")) or "untitled"
        return _resolve_filepath_stem(stem, project_id)

    proj = project_data.get("project_info") or project_data.get("project", {})
    num  = _safe_segment(proj.get("proj_number", ""))
    name = _safe_segment(proj.get("proj_name", ""))

    if num and name:
        stem = f"{num}_{name}"
    elif num:
        stem = num
    elif name:
        stem = name
    else:
        stem = "untitled"

    return _resolve_filepath_stem(stem, project_id)


# ---------------------------------------------------------------------------
# Schema migration (old → new)
# ---------------------------------------------------------------------------

def _migrate_old_schema(old: dict) -> dict:
    """Convert legacy schema (project + global_params) to partitioned schema."""
    proj = old.get("project", {})
    gp   = old.get("global_params", {})

    project_info = {k: proj.get(k, _DEFAULT_PROJECT_INFO.get(k, ""))
                    for k in SECTION_KEYS["project_info"]}

    building_defaults = {k: gp.get(k, _DEFAULT_BUILDING_VALUES[k])
                         for k in SECTION_KEYS["building_defaults"]}

    design_conditions = {k: gp.get(k, _DEFAULT_DESIGN_VALUES[k])
                         for k in SECTION_KEYS["design_conditions"]}

    return {
        "schema_version":    old.get("schema_version", SCHEMA_VERSION),
        "project_id":        old.get("project_id", str(uuid.uuid4())),
        "saved_at":          old.get("saved_at", ""),
        "project_info":      project_info,
        "building_defaults": building_defaults,
        "design_conditions": design_conditions,
        "rooms":             old.get("rooms", []),
    }


# ---------------------------------------------------------------------------
# Create / patch file  (pure Python — no session state access)
# ---------------------------------------------------------------------------

def create_full_file(project_data: dict) -> Path:
    """
    Write a complete project file from a dict.  Stamps saved_at.
    project_data must include all section keys.
    Returns the Path of the written file.
    """
    data = copy.deepcopy(project_data)
    data["saved_at"]       = datetime.now(timezone.utc).isoformat()
    data["schema_version"] = SCHEMA_VERSION
    if not data.get("project_id"):
        data["project_id"] = str(uuid.uuid4())

    filepath = get_project_filepath(data)

    try:
        filepath.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        raise ProjectIOError(f"Failed to write project file {filepath}: {exc}") from exc

    return filepath


def patch_section(filepath: Path, section: str, section_data) -> None:
    """
    Read filepath, update only the named section, and write back.
    section_data: dict for project_info/building_defaults/design_conditions,
                  list for rooms.
    """
    try:
        raw  = filepath.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectIOError(f"Cannot read {filepath}: {exc}") from exc

    data[section]   = section_data
    data["saved_at"] = datetime.now(timezone.utc).isoformat()

    try:
        filepath.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        raise ProjectIOError(f"Failed to patch {filepath}: {exc}") from exc


# ---------------------------------------------------------------------------
# Legacy save_project() — still used by Save As dialog
# ---------------------------------------------------------------------------

def save_project(
    project_data: dict,
    filepath: Path | None = None,
    custom_name: str | None = None,
) -> Path:
    """
    Write a full project dict to disk.  Used by Save As.
    project_data may use old or new schema; always written as new schema.
    """
    data = copy.deepcopy(project_data)
    data["saved_at"]       = datetime.now(timezone.utc).isoformat()
    data["schema_version"] = SCHEMA_VERSION

    # Migrate on the way out if old schema was passed
    if "project" in data and "project_info" not in data:
        data = _migrate_old_schema(data)
        data["saved_at"] = datetime.now(timezone.utc).isoformat()

    if filepath is None:
        filepath = get_project_filepath(data, custom_name=custom_name)

    try:
        filepath.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        raise ProjectIOError(f"Failed to write project file {filepath}: {exc}") from exc

    return filepath


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------

def load_project(filepath: Path) -> dict:
    """
    Read a project file and normalise to the current (partitioned) schema.
    Returns a dict; never raises for schema mismatches — migrates silently.
    """
    try:
        raw  = filepath.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectIOError(f"Failed to read project file {filepath}: {exc}") from exc

    version = data.get("schema_version", 1)
    if version > SCHEMA_VERSION:
        raise ProjectIOError(
            f"Project file uses schema version {version} but this app supports "
            f"up to version {SCHEMA_VERSION}. Please upgrade the application."
        )

    # Migrate old schema transparently
    if "project" in data and "project_info" not in data:
        data = _migrate_old_schema(data)

    return data


# ---------------------------------------------------------------------------
# List / Delete
# ---------------------------------------------------------------------------

def list_projects() -> list[dict]:
    """
    Scan PROJECTS_DIR for all *.json files.  Handles both old and new schema.
    Returns list of summary dicts sorted by saved_at descending.
    """
    summaries = []
    for p in PROJECTS_DIR.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            # Support both new (project_info) and old (project) schema
            proj = data.get("project_info") or data.get("project", {})
            summaries.append({
                "filepath":      p,
                "proj_name":     proj.get("proj_name", ""),
                "proj_number":   proj.get("proj_number", ""),
                "proj_engineer": proj.get("proj_engineer", ""),
                "proj_location": proj.get("proj_location", ""),
                "saved_at":      data.get("saved_at") or "",
                "room_count":    len(data.get("rooms", [])),
                "project_id":    data.get("project_id", ""),
            })
        except Exception as exc:
            logger.warning("Skipping unreadable project file %s: %s", p, exc)

    summaries.sort(key=lambda x: x["saved_at"], reverse=True)
    return summaries


def delete_project(filepath: Path) -> None:
    """Delete a project file. Raises ProjectIOError if not found."""
    if not filepath.exists():
        raise ProjectIOError(f"Project file not found: {filepath}")
    try:
        filepath.unlink()
    except OSError as exc:
        raise ProjectIOError(f"Failed to delete {filepath}: {exc}") from exc


# ---------------------------------------------------------------------------
# Room serialisation
# ---------------------------------------------------------------------------

_RESULTS_FIELD_DEFAULTS: dict = {
    "effective_setpoint": 23.0,
    "effective_rh":       0.0,
    "activity_label":     "",
}


def serialise_room(room_inputs, room_results) -> dict:
    """Convert RoomInputs + RoomResults dataclasses to a plain JSON-safe dict."""
    return {
        "inputs":  dataclasses.asdict(room_inputs),
        "results": dataclasses.asdict(room_results),
    }


def deserialise_room(room_dict: dict) -> tuple:
    """
    Convert a plain dict back to (RoomInputs, RoomResults).
    Missing keys receive their dataclass default values (forward compatibility).
    """
    from calculations.heat_loads import RoomInputs, RoomResults  # late import

    inputs  = _build_dataclass(RoomInputs,  room_dict.get("inputs",  {}))
    results = _build_dataclass(RoomResults, room_dict.get("results", {}), _RESULTS_FIELD_DEFAULTS)
    return inputs, results


def _build_dataclass(cls, source: dict, extra_defaults: dict | None = None):
    """Construct a dataclass instance from a dict, filling missing fields with defaults."""
    extra_defaults = extra_defaults or {}
    kwargs = {}
    for f in dataclasses.fields(cls):
        if f.name in source:
            kwargs[f.name] = source[f.name]
        elif f.name in extra_defaults:
            kwargs[f.name] = extra_defaults[f.name]
        elif f.default is not dataclasses.MISSING:
            kwargs[f.name] = f.default
        elif f.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
            kwargs[f.name] = f.default_factory()
        else:
            ann = f.type if isinstance(f.type, type) else None
            if ann is float:
                kwargs[f.name] = 0.0
            elif ann is int:
                kwargs[f.name] = 0
            elif ann is str:
                kwargs[f.name] = ""
            elif ann is bool:
                kwargs[f.name] = False
            else:
                kwargs[f.name] = None
    return cls(**kwargs)
