"""
Cheetah Heat Load Calculator — Streamlit entry point.

Layout: st.columns([1, 4])
  Left  → vertical step navigator (components/navigator.py)
  Right → active step content (routed by render_content)

Project data is persisted to /projects/ as JSON files.
Session state is a mirror of the active project — auto-saved on every
step navigation and on Prev/Next button clicks.
"""

from pathlib import Path

import streamlit as st

from components.state_helpers import (
    has_changes,
    init_session_state,
    get_project_info,
    load_section_into_state,
)
from components.navigator import render_navigator
from components.project_inputs import (
    render_project_info,
    render_building_defaults,
    render_design_conditions,
)
from components.room_input import render_room_panel
from components.results_summary import render_heat_loads, render_summary
from components.da09_results import render_da09_results
from components.styles import inject_global_styles, content_divider

# ---------------------------------------------------------------------------
# Page config — must be first Streamlit call
# ---------------------------------------------------------------------------

_logo_path = Path(__file__).parent / "cheetah_logo.png"

st.set_page_config(
    page_title="Cheetah | Heat Load Calculator",
    page_icon=str(_logo_path) if _logo_path.exists() else "🐆",
    layout="wide",
    initial_sidebar_state="collapsed",
    menu_items={
        "Get Help": None,
        "Report a bug": None,
        "About": "Cheetah Heat Load Calculator",
    },
)

# ---------------------------------------------------------------------------
# Step registry  (project_manager removed — merged into project_info)
# ---------------------------------------------------------------------------

STEPS = [
    {
        "key": "project_info",
        "label": "Project Information",
        "number": 1,
        "group": "Project & Inputs",
        "icon": "📋",
        "required_before_next": ["proj_name", "proj_location"],
    },
    {
        "key": "building_defaults",
        "label": "Building Defaults",
        "number": 2,
        "group": "Project & Inputs",
        "icon": "⚙️",
        "required_before_next": [],
    },
    {
        "key": "design_conditions",
        "label": "Design Conditions",
        "number": 3,
        "group": "Project & Inputs",
        "icon": "🌡️",
        "required_before_next": [],
    },
    {
        "key": "rooms",
        "label": "Rooms",
        "number": 4,
        "group": "Rooms",
        "icon": "🏠",
        "required_before_next": [],
    },
    {
        "key": "heat_loads",
        "label": "Heat Loads",
        "number": 5,
        "group": "Results",
        "icon": "📊",
        "required_before_next": [],
    },
    {
        "key": "da09_results",
        "label": "DA09 Results",
        "number": 6,
        "group": "Results",
        "icon": "❄️",
        "required_before_next": [],
    },
    {
        "key": "summary",
        "label": "Summary",
        "number": 7,
        "group": "Results",
        "icon": "📈",
        "required_before_next": [],
    },
    {
        "key": "export",
        "label": "Export",
        "number": 8,
        "group": "Export",
        "icon": "📥",
        "required_before_next": [],
    },
]

_STEP_KEYS = [s["key"] for s in STEPS]

