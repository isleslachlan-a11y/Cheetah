"""
Session state helpers.

Single source of truth for reading and writing project data in session state.
Owns initialisation, snapshot-based change detection, and section-gated autosave.

Initialisation contract
-----------------------
  init_session_state() — called on every rerun.  Uses the "_session_ready"
  sentinel to ensure the first-run block (writing all proj_* and gp_* defaults)
  executes exactly once per browser session.  UI navigation state is initialised
  with "if not in" guards on every rerun (these keys hold no user data).

  "New Project" explicitly deletes "_session_ready" before calling st.rerun(),
  causing the first-run block to execute again with fresh defaults.

Snapshot / dirty detection
--------------------------
  The snapshot mirrors the partitioned JSON schema:
    { "project_info": {...}, "building_defaults": {...},
      "design_conditions": {...}, "rooms": [...] }

  section_has_changes(section) — per-section dirty check.
  tab_has_changes(step_key)    — same, keyed by navigator step name.
  has_changes()                — True if ANY section is dirty.

  autosave_section(section) — change-gated: patches only that section on disk.
  autosave()               — change-gated: saves all dirty sections.
"""

from __future__ import annotations

import copy
import uuid as _uuid
from pathlib import Path

import streamlit as st

from calculations.heat_loads import GlobalParams
from data.locations import get_solar_gains


# ---------------------------------------------------------------------------
# Read-only accessors
# ---------------------------------------------------------------------------

def get_global_params() -> GlobalParams:
    """Build a GlobalParams dataclass from current gp_* session state keys."""
    s = st.session_state
    return GlobalParams(
        location=s.get("proj_location", ""),
        internal_setpoint=float(s.get("gp_internal_setpoint", 23.0)),
        summer_db=float(s.get("gp_summer_db", 32.0)),
        summer_wb=float(s.get("gp_summer_wb", 25.5)),
        summer_enthalpy=float(s.get("gp_summer_enthalpy", 78.088)),
        summer_humidity_ratio=float(s.get("gp_summer_hr", 0.01794)),
        winter_db=float(s.get("gp_winter_db", 7.0)),
        winter_enthalpy=float(s.get("gp_winter_enthalpy", 14.83)),
        winter_humidity_ratio=float(s.get("gp_winter_hr", 0.00309)),
        internal_humidity_ratio=float(s.get("gp_internal_hr", 0.0087)),
        warmup_factor=float(s.get("gp_warmup_factor", 0.10)),
        bypass_factor=float(s.get("gp_bypass_factor", 0.15)),
        t_off_coil=float(s.get("gp_off_coil_temp", 12.0)),
    )


def get_project_info() -> dict:
    """Return project metadata from proj_* session state keys."""
    s = st.session_state
    return {
        "name":     s.get("proj_name", ""),
        "number":   s.get("proj_number", ""),
        "engineer": s.get("proj_engineer", ""),
        "location": s.get("proj_location", ""),
    }


def get_solar_gains_safe(location: str) -> dict[str, float]:
    """Return solar gains for a location, or empty dict if unavailable."""
    if not location:
        return {}
    try:
        raw = get_solar_gains(location)
        return {k: float(v) for k, v in raw.items() if v is not None}
    except KeyError:
        return {}


# ---------------------------------------------------------------------------
# Edit-mode helpers
# ---------------------------------------------------------------------------

def is_edit_mode(section: str) -> bool:
    """Return True if the given section is currently in edit mode."""
    return st.session_state.get("_edit_mode", {}).get(section, False)


def set_edit_mode(section: str, value: bool) -> None:
    """Enter or exit edit mode for a section."""
    modes = dict(st.session_state.get("_edit_mode", {}))
    modes[section] = value
    st.session_state["_edit_mode"] = modes


# ---------------------------------------------------------------------------
# Section load from file
# ---------------------------------------------------------------------------

