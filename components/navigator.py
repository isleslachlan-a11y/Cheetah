"""
Vertical step navigator component.

Renders the left-column navigation panel with clickable step buttons,
group headers, state indicators (active/complete/locked/dirty), and a
compact project summary at the bottom.

Dirty detection: steps whose session-state keys differ from the saved
snapshot show an amber ✏ indicator so engineers can see which sections
have uncommitted changes.
"""

from __future__ import annotations

import streamlit as st

from components.styles import _NAV_GROUP_CSS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_complete(step: dict) -> bool:
    """True when the step has been visited and all required fields are non-empty."""
    visited = st.session_state.get("visited_steps", set())
    if step["key"] not in visited:
        return False
    s = st.session_state
    return all(bool(s.get(k, "")) for k in step.get("required_before_next", []))


def _is_locked(step: dict) -> bool:
    """Results-group steps are locked until at least one room exists."""
    if step["group"] == "Results":
        return len(st.session_state.get("rooms", [])) == 0
    return False


_NAV_STEP_TO_SECTION: dict[str, str] = {
    "project_info":      "project_info",
    "building_defaults": "building_defaults",
    "design_conditions": "design_conditions",
    "rooms":             "rooms",
}


def _load_arriving_section(step_key: str) -> None:
    """Load the arriving step's section from disk if not yet loaded this session."""
    from components.state_helpers import load_section_into_state
    section = _NAV_STEP_TO_SECTION.get(step_key)
    if section is None:
        return
    loaded = st.session_state.get("_loaded_sections", set())
    if section not in loaded:
        load_section_into_state(section)
        loaded = set(loaded)
        loaded.add(section)
        st.session_state["_loaded_sections"] = loaded


def _set_step(key: str, locked: bool) -> None:
    """Callback: load the ARRIVING section from disk (once per session), then navigate."""
    _load_arriving_section(key)
    st.session_state["active_step"] = key
    if not locked:
        visited = st.session_state.get("visited_steps", set())
        visited.add(key)
        st.session_state["visited_steps"] = visited


# ---------------------------------------------------------------------------
# Public renderer
# ---------------------------------------------------------------------------

def render_navigator(steps: list, active_step: str) -> None:
    """
    Render the vertical navigator inside the left column.

    Args:
        steps:       The STEPS registry from app.py.
        active_step: The current active step key.
    """
    from components.state_helpers import tab_has_changes, section_has_changes

    st.markdown(_NAV_GROUP_CSS, unsafe_allow_html=True)

    current_group: str | None = None

    for step in steps:
        # Group header
        if step["group"] != current_group:
            current_group = step["group"]
            st.markdown(
                f'<p class="nav-group-header">{step["group"].upper()}</p>',
                unsafe_allow_html=True,
            )

        is_active  = step["key"] == active_step
        locked     = _is_locked(step)
        complete   = _is_complete(step)
        dirty      = tab_has_changes(step["key"])

        if is_active:
            indicator = "●"
            btn_type  = "primary"
        elif dirty and not locked:
            indicator = "✏"
            btn_type  = "secondary"
        elif complete:
            indicator = "✓"
            btn_type  = "secondary"
        elif locked:
            indicator = "○"
            btn_type  = "secondary"
        else:
            indicator = "○"
            btn_type  = "secondary"

        label = f"{indicator}  {step['number']}. {step['label']}"

        st.button(
            label,
            key=f"nav_{step['key']}",
            type=btn_type,
            use_container_width=True,
            on_click=_set_step,
            args=(step["key"], locked),
            disabled=locked,
            help="🔒 Add at least one room to unlock results." if locked else None,
        )

        # Inline "modified" note beneath the active step when it's dirty
        if is_active and dirty:
            st.markdown(
                '<p style="font-size:0.63rem; color:#E07000; font-weight:400; '
                'margin:0 0 2px 0; padding-left:0.9rem; letter-spacing:0.02em;">'
                '✏ modified</p>',
                unsafe_allow_html=True,
            )

    # ----------------------------------------------------------------
    # Project summary
    # ----------------------------------------------------------------
    st.markdown(
        '<hr style="border:none; border-top:1px solid #E0E0E0; '
        'margin:1rem 0.5rem 0.6rem 0.5rem;"/>',
        unsafe_allow_html=True,
    )

    proj_name     = st.session_state.get("proj_name", "").strip()
    proj_location = st.session_state.get("proj_location", "")
    rooms         = st.session_state.get("rooms", [])
    proj_file     = st.session_state.get("project_file")

    summary_lines = [
        f"📁 {proj_name or 'Untitled Project'}",
        f"📍 {proj_location or 'No location set'}",
        f"🏠 {len(rooms)} room(s)",
    ]

    if rooms:
        total_s = sum(r["results"].room_sensible_heat for r in rooms)
        if total_s > 0:
            summary_lines.append(f"❄ {total_s:.1f} kW sensible")

    if st.session_state.get("unsaved_changes"):
        summary_lines.append('<span style="color:#E07000; font-weight:400;">⚠ Unsaved</span>')
    elif proj_file:
        summary_lines.append(
            f'<span style="color:#28A828; font-weight:400;">✓ {proj_file.name}</span>'
        )

    summary_html = "<br>".join(summary_lines)
    st.markdown(
        f'<div style="font-size:0.71rem; color:#666666; font-weight:300; '
        f'padding: 0 0.75rem 0.85rem 0.9rem; line-height:1.9;">'
        f'{summary_html}</div>',
        unsafe_allow_html=True,
    )
