"""
Validation status component.

Inspects st.session_state['rooms'] and classifies each room as VALID, WARNING,
or INVALID based on engineering rules. Displays a compact status bar above the
main tab strip.
"""

from __future__ import annotations

import streamlit as st


def _classify_room(room: dict) -> tuple[str, list[str]]:
    """
    Classify a single room dict.

    Returns (status, reasons) where status is "error", "warning", or "ok".
    """
    inp = room["inputs"]
    errors: list[str] = []
    warnings: list[str] = []

    # --- INVALID rules ---
    if not inp.area or inp.area <= 0:
        errors.append("Area is 0 or missing")
    if not inp.height or inp.height <= 0:
        errors.append("Height is 0 or missing")
    for face in inp.glazing:
        if face["orientation"] not in (None, "— none —"):
            if face["length"] <= 0 or face["height"] <= 0:
                errors.append(
                    f"Glazing face {face['orientation']}: length or height is 0"
                )
    if inp.activity_type_key == "light_machine_work":
        errors.append(
            "Activity type 'light_machine_work' has no latent heat value in AIRAH source table"
        )

    if errors:
        return "error", errors

    # --- WARNING rules ---
    if inp.n_people > 0 and inp.fresh_air_per_person == 0:
        warnings.append("Occupants present but fresh air per person is 0")
    if inp.diversity_people < 0.5:
        warnings.append(
            f"People diversity ({inp.diversity_people:.0%}) is unusually aggressive (<50%)"
        )
    global_sp = float(st.session_state.get("gp_internal_setpoint", 23.0))
    if inp.room_setpoint_override is not None:
        diff = abs(inp.room_setpoint_override - global_sp)
        if diff > 5.0:
            warnings.append(
                f"Room set-point ({inp.room_setpoint_override}°C) differs from global "
                f"({global_sp}°C) by more than 5°C"
            )
    if inp.glass_type_key is None:
        for face in inp.glazing:
            if face["u_window"] > 7.0:
                warnings.append(
                    f"Glazing U-value ({face['u_window']:.2f} W/m²K) is unusually high — "
                    "likely an error. Consider using the AIRAH glass database."
                )
                break

    if warnings:
        return "warning", warnings

    return "ok", []


def render_validation_status() -> None:
    """
    Render a compact validation status bar above the main tab strip.

    Shows per-room status with specific reasons for any warnings or errors,
    plus a count summary line.
    """
    rooms: list[dict] = st.session_state.get("rooms", [])

    if not rooms:
        return

    n_ok = n_warn = n_err = 0
    room_statuses: list[tuple[str, str, list[str]]] = []  # (name, status, reasons)

    for r in rooms:
        name = r["inputs"].room_name
        status, reasons = _classify_room(r)
        room_statuses.append((name, status, reasons))
        if status == "error":
            n_err += 1
        elif status == "warning":
            n_warn += 1
        else:
            n_ok += 1

    # Summary line
    total = len(rooms)
    summary = (
        f"{total} room{'s' if total != 1 else ''} | "
        f"{n_ok} valid | {n_warn} warning{'s' if n_warn != 1 else ''} | "
        f"{n_err} error{'s' if n_err != 1 else ''}"
    )

    if n_err == 0 and n_warn == 0:
        st.success(f"✓ All rooms valid — {summary}")
        return

    st.markdown(f"**Validation:** {summary}")

    for name, status, reasons in room_statuses:
        if status == "error":
            for reason in reasons:
                st.error(f"**{name}** — {reason}")
        elif status == "warning":
            for reason in reasons:
                st.warning(f"**{name}** — {reason}")