def load_section_into_state(section: str) -> None:
    """
    Read one section of the active project JSON file and write into session state.
    Called when a tab becomes active for the first time in a session, or on Edit/Cancel.
    Does nothing if no project file is set or the file does not exist.

    Defensive: numeric gp_* keys that are None or zero in the JSON are replaced
    with the canonical DEFAULTS value so that corrupt/empty JSON can never write
    zeros into session state and make number_input widgets appear blank.
    """
    import json
    from project_io import SECTION_KEYS, DEFAULTS, deserialise_room

    filepath = st.session_state.get("project_file")
    if filepath is None:
        return
    if not isinstance(filepath, Path):
        filepath = Path(filepath)
    if not filepath.exists():
        return

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return

    if section == "rooms":
        rooms = []
        for room_dict in data.get("rooms", []):
            try:
                inputs, results = deserialise_room(room_dict)
                rooms.append({"inputs": inputs, "results": results})
            except Exception:
                pass
        st.session_state["rooms"] = rooms
    else:
        # Numeric gp_* keys must never be written as None or 0 — use DEFAULTS fallback
        numeric_keys: set[str] = set(
            SECTION_KEYS.get("building_defaults", [])
            + SECTION_KEYS.get("design_conditions", [])
        )
        for key, value in data.get(section, {}).items():
            if key in numeric_keys and (value is None or value == 0 or value == 0.0):
                st.session_state[key] = DEFAULTS.get(key, value)
            else:
                st.session_state[key] = value


# ---------------------------------------------------------------------------
# Explicit save helper (named alias for autosave_section)
# ---------------------------------------------------------------------------

def save_section(section: str) -> bool:
    """Save one section to disk. Used by explicit Save buttons."""
    return autosave_section(section)


# ---------------------------------------------------------------------------
# Compatibility stub (no longer the truth source; snapshot comparison is)
# ---------------------------------------------------------------------------

def mark_unsaved() -> None:
    st.session_state["unsaved_changes"] = True


_mark_unsaved = mark_unsaved


# ---------------------------------------------------------------------------
# Rooms serialisation helper
# ---------------------------------------------------------------------------

def _serialise_rooms() -> list:
    """Return a serialised (JSON-safe) copy of the current rooms list."""
    from project_io import serialise_room
    result = []
    for r in st.session_state.get("rooms", []):
        try:
            result.append(serialise_room(r["inputs"], r["results"]))
        except Exception:
            pass
    return result


# ---------------------------------------------------------------------------
# Snapshot helpers
# ---------------------------------------------------------------------------

def _collect_section_data(section: str) -> dict | list:
    """Collect current session-state data for one section."""
    from project_io import SECTION_KEYS
    if section == "rooms":
        return _serialise_rooms()
    return {k: st.session_state.get(k) for k in SECTION_KEYS[section]}


def _collect_full_snapshot() -> dict:
    """Collect all sections into a snapshot dict matching the JSON schema."""
    from project_io import SECTION_KEYS
    snap: dict = {}
    for section in SECTION_KEYS:
        snap[section] = _collect_section_data(section)
    return snap


def update_snapshot() -> None:
    """Full snapshot rebuild — call after a full save or load."""
    st.session_state["_saved_snapshot"] = _collect_full_snapshot()
    st.session_state["unsaved_changes"] = False


def _update_snapshot_section(section: str) -> None:
    """Update only one section of the snapshot (after a section patch)."""
    snapshot = st.session_state.get("_saved_snapshot")
    if snapshot is None:
        update_snapshot()
        return
    snapshot = copy.copy(snapshot)
    snapshot[section] = _collect_section_data(section)
    st.session_state["_saved_snapshot"] = snapshot


def _normalise_section(data: dict | list) -> dict | list:
    """Round floats to 6 dp to avoid spurious float-equality mismatches."""
    if isinstance(data, list):
        return data  # room serialisation is already canonical
    result = {}
    for k, v in data.items():
        result[k] = round(v, 6) if isinstance(v, float) else v
    return result


