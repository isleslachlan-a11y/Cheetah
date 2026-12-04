"""
Project Manager step component.

Two sections:
  A) Active Project — save status, Save / Save As / New Project buttons
  B) Saved Projects — list of files in /projects/, with Open and Delete actions
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from components.state_helpers import (
    autosave,
    collect_project_data,
    load_blank_project,
    load_project_into_state,
)
from project_io import (
    ProjectIOError,
    delete_project,
    list_projects,
    load_project,
    save_project,
)


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------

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
            project_data = collect_project_data()
            path = save_project(project_data, custom_name=new_name.strip())
            st.session_state["project_file"]    = path
            st.session_state["unsaved_changes"] = False
            st.toast(f"Saved as {path.name}")
            st.rerun()
        except ProjectIOError as exc:
            st.error(f"Save failed: {exc}")
    if col_cancel.button("Cancel", use_container_width=True):
        st.rerun()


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
    """Reset session state to a fresh blank project."""
    load_blank_project()
    st.session_state["active_step"]     = "project_info"
    st.session_state["visited_steps"]   = set()
    st.session_state["room_panel_mode"] = "list"
    st.session_state["room_draft"]      = {}
    st.session_state["room_edit_id"]    = None
    st.session_state["da09_results"]    = []
    st.session_state["_last_location"]  = ""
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
            # If we deleted the active project, reset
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


# ---------------------------------------------------------------------------
# Public renderer
# ---------------------------------------------------------------------------

def render_project_manager() -> None:
    """Render the Project Manager step."""

    # ================================================================
    # Section A — Active project status
    # ================================================================
    st.subheader("Active Project")

    unsaved     = st.session_state.get("unsaved_changes", False)
    proj_file   = st.session_state.get("project_file")

    if unsaved:
        st.warning("⚠️ Unsaved changes")
    elif proj_file:
        st.success(f"✓ Saved: {proj_file.name}")
    else:
        st.info("New project — not yet saved")

    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("💾 Save Project", use_container_width=True, type="primary"):
            autosave()
            st.toast("Project saved.")
            st.rerun()

    with col2:
        if st.button("💾 Save As…", use_container_width=True):
            _save_as_dialog()

    with col3:
        if st.button("🗑️ New Project", use_container_width=True):
            _new_project_dialog()

    st.divider()

    # ================================================================
    # Section B — Saved projects
    # ================================================================
    st.subheader("Saved Projects")

    projects = list_projects()

    if not projects:
        st.info("No saved projects found in the /projects/ folder.")
        return

    # Build display dataframe
    rows = []
    for p in projects:
        saved_at = p["saved_at"]
        if saved_at:
            try:
                from datetime import datetime, timezone
                dt = datetime.fromisoformat(saved_at.replace("Z", "+00:00"))
                saved_at = dt.astimezone().strftime("%Y-%m-%d %H:%M")
            except Exception:
                pass
        rows.append({
            "Project Name":    p["proj_name"] or "—",
            "Project Number":  p["proj_number"] or "—",
            "Engineer":        p["proj_engineer"] or "—",
            "Location":        p["proj_location"] or "—",
            "Rooms":           p["room_count"],
            "Last Saved":      saved_at or "—",
        })

    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)

    # Row selection
    project_labels = [
        f"{p['proj_number']} — {p['proj_name'] or p['filepath'].stem} ({p['saved_at'][:10] if p['saved_at'] else '?'})"
        for p in projects
    ]
    selected_label = st.selectbox(
        "Select a project",
        options=project_labels,
        label_visibility="collapsed",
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