_STEP_TO_SECTION: dict[str, str] = {
    "project_info":      "project_info",
    "building_defaults": "building_defaults",
    "design_conditions": "design_conditions",
    "rooms":             "rooms",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _init_session_state() -> None:
    """Delegates to the canonical implementation in state_helpers."""
    init_session_state()


def _load_section_for_step(step_key: str) -> None:
    """Load the section for step_key from disk if not yet loaded this session."""
    section = _STEP_TO_SECTION.get(step_key)
    if section is None:
        return
    loaded = st.session_state.get("_loaded_sections", set())
    if section not in loaded:
        load_section_into_state(section)
        loaded = set(loaded)
        loaded.add(section)
        st.session_state["_loaded_sections"] = loaded


def _load_active_section_if_needed() -> None:
    """On each render, load the active step's section from disk if not yet loaded."""
    active = st.session_state.get("active_step", "")
    _load_section_for_step(active)


def _is_locked(step: dict) -> bool:
    """Results-group steps are locked until at least one room exists."""
    if step["group"] == "Results":
        return len(st.session_state.get("rooms", [])) == 0
    return False


def _set_step(key: str) -> None:
    _load_section_for_step(key)
    st.session_state["active_step"] = key
    visited = st.session_state.get("visited_steps", set())
    visited.add(key)
    st.session_state["visited_steps"] = visited


def _render_export() -> None:
    from export.excel_report import build_excel_report
    rooms = st.session_state.get("rooms", [])
    if not rooms:
        st.info("Add rooms in the **Rooms** step first to generate an Excel report.")
        return
    proj_info = get_project_info()
    xlsx_bytes = build_excel_report(rooms, proj_info)
    file_name = (proj_info.get("number") or "project") + "_heat_loads.xlsx"
    st.download_button(
        "📥 Download Excel Report",
        data=xlsx_bytes,
        file_name=file_name,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
    )
    st.caption("Includes Heat Loads sheet and Summary with material assumptions.")


# ---------------------------------------------------------------------------
# Header bar
# ---------------------------------------------------------------------------

def render_header() -> None:
    """Full-width branded header with logo, app name, project name, and save status."""
    # Top breathing room
    st.markdown('<div style="height:0.55rem;"></div>', unsafe_allow_html=True)

    col_logo, col_title, col_status = st.columns([1, 6, 2])

    with col_logo:
        if _logo_path.exists():
            st.markdown('<div style="padding-top:0.1rem;">', unsafe_allow_html=True)
            st.image(str(_logo_path), width=72)
            st.markdown('</div>', unsafe_allow_html=True)
        else:
            st.markdown(
                '<div style="font-size:2rem; padding-left:0.75rem;">🐆</div>',
                unsafe_allow_html=True,
            )

    with col_title:
        st.markdown(
            '<div style="padding-top:0.1rem;">'
            '<h1 style="margin:0; padding:0; font-size:1.5rem; font-weight:300; '
            'letter-spacing:0.10em; color:#0A0A0A; line-height:1.2;">'
            'CHEETAH'
            '<span style="color:#32CD32; margin-left:0.45em; font-size:0.85rem; '
            'font-weight:400; letter-spacing:0.06em;">Heat Load Calculator</span>'
            '</h1>',
            unsafe_allow_html=True,
        )

        proj_name   = st.session_state.get("proj_name", "").strip()
        proj_number = st.session_state.get("proj_number", "").strip()
        if proj_name or proj_number:
            label = " · ".join(filter(None, [proj_number, proj_name]))
            st.markdown(
                f'<p style="margin:0.15rem 0 0 0; padding:0; font-size:0.73rem; '
                f'color:#666666; font-weight:300; letter-spacing:0.01em;">{label}</p>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<p style="margin:0.15rem 0 0 0; padding:0; font-size:0.73rem; '
                'color:#BBBBBB; font-weight:300;">No project loaded</p>'
                '</div>',
                unsafe_allow_html=True,
            )

    with col_status:
        st.markdown('<div style="padding-top:0.35rem;">', unsafe_allow_html=True)
        if st.session_state.get("unsaved_changes"):
            st.markdown(
                '<p style="text-align:right; color:#E07000; '
                'font-size:0.75rem; margin:0; font-weight:400; '
                'letter-spacing:0.02em;">⚠ Unsaved changes</p>',
                unsafe_allow_html=True,
            )
        elif st.session_state.get("project_file"):
            st.markdown(
                '<p style="text-align:right; color:#28A828; '
                'font-size:0.75rem; margin:0; font-weight:400; '
                'letter-spacing:0.02em;">✓ Saved</p>',
                unsafe_allow_html=True,
            )
        st.markdown('</div>', unsafe_allow_html=True)

    # Lime rule beneath header
    st.markdown(
        '<hr style="border:none; border-top:2px solid #32CD32; '
        'margin:0.6rem 0 0 0;"/>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Content router
# ---------------------------------------------------------------------------

def render_content(active_step: str) -> None:
    """Render the right-column content for the active step."""
    current = next((s for s in STEPS if s["key"] == active_step), STEPS[0])

    st.markdown(
        f'<div style="margin-top:0.5rem;">'
        f'<h2 style="font-size:1.2rem; font-weight:300; color:#0A0A0A; '
        f'letter-spacing:0.05em; margin:0; padding:0; line-height:1.3;">'
        f'{current["icon"]}&nbsp; {current["label"]}</h2>'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<hr style="border:none; border-top:1px solid #32CD32; '
        'margin:0.5rem 0 1.1rem 0; opacity:0.7;"/>',
        unsafe_allow_html=True,
    )

    # Locked gate: Results steps require at least one room
    if _is_locked(current):
        st.info("🔒 Add at least one room before viewing results.")

        def _go_to_rooms() -> None:
            st.session_state["active_step"] = "rooms"

        st.button("← Go to Rooms", on_click=_go_to_rooms)
        return

    # Route to step content
    if active_step == "project_info":
        render_project_info()
    elif active_step == "building_defaults":
        render_building_defaults()
    elif active_step == "design_conditions":
        render_design_conditions()
    elif active_step == "rooms":
        render_room_panel()
    elif active_step == "heat_loads":
        render_heat_loads()
    elif active_step == "da09_results":
        render_da09_results()
    elif active_step == "summary":
        render_summary()
    elif active_step == "export":
        _render_export()

    # Prev / Next navigation (hidden when editing a room)
    in_edit = (
        active_step == "rooms"
        and st.session_state.get("room_panel_mode") == "edit"
    )
    if in_edit:
        return

    current_idx = _STEP_KEYS.index(active_step)
    prev_step   = STEPS[current_idx - 1] if current_idx > 0 else None
    next_step   = STEPS[current_idx + 1] if current_idx < len(STEPS) - 1 else None

    st.markdown('<div style="height:0.25rem;"></div>', unsafe_allow_html=True)
    content_divider()
    st.markdown('<div style="height:0.1rem;"></div>', unsafe_allow_html=True)
    prev_col, _, next_col = st.columns([1, 3, 1])

    with prev_col:
        if prev_step:
            if st.button("← Previous", use_container_width=True):
                _set_step(prev_step["key"])
                st.rerun()
        else:
            st.button("← Previous", disabled=True, use_container_width=True)

    with next_col:
        if next_step:
            required   = current.get("required_before_next", [])
            s          = st.session_state
            all_filled = all(bool(s.get(k, "")) for k in required)
            next_label = "Next →" if all_filled else "Next → ⚠️"
            if st.button(next_label, type="primary", use_container_width=True):
                visited = st.session_state.get("visited_steps", set())
                visited.add(active_step)
                st.session_state["visited_steps"] = visited
                _set_step(next_step["key"])
                st.rerun()
        else:
            st.button("Next →", disabled=True, use_container_width=True)


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

_init_session_state()
_load_active_section_if_needed()

# Recompute the dirty flag from the snapshot on every rerun — no widget
# callbacks needed; always accurate.
st.session_state["unsaved_changes"] = has_changes()

inject_global_styles()

# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

render_header()

# ---------------------------------------------------------------------------
# Main layout — navigator left, content right
# ---------------------------------------------------------------------------

active_step = st.session_state.get("active_step", "project_info")

nav_col, content_col = st.columns([1, 4])

with nav_col:
    render_navigator(STEPS, active_step)

with content_col:
    render_content(active_step)