def section_has_changes(section: str) -> bool:
    """Return True if the given section differs from the saved snapshot."""
    snapshot = st.session_state.get("_saved_snapshot")
    if snapshot is None:
        # No snapshot — changed if there is any meaningful data
        return bool(
            st.session_state.get("proj_name", "")
            or st.session_state.get("rooms", [])
        )

    current = _collect_section_data(section)
    saved   = snapshot.get(section, {} if section != "rooms" else [])

    if section == "rooms":
        return current != saved

    return _normalise_section(current) != _normalise_section(saved)


def has_changes() -> bool:
    """Return True if any section has unsaved changes."""
    from project_io import SECTION_KEYS
    return any(section_has_changes(s) for s in SECTION_KEYS)


def tab_has_changes(step_key: str) -> bool:
    """
    Per-tab dirty indicator — delegates to section_has_changes().
    step_key names match SECTION_KEYS keys directly.
    """
    from project_io import SECTION_KEYS
    if step_key not in SECTION_KEYS:
        return False
    return section_has_changes(step_key)


# ---------------------------------------------------------------------------
# Session state initialisation
# ---------------------------------------------------------------------------

def init_session_state() -> None:
    """
    Initialise session state.  Called on every Streamlit rerun.

    The "_session_ready" sentinel gates the first-run block so that ALL
    proj_* and gp_* defaults are written EXACTLY ONCE per browser session.
    After that, those keys are owned by widgets and explicit user actions only.

    "New Project" deletes "_session_ready" before calling st.rerun() so that
    this block runs again with fresh blank defaults on the next rerun.
    """
    from project_io import _DEFAULT_BUILDING_VALUES, _DEFAULT_DESIGN_VALUES
    from data.locations import get_locations

    if "_session_ready" not in st.session_state:
        # ── First run (or post-New-Project reset) ──────────────────────────
        st.session_state["project_id"]       = None
        st.session_state["project_file"]     = None
        st.session_state["unsaved_changes"]  = False
        st.session_state["_saved_snapshot"]  = None
        st.session_state["_last_save_msg"]   = ""

        # Project information
        st.session_state["proj_name"]        = ""
        st.session_state["proj_number"]      = ""
        st.session_state["proj_engineer"]    = ""
        locs = get_locations()
        st.session_state["proj_location"]    = locs[0] if locs else ""

        # Building defaults
        for k, v in _DEFAULT_BUILDING_VALUES.items():
            st.session_state[k] = v

        # Design conditions
        for k, v in _DEFAULT_DESIGN_VALUES.items():
            st.session_state[k] = v

        # Rooms
        st.session_state["rooms"]        = []
        st.session_state["da09_results"] = []

        # Snapshot the blank defaults so a new session reads as "no changes"
        update_snapshot()

        st.session_state["_loaded_sections"] = set()
        st.session_state["_edit_mode"] = {
            "project_info": False,
            "building_defaults": False,
            "design_conditions": False,
            "rooms": False,
        }

        st.session_state["_session_ready"] = True

    # ── Every rerun — UI-only navigation state (safe to default) ───────────
    if "active_step" not in st.session_state:
        st.session_state["active_step"] = "project_info"
    if "visited_steps" not in st.session_state:
        st.session_state["visited_steps"] = set()
    if "room_panel_mode" not in st.session_state:
        st.session_state["room_panel_mode"] = "list"
    if "room_draft" not in st.session_state:
        st.session_state["room_draft"] = {}
    if "room_edit_id" not in st.session_state:
        st.session_state["room_edit_id"] = None
    if "_last_location" not in st.session_state:
        st.session_state["_last_location"] = ""


# ---------------------------------------------------------------------------
# New-project reset  (deletes sentinel so init re-runs with fresh defaults)
# ---------------------------------------------------------------------------

