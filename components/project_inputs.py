"""
Project & Inputs step components.

Three separate render functions — one per navigator step:
  render_project_info()       → Step 1: save/open/new + project fields
  render_building_defaults()  → Step 2: All gp_* building defaults
  render_design_conditions()  → Step 3: Summer / winter / internal conditions
                                         + Recalculate All

Dirty detection is snapshot-based (see state_helpers.has_changes).
No on_change=mark_unsaved callbacks are needed — the snapshot comparison
runs on every rerun via app.py.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from calculations.heat_loads import calc_room_totals
from calculations.psychrometrics import enthalpy_moist_air
from components.state_helpers import (
    action_new_project,
    autosave,
    autosave_section,
    collect_project_data,
    get_global_params,
    get_solar_gains_safe,
    is_edit_mode,
    load_project_into_state,
    update_snapshot,
)
from components.styles import (
    _read_field,
    content_divider,
    render_edit_save_bar,
    section_header,
)
from data.locations import get_design_conditions, get_locations
from project_io import (
    ProjectIOError,
    delete_project,
    list_projects,
    load_project,
    save_project,
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _update_design_conditions() -> None:
    """
    Overwrite gp_summer_* / gp_winter_* keys from location data when the
    location has changed.  Uses _last_location sentinel so manual edits
    survive re-renders.
    """
    location = st.session_state.get("proj_location", "")
    last     = st.session_state.get("_last_location", "")

    if location == last:
        return

    st.session_state["_last_location"] = location

    if not location:
        return

    try:
        cond = get_design_conditions(location)
    except KeyError:
        return

    mapping = {
        "summer_db":             "gp_summer_db",
        "summer_wb":             "gp_summer_wb",
        "summer_enthalpy":       "gp_summer_enthalpy",
        "summer_humidity_ratio": "gp_summer_hr",
        "winter_db":             "gp_winter_db",
        "winter_enthalpy":       "gp_winter_enthalpy",
        "winter_humidity_ratio": "gp_winter_hr",
    }
    for json_key, ss_key in mapping.items():
        value = cond.get(json_key)
        if value is not None:
            st.session_state[ss_key] = float(value)


def _recalculate_all() -> None:
    """Re-run calc_room_totals() for every stored room with current global params."""
    params = get_global_params()
    solar  = get_solar_gains_safe(st.session_state.get("proj_location", ""))
    updated = []
    for r in st.session_state.get("rooms", []):
        try:
            results = calc_room_totals(r["inputs"], params, solar)
            updated.append({"inputs": r["inputs"], "results": results})
        except Exception:
            updated.append(r)
    st.session_state["rooms"] = updated


# ---------------------------------------------------------------------------
# Per-tab save callbacks (called by render_edit_save_bar on_save)
# ---------------------------------------------------------------------------

def _save_project_info() -> None:
    saved = autosave_section("project_info")
    st.toast("Project information saved." if saved else "No changes to save.")


def _save_building_defaults() -> None:
    saved = autosave_section("building_defaults")
    st.toast("Building defaults saved." if saved else "No changes to save.")


def _save_design_conditions() -> None:
    saved = autosave_section("design_conditions")
    st.toast("Design conditions saved." if saved else "No changes to save.")


# ---------------------------------------------------------------------------
# Project management dialogs (embedded in Step 1)
# ---------------------------------------------------------------------------

@st.dialog("Confirm New Project")
def _new_project_dialog() -> None:
    unsaved = st.session_state.get("unsaved_changes", False)
    if unsaved:
        st.warning("You have unsaved changes. Starting a new project will discard them.")
    else:
        st.info("This will clear all project data and start fresh.")
    col_ok, col_cancel = st.columns(2)
    if col_ok.button("Start New Project", type="primary", use_container_width=True):
        _do_new_project()
    if col_cancel.button("Cancel", use_container_width=True):
        st.rerun()


def _do_new_project() -> None:
    """Reset session state to a fresh blank project using the sentinel pattern."""
    action_new_project()   # deletes _session_ready; init re-runs on next rerun
    st.rerun()


def _open_new_project() -> None:
    _new_project_dialog()


@st.dialog("Save Project As")
def _save_as_dialog() -> None:
    current_file: Path | None = st.session_state.get("project_file")
    default_name = current_file.stem if current_file else "untitled"
    new_name = st.text_input("File name (without .json)", value=default_name)
    col_ok, col_cancel = st.columns(2)
    if col_ok.button("Save", type="primary", use_container_width=True):
        if not new_name.strip():
            st.error("Enter a file name.")
            return
        try:
            from project_io import create_full_file
            project_data = collect_project_data()
            project_data["project_id"] = (
                st.session_state.get("project_id") or project_data["project_id"]
            )
            path = save_project(project_data, custom_name=new_name.strip())
            st.session_state["project_file"] = path
            update_snapshot()
            st.toast(f"Saved as {path.name}")
            st.rerun()
        except ProjectIOError as exc:
            st.error(f"Save failed: {exc}")
    if col_cancel.button("Cancel", use_container_width=True):
        st.rerun()


@st.dialog("Open Project")
def _open_with_unsaved_dialog(filepath: Path) -> None:
    st.warning("You have unsaved changes. What would you like to do?")
    col_s, col_o, col_c = st.columns(3)
    if col_s.button("Save & Open", type="primary", use_container_width=True):
        autosave()
        _do_open_project(filepath)
    if col_o.button("Open Without Saving", use_container_width=True):
        _do_open_project(filepath)
    if col_c.button("Cancel", use_container_width=True):
        st.rerun()


@st.dialog("Delete Project")
def _delete_dialog(summary: dict) -> None:
    name = summary.get("proj_name") or summary["filepath"].stem
    st.warning(f"Delete **{name}**? This cannot be undone.")
    col_ok, col_cancel = st.columns(2)
    if col_ok.button("Yes, delete", type="primary", use_container_width=True):
        try:
            filepath: Path = summary["filepath"]
            delete_project(filepath)
            if st.session_state.get("project_file") == filepath:
                _do_new_project()
            else:
                st.rerun()
        except ProjectIOError as exc:
            st.error(f"Delete failed: {exc}")
    if col_cancel.button("Cancel", use_container_width=True):
        st.rerun()


def _do_open_project(filepath: Path) -> None:
    try:
        data = load_project(filepath)
        load_project_into_state(data, filepath)
        st.rerun()
    except ProjectIOError as exc:
        st.error(f"Failed to open project: {exc}")


def _do_save() -> None:
    """Explicit Save button callback — saves all dirty sections."""
    saved = autosave()
    st.toast("Project saved." if saved else "No changes to save.")


def _render_active_project_bar() -> None:
    """Styled status bar showing current file, save/new/open actions."""
    proj_file = st.session_state.get("project_file")
    unsaved   = st.session_state.get("unsaved_changes", False)

    if proj_file:
        saved_at_raw = ""
        try:
            import json
            raw = proj_file.read_text(encoding="utf-8")
            saved_at_raw = json.loads(raw).get("saved_at", "") or ""
            if saved_at_raw:
                dt = datetime.fromisoformat(saved_at_raw.replace("Z", "+00:00"))
                saved_at_raw = dt.astimezone().strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
        status_text = f"Active file: <strong>{proj_file.name}</strong>"
        if saved_at_raw:
            status_text += f"  ·  Last saved: {saved_at_raw}"
    else:
        status_text = "New project — not yet saved"

    bar_color = "#FF6B00" if unsaved else "#32CD32"
    st.markdown(
        f'<div style="background:#F8F8F8; border-left:3px solid {bar_color}; '
        f'padding:0.6rem 1rem; margin-bottom:1rem; font-size:0.85rem;">'
        f'{status_text}</div>',
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns([1, 1, 3])
    with col1:
        st.button("💾 Save", on_click=_do_save, use_container_width=True)
    with col2:
        st.button("🗑️ New", on_click=_open_new_project, use_container_width=True)
    with col3:
        if st.button("💾 Save As…", use_container_width=True):
            _save_as_dialog()

    content_divider()

    with st.expander("📂 Open Saved Project", expanded=False):
        _render_saved_projects_list()

    content_divider()


def _render_saved_projects_list() -> None:
    """Render the saved projects table and open/delete actions."""
    projects = list_projects()

    if not projects:
        st.info("No saved projects found in the /projects/ folder.")
        return

    rows = []
    for p in projects:
        saved_at = p["saved_at"]
        if saved_at:
            try:
                dt = datetime.fromisoformat(saved_at.replace("Z", "+00:00"))
                saved_at = dt.astimezone().strftime("%Y-%m-%d %H:%M")
            except Exception:
                pass
        rows.append({
            "Project Name":   p["proj_name"] or "—",
            "Project Number": p["proj_number"] or "—",
            "Engineer":       p["proj_engineer"] or "—",
            "Location":       p["proj_location"] or "—",
            "Rooms":          p["room_count"],
            "Last Saved":     saved_at or "—",
        })

    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)

    project_labels = [
        f"{p['proj_number']} — {p['proj_name'] or p['filepath'].stem} "
        f"({p['saved_at'][:10] if p['saved_at'] else '?'})"
        for p in projects
    ]
    selected_label = st.selectbox(
        "Select a project",
        options=project_labels,
        label_visibility="collapsed",
        key="_pm_selected_project",
    )
    selected_idx = project_labels.index(selected_label)
    selected = projects[selected_idx]

    col_open, col_del = st.columns(2)
    with col_open:
        if st.button("📂 Open Selected", use_container_width=True, type="primary"):
            if st.session_state.get("unsaved_changes"):
                _open_with_unsaved_dialog(selected["filepath"])
            else:
                _do_open_project(selected["filepath"])
    with col_del:
        if st.button("🗑️ Delete Selected", use_container_width=True):
            _delete_dialog(selected)


# ---------------------------------------------------------------------------
# Step 1 — Project Information
# ---------------------------------------------------------------------------

def render_project_info() -> None:
    """Render Step 1: active project bar + project name, number, engineer, location."""

    _render_active_project_bar()
    render_edit_save_bar("project_info", _save_project_info)

    s = st.session_state
    if is_edit_mode("project_info"):
        _update_design_conditions()

        st.text_input(
            "Project Name *",
            key="proj_name",
            placeholder="e.g. 123 Smith Street Office",
        )
        st.text_input(
            "Project Number",
            key="proj_number",
            placeholder="e.g. P2024-042",
        )
        st.text_input(
            "Engineer",
            key="proj_engineer",
            placeholder="Name or initials",
        )

        locations = get_locations()
        if not locations:
            st.error("Location data failed to load. Check data/solar_gains.json.")
            return

        if s.get("proj_location", "") not in locations:
            st.session_state["proj_location"] = locations[0]

        st.selectbox(
            "Location *",
            options=locations,
            key="proj_location",
            on_change=_update_design_conditions,
            help="Selecting a location auto-populates summer/winter design conditions.",
        )

        name_ok     = bool(s.get("proj_name", "").strip())
        location_ok = bool(s.get("proj_location", ""))
        if name_ok and location_ok:
            st.success("✓ Project information complete")
        elif not name_ok:
            st.info("Enter a project name to continue.")
        else:
            st.info("Select a location to continue.")
    else:
        _read_field("Project Name",   s.get("proj_name",     ""))
        _read_field("Project Number", s.get("proj_number",   ""))
        _read_field("Engineer",       s.get("proj_engineer", ""))
        _read_field("Location",       s.get("proj_location", ""))


# ---------------------------------------------------------------------------
# Step 2 — Building Defaults
# ---------------------------------------------------------------------------

def render_building_defaults() -> None:
    """Render Step 2: global building default parameters."""

    render_edit_save_bar("building_defaults", _save_building_defaults)
    st.caption("Applied to all rooms unless overridden at room level.")

    s = st.session_state

    if is_edit_mode("building_defaults"):
        col_a, col_b = st.columns(2)

        with col_a:
            section_header("People & Ventilation")
            st.number_input(
                "Fresh air per person (L/s)",
                min_value=0.0, max_value=50.0, step=0.5,
                key="gp_fresh_air_per_person",
                help="Default: 10.0 L/s per person",
            )
            st.number_input(
                "Infiltration rate (ACH)",
                min_value=0.0, max_value=5.0, step=0.1,
                key="gp_infiltration_ach",
                help="Default: 0.5 ACH",
            )
            st.number_input(
                "Occupant sensible (W/person)",
                min_value=0.0, max_value=500.0, step=5.0,
                key="gp_occupant_sensible",
                help="Default: 75 W/person",
            )
            st.number_input(
                "Occupant latent (W/person)",
                min_value=0.0, max_value=500.0, step=5.0,
                key="gp_occupant_latent",
                help="Default: 55 W/person",
            )
            st.number_input(
                "Equipment (W/person)",
                min_value=0.0, max_value=1000.0, step=10.0,
                key="gp_equipment_w_person",
                help="Default: 120 W/person",
            )
            st.number_input(
                "Lighting (W/m²)",
                min_value=0.0, max_value=100.0, step=1.0,
                key="gp_lighting_w_m2",
                help="Default: 10 W/m²",
            )

        with col_b:
            section_header("Fabric & Thermal")
            st.number_input(
                "Wall U-value (W/m²·K)",
                min_value=0.0, max_value=10.0, step=0.01,
                key="gp_u_wall",
                help="Default: 0.8 W/m²·K",
            )
            st.number_input(
                "Window U-value (W/m²·K)",
                min_value=0.0, max_value=10.0, step=0.01,
                key="gp_u_window",
                help="Default: 6.0 W/m²·K",
            )
            st.number_input(
                "Roof U-value (W/m²·K)",
                min_value=0.0, max_value=10.0, step=0.01,
                key="gp_u_roof",
                help="Default: 0.5 W/m²·K",
            )
            st.number_input(
                "SHGC",
                min_value=0.0, max_value=1.0, step=0.01,
                key="gp_shgc",
                help="Default: 0.6",
            )
            st.number_input(
                "Warm-up factor (0–1)",
                min_value=0.0, max_value=1.0, step=0.01,
                key="gp_warmup_factor",
                help="Default: 0.10 (10%). Applied to conduction gains.",
            )
            st.number_input(
                "Bypass factor",
                min_value=0.01, max_value=0.5, step=0.01,
                key="gp_bypass_factor",
                help="Default: 0.15",
            )
            st.number_input(
                "Off-coil temperature (°C)",
                min_value=5.0, max_value=20.0, step=0.5,
                key="gp_off_coil_temp",
                help="Default: 12.0 °C",
            )
    else:
        col_a, col_b = st.columns(2)
        with col_a:
            section_header("People & Ventilation")
            _read_field("Fresh air per person", s.get("gp_fresh_air_per_person"), "L/s")
            _read_field("Infiltration rate",    s.get("gp_infiltration_ach"),     "ACH")
            _read_field("Occupant sensible",    s.get("gp_occupant_sensible"),    "W/person")
            _read_field("Occupant latent",      s.get("gp_occupant_latent"),      "W/person")
            _read_field("Equipment",            s.get("gp_equipment_w_person"),   "W/person")
            _read_field("Lighting",             s.get("gp_lighting_w_m2"),        "W/m²")
        with col_b:
            section_header("Fabric & Thermal")
            _read_field("Wall U-value",         s.get("gp_u_wall"),        "W/m²·K")
            _read_field("Window U-value",       s.get("gp_u_window"),      "W/m²·K")
            _read_field("Roof U-value",         s.get("gp_u_roof"),        "W/m²·K")
            _read_field("SHGC",                 s.get("gp_shgc"))
            _read_field("Warm-up factor",       s.get("gp_warmup_factor"))
            _read_field("Bypass factor",        s.get("gp_bypass_factor"))
            _read_field("Off-coil temperature", s.get("gp_off_coil_temp"), "°C")

    content_divider()
    fa  = s.get("gp_fresh_air_per_person", 10.0)
    ach = s.get("gp_infiltration_ach", 0.5)
    lt  = s.get("gp_lighting_w_m2", 10.0)
    st.info(
        f"Using **{fa:.0f} L/s/person** fresh air · "
        f"**{ach:.2f} ACH** infiltration · "
        f"**{lt:.0f} W/m²** lighting"
    )


# ---------------------------------------------------------------------------
# Step 3 — Design Conditions
# ---------------------------------------------------------------------------

def render_design_conditions() -> None:
    """Render Step 3: summer / winter / internal design conditions."""

    render_edit_save_bar("design_conditions", _save_design_conditions)
    st.caption("Auto-populated from location. All values are editable.")

    s = st.session_state

    if is_edit_mode("design_conditions"):
        col_left, col_right = st.columns(2)

        with col_left:
            section_header("Summer Design Conditions")
            st.number_input(
                "Summer DB (°C)",
                min_value=20.0, max_value=50.0, step=0.5,
                key="gp_summer_db",
                help="Default: 32.0 °C",
            )
            st.number_input(
                "Summer WB (°C)",
                min_value=15.0, max_value=35.0, step=0.5,
                key="gp_summer_wb",
                help="Default: 25.5 °C",
            )
            st.number_input(
                "Summer humidity ratio (kg/kg)",
                min_value=0.0, max_value=0.04, step=0.0001,
                key="gp_summer_hr",
                help="Default: 0.01794 kg/kg",
            )
            st.number_input(
                "Summer enthalpy (kJ/kg)",
                min_value=30.0, max_value=130.0, step=0.1,
                key="gp_summer_enthalpy",
                help="Default: 78.088 kJ/kg",
            )

            try:
                db  = float(s.get("gp_summer_db", 32.0))
                hr  = float(s.get("gp_summer_hr", 0.01794))
                ent = float(s.get("gp_summer_enthalpy", 78.088))
                computed = enthalpy_moist_air(db, hr)
                st.metric("Computed enthalpy (kJ/kg)", f"{computed:.2f}")
                if abs(computed - ent) > 1.0:
                    st.warning(
                        f"⚠️ Entered enthalpy {ent:.3f} kJ/kg differs from computed "
                        f"value {computed:.2f} kJ/kg. Check summer design conditions."
                    )
            except Exception:
                pass

        with col_right:
            section_header("Winter Design Conditions")
            st.number_input(
                "Winter DB (°C)",
                min_value=-10.0, max_value=20.0, step=0.5,
                key="gp_winter_db",
                help="Default: 7.0 °C",
            )
            st.number_input(
                "Winter enthalpy (kJ/kg)",
                min_value=0.0, max_value=50.0, step=0.1,
                key="gp_winter_enthalpy",
                help="Default: 14.83 kJ/kg",
            )
            st.number_input(
                "Winter humidity ratio (kg/kg)",
                min_value=0.0, max_value=0.02, step=0.0001,
                key="gp_winter_hr",
                help="Default: 0.00309 kg/kg",
            )

            content_divider()
            section_header("Internal Conditions")
            st.number_input(
                "Internal set-point (°C)",
                min_value=15.0, max_value=30.0, step=0.5,
                key="gp_internal_setpoint",
                help="Default: 23.0 °C",
            )
            st.number_input(
                "Internal humidity ratio (kg/kg)",
                min_value=0.0, max_value=0.03, step=0.0001,
                key="gp_internal_hr",
                help="Default: 0.0087 kg/kg",
            )
            st.number_input(
                "Internal design RH (%)",
                min_value=20.0, max_value=80.0, step=1.0,
                key="gp_internal_rh",
                help="Default: 50 %",
            )
    else:
        col_left, col_right = st.columns(2)
        with col_left:
            section_header("Summer Design Conditions")
            _read_field("Summer DB",               s.get("gp_summer_db"),       "°C")
            _read_field("Summer WB",               s.get("gp_summer_wb"),       "°C")
            _read_field("Summer humidity ratio",   s.get("gp_summer_hr"),       "kg/kg")
            _read_field("Summer enthalpy",         s.get("gp_summer_enthalpy"), "kJ/kg")
        with col_right:
            section_header("Winter Design Conditions")
            _read_field("Winter DB",               s.get("gp_winter_db"),       "°C")
            _read_field("Winter enthalpy",         s.get("gp_winter_enthalpy"), "kJ/kg")
            _read_field("Winter humidity ratio",   s.get("gp_winter_hr"),       "kg/kg")
            content_divider()
            section_header("Internal Conditions")
            _read_field("Internal set-point",      s.get("gp_internal_setpoint"), "°C")
            _read_field("Internal humidity ratio", s.get("gp_internal_hr"),        "kg/kg")
            _read_field("Internal design RH",      s.get("gp_internal_rh"),        "%")

    content_divider()
    col_rc, col_np = st.columns(2)
    with col_rc:
        st.button(
            "🔄 Recalculate All",
            on_click=_recalculate_all,
            use_container_width=True,
            type="primary",
            help="Re-run all room calculations with the current global parameters.",
        )
    with col_np:
        st.button(
            "🗑️ New Project",
            on_click=_open_new_project,
            use_container_width=True,
            help="Clear all rooms and reset to defaults.",
        )