def action_new_project() -> None:
    """
    Reset to a blank project.  Deletes _session_ready so that the next
    init_session_state() call re-runs the first-run block with fresh defaults.
    Call st.rerun() immediately after this.
    """
    st.session_state.pop("_session_ready", None)

    # Clear project tracking
    st.session_state["project_id"]       = None
    st.session_state["project_file"]     = None
    st.session_state["_saved_snapshot"]  = None
    st.session_state["unsaved_changes"]  = False
    st.session_state["_last_save_msg"]   = ""

    # Clear UI navigation state
    st.session_state["active_step"]      = "project_info"
    st.session_state["visited_steps"]    = set()
    st.session_state["room_panel_mode"]  = "list"
    st.session_state["room_draft"]       = {}
    st.session_state["room_edit_id"]     = None
    st.session_state["rooms"]            = []
    st.session_state["da09_results"]     = []
    st.session_state["_last_location"]   = ""
    st.session_state["_loaded_sections"] = set()
    st.session_state["_edit_mode"]       = {
        "project_info": False,
        "building_defaults": False,
        "design_conditions": False,
        "rooms": False,
    }


# ---------------------------------------------------------------------------
# Section-specific autosave
# ---------------------------------------------------------------------------

_STEP_TO_SECTION: dict[str, str | None] = {
    "project_info":       "project_info",
    "building_defaults":  "building_defaults",
    "design_conditions":  "design_conditions",
    "rooms":              "rooms",
    "heat_loads":         None,
    "da09_results":       None,
    "summary":            None,
    "export":             None,
}


def autosave_section(section: str) -> bool:
    """
    Save only the given section to disk if it has changed since the last save.
    If no file exists yet, creates the full file (with all current sections).
    Returns True if a write occurred.
    """
    if not section_has_changes(section):
        return False

    from project_io import (
        SECTION_KEYS, patch_section, create_full_file, ProjectIOError,
    )

    filepath: Path | None = st.session_state.get("project_file")

    try:
        if filepath is None or not filepath.exists():
            # First save — create a complete file
            full_data = collect_project_data()
            path = create_full_file(full_data)
            st.session_state["project_file"] = path
            if not st.session_state.get("project_id"):
                # create_full_file may have assigned an id — sync it
                import json as _json
                try:
                    saved = _json.loads(path.read_text(encoding="utf-8"))
                    st.session_state["project_id"] = saved.get("project_id")
                except Exception:
                    pass
            update_snapshot()
            return True

        # File exists — patch just the named section
        if section == "rooms":
            section_data = _serialise_rooms()
        else:
            from project_io import DEFAULTS
            # Read what is currently on disk for this section so we can
            # fall back to it (rather than DEFAULTS) if session state has
            # a zero/None for a numeric key — avoids overwriting good data.
            try:
                import json as _json2
                _on_disk = _json2.loads(filepath.read_text(encoding="utf-8"))
                _disk_section = _on_disk.get(section, {})
            except Exception:
                _disk_section = {}

            numeric_keys: set[str] = set(
                SECTION_KEYS.get("building_defaults", [])
                + SECTION_KEYS.get("design_conditions", [])
            )
            section_data = {}
            for k in SECTION_KEYS[section]:
                value = st.session_state.get(k)
                if k in numeric_keys and (value is None or value == 0 or value == 0.0):
                    # Prefer the value already on disk; fall back to DEFAULTS
                    section_data[k] = _disk_section.get(k) or DEFAULTS.get(k)
                else:
                    section_data[k] = value

        patch_section(filepath, section, section_data)
        _update_snapshot_section(section)
        return True

    except ProjectIOError as exc:
        st.warning(f"Auto-save failed ({section}): {exc}")
        return False
    except Exception as exc:
        st.warning(f"Auto-save error ({section}): {exc}")
        return False


def autosave_on_leave(leaving_step: str) -> bool:
    """
    Called when the user navigates away from leaving_step.
    Saves only the section belonging to that step.
    Returns True if a save occurred.
    """
    section = _STEP_TO_SECTION.get(leaving_step)
    if not section:
        return False
    return autosave_section(section)


# ---------------------------------------------------------------------------
# Full autosave (all dirty sections — for explicit Save button)
# ---------------------------------------------------------------------------

def autosave() -> bool:
    """
    Save every section that has changed since the last save.
    Returns True if at least one section was written.
    """
    from project_io import SECTION_KEYS

    filepath: Path | None = st.session_state.get("project_file")

    if filepath is None or not filepath.exists():
        # No file yet — if there are any changes, create the full file at once
        if has_changes():
            from project_io import create_full_file, ProjectIOError
            try:
                full_data = collect_project_data()
                path = create_full_file(full_data)
                st.session_state["project_file"] = path
                update_snapshot()
                return True
            except ProjectIOError as exc:
                st.warning(f"Auto-save failed: {exc}")
                return False
        return False

    # File exists — patch each dirty section individually
    saved_any = False
    for section in SECTION_KEYS:
        if autosave_section(section):
            saved_any = True
    return saved_any


# ---------------------------------------------------------------------------
# Project data assembly (used by Save As and display)
# ---------------------------------------------------------------------------

def collect_project_data() -> dict:
    """
    Assemble the full project dict from current session state (new schema).
    Used by Save As and create_full_file().

    Defensive: numeric gp_* keys that are None or zero in session state are
    replaced with DEFAULTS so the first-save file is always valid.
    """
    from project_io import SECTION_KEYS, SCHEMA_VERSION, DEFAULTS

    numeric_keys: set[str] = set(
        SECTION_KEYS.get("building_defaults", [])
        + SECTION_KEYS.get("design_conditions", [])
    )

    def _safe_get(key: str):
        value = st.session_state.get(key)
        if key in numeric_keys and (value is None or value == 0 or value == 0.0):
            return DEFAULTS.get(key)
        return value

    data: dict = {
        "schema_version": SCHEMA_VERSION,
        "project_id":     st.session_state.get("project_id") or str(_uuid.uuid4()),
        "saved_at":       "",
    }
    for section, keys in SECTION_KEYS.items():
        if section == "rooms":
            data["rooms"] = _serialise_rooms()
        else:
            data[section] = {k: _safe_get(k) for k in keys}
    return data


# ---------------------------------------------------------------------------
# Load project into session state
# ---------------------------------------------------------------------------

def load_project_into_state(project_data: dict, filepath: Path) -> None:
    """
    Write all sections from a loaded (normalised) project dict into session state.
    Calls update_snapshot() so navigation after load produces no spurious saves.
    project_data must be in the new partitioned schema (use load_project() first).
    """
    from project_io import deserialise_room

    for k, v in project_data.get("project_info", {}).items():
        st.session_state[k] = v

    for k, v in project_data.get("building_defaults", {}).items():
        st.session_state[k] = v

    for k, v in project_data.get("design_conditions", {}).items():
        st.session_state[k] = v

    rooms = []
    for r in project_data.get("rooms", []):
        try:
            inputs, results = deserialise_room(r)
            rooms.append({"inputs": inputs, "results": results})
        except Exception:
            pass
    st.session_state["rooms"] = rooms

    st.session_state["project_id"]     = project_data.get("project_id", "")
    st.session_state["project_file"]   = filepath
    st.session_state["active_step"]    = "project_info"
    st.session_state["visited_steps"]  = set()
    st.session_state["_last_location"] = ""

    update_snapshot()

    # Mark all sections loaded so tab activation won't reload over fresh data
    st.session_state["_loaded_sections"] = {
        "project_info", "building_defaults", "design_conditions", "rooms"
    }
    st.session_state["_edit_mode"] = {
        "project_info": False,
        "building_defaults": False,
        "design_conditions": False,
        "rooms": False,
    }
