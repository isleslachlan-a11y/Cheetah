"""
Rooms tab component — reactive, form-free room management.

Two modes controlled by st.session_state["room_panel_mode"]:
  "list"  — room summary table + Add Room button
  "edit"  — live room entry/edit panel (no st.form)

All widget state is stored in rd_* session state keys. The live preview
recomputes calc_room_totals() on every rerun from those keys, so every
widget interaction immediately updates the Total Load Preview Bar.
"""

from __future__ import annotations

import uuid

import streamlit as st

from calculations.heat_loads import (
    GlazingFace,
    RoomInputs,
    WallSpec,
    calc_room_totals,
    calc_glazing_area,
    calc_solar_gain,
    calc_glazing_heat_loss,
    calc_wall_area,
    calc_wall_heat_gain,
    calc_wall_heat_loss,
    calc_roof_heat_gain,
    calc_roof_heat_loss,
    calc_infiltration,
    calc_occupant_gains,
    calc_equipment_gain,
    calc_lighting_gain,
)
from components.state_helpers import get_global_params, get_solar_gains_safe
from data.reference_data import (
    get_activity_types,
    get_activity_type,
    get_glass_types,
    get_wall_types,
    get_roof_types,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ORIENTATIONS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
_NO_ORIENTATION = "None"
_MANUAL = "Manual entry"

_WALL_CAT_LABELS = {
    "masonry":       "Masonry",
    "frame":         "Frame",
    "sandwich_panel":"Sandwich Panel",
    "partition":     "Partition",
}
_ROOF_CAT_LABELS = {
    "conditioned_floor_room_below": "Conditioned Floor – Room Below",
    "conditioned_floor_ventilated": "Conditioned Floor – Ventilated",
    "flat_roof":    "Flat Roof",
    "pitched_roof": "Pitched Roof",
}


# ---------------------------------------------------------------------------
# Lookup helpers
# ---------------------------------------------------------------------------

def _activity_options() -> tuple[list[str], list[str]]:
    """Returns (keys, labels) for all activity types."""
    at = get_activity_types()
    return list(at.keys()), [v["label"] for v in at.values()]


def _activity_label_from_key(key: str) -> str:
    if key == "custom":
        keys, labels = _activity_options()
        return labels[0]
    try:
        return get_activity_type(key)["label"]
    except ValueError:
        return _activity_options()[1][0]


def _activity_key_from_label(label: str) -> str:
    keys, labels = _activity_options()
    if label in labels:
        return keys[labels.index(label)]
    return "moderately_active_office"


def _glass_options() -> list[str]:
    return [_MANUAL] + [v["label"] for v in get_glass_types().values()]


def _glass_key_from_label(label: str) -> str | None:
    if label == _MANUAL:
        return None
    for k, v in get_glass_types().items():
        if v["label"] == label:
            return k
    return None


def _glass_label_from_key(key: str | None) -> str:
    if key is None:
        return _MANUAL
    data = get_glass_types()
    return data[key]["label"] if key in data else _MANUAL


def _wall_options() -> list[str]:
    opts = [_MANUAL]
    for cat, cat_label in _WALL_CAT_LABELS.items():
        for v in get_wall_types().values():
            if v["category"] == cat:
                opts.append(f"{cat_label} – {v['label']}")
    return opts


def _wall_key_from_option(option: str) -> str | None:
    if option == _MANUAL:
        return None
    for k, v in get_wall_types().items():
        cat_label = _WALL_CAT_LABELS.get(v["category"], v["category"])
        if option == f"{cat_label} – {v['label']}":
            return k
    return None


def _wall_option_from_key(key: str | None) -> str:
    if key is None:
        return _MANUAL
    data = get_wall_types()
    if key not in data:
        return _MANUAL
    v = data[key]
    return f"{_WALL_CAT_LABELS.get(v['category'], v['category'])} – {v['label']}"


def _roof_options() -> list[str]:
    opts = [_MANUAL]
    for cat, cat_label in _ROOF_CAT_LABELS.items():
        for v in get_roof_types().values():
            if v["category"] == cat:
                opts.append(f"{cat_label} – {v['label']}")
    return opts


def _roof_key_from_option(option: str) -> str | None:
    if option == _MANUAL:
        return None
    for k, v in get_roof_types().items():
        cat_label = _ROOF_CAT_LABELS.get(v["category"], v["category"])
        if option == f"{cat_label} – {v['label']}":
            return k
    return None


def _roof_option_from_key(key: str | None) -> str:
    if key is None:
        return _MANUAL
    data = get_roof_types()
    if key not in data:
        return _MANUAL
    v = data[key]
    return f"{_ROOF_CAT_LABELS.get(v['category'], v['category'])} – {v['label']}"


# ---------------------------------------------------------------------------
# Draft initialisation
# ---------------------------------------------------------------------------

def _build_default_draft() -> dict:
    """Create a room_draft dict for a brand-new room using current global defaults."""
    s = st.session_state
    _, labels = _activity_options()
    # Default to "moderately_active_office"
    act_label = _activity_label_from_key("moderately_active_office")
    return {
        "room_id":    str(uuid.uuid4()),
        "room_name":  "",
        "zone":       "",
        "length":     0.0,
        "width":      0.0,
        "area":       0.0,
        "height":     3.0,
        "n_people":   0,
        "fresh_air":  float(s.get("gp_fresh_air_per_person", 10.0)),
        # Activity
        "activity_label":  act_label,
        "occ_override":    False,
        "occ_sensible":    float(s.get("gp_occupant_sensible", 75.0)),
        "occ_latent":      float(s.get("gp_occupant_latent", 55.0)),
        # Glazing
        "orientation":     _NO_ORIENTATION,
        "glazing_length":  0.0,
        "glazing_height":  0.0,
        "glass_sel":       _MANUAL,
        "u_window":        float(s.get("gp_u_window", 6.0)),
        "shgc":            float(s.get("gp_shgc", 0.6)),
        # Wall
        "wall_length":  0.0,
        "wall_height":  3.0,
        "wall_sel":     _MANUAL,
        "u_wall":       float(s.get("gp_u_wall", 0.8)),
        # Roof
        "roof_area":   0.0,
        "roof_sel":    _MANUAL,
        "u_roof_down": float(s.get("gp_u_roof", 0.5)),
        "u_roof_up":   float(s.get("gp_u_roof", 0.5)),
        # Other
        "ach":        float(s.get("gp_infiltration_ach", 0.5)),
        "equipment":  float(s.get("gp_equipment_w_person", 120.0)),
        "lighting":   float(s.get("gp_lighting_w_m2", 10.0)),
        # Diversity
        "div_people":    1.0,
        "div_lighting":  1.0,
        "div_equipment": 1.0,
        # Per-room design conditions
        "sp_override":   False,
        "sp_val":        float(s.get("gp_internal_setpoint", 23.0)),
        "rh_val":        float(s.get("gp_internal_rh", 50.0)),
    }


def _room_inputs_to_draft(room_id: str, inp: RoomInputs) -> dict:
    """Convert an existing RoomInputs dataclass to a room_draft dict."""
    s = st.session_state
    # Activity
    act_key = inp.activity_type_key
    occ_override = (act_key == "custom")
    act_label = _activity_label_from_key(act_key) if not occ_override else _activity_label_from_key("moderately_active_office")

    # Glazing (take first face)
    if inp.glazing:
        face = inp.glazing[0]
        orientation = face["orientation"]
        glazing_length = face["length"]
        glazing_height = face["height"]
        u_window = face["u_window"]
        shgc = face["shgc"]
    else:
        orientation = _NO_ORIENTATION
        glazing_length = 0.0
        glazing_height = 0.0
        u_window = float(s.get("gp_u_window", 6.0))
        shgc = float(s.get("gp_shgc", 0.6))

    # Wall (take first)
    if inp.walls:
        wall = inp.walls[0]
        wall_length = wall["length"]
        wall_height = wall["height"]
        u_wall = wall["u_wall"]
    else:
        wall_length = 0.0
        wall_height = inp.height
        u_wall = float(s.get("gp_u_wall", 0.8))

    return {
        "room_id":   room_id,
        "room_name": inp.room_name,
        "zone":      inp.zone,
        "length":    inp.length,
        "width":     inp.width,
        "area":      inp.area,
        "height":    inp.height,
        "n_people":  inp.n_people,
        "fresh_air": inp.fresh_air_per_person,
        # Activity
        "activity_label": act_label,
        "occ_override":   occ_override,
        "occ_sensible":   inp.occupant_sensible_w,
        "occ_latent":     inp.occupant_latent_w,
        # Glazing
        "orientation":    orientation,
        "glazing_length": glazing_length,
        "glazing_height": glazing_height,
        "glass_sel":      _glass_label_from_key(inp.glass_type_key),
        "u_window":       u_window,
        "shgc":           shgc,
        # Wall
        "wall_length": wall_length,
        "wall_height": wall_height,
        "wall_sel":    _wall_option_from_key(inp.wall_type_key),
        "u_wall":      u_wall,
        # Roof
        "roof_area":   inp.roof_area,
        "roof_sel":    _roof_option_from_key(inp.roof_type_key),
        "u_roof_down": inp.u_roof_down,
        "u_roof_up":   inp.u_roof_up,
        # Other
        "ach":       inp.ach,
        "equipment": inp.equipment_w_per_person,
        "lighting":  inp.lighting_w_m2,
        # Diversity
        "div_people":    inp.diversity_people,
        "div_lighting":  inp.diversity_lighting,
        "div_equipment": inp.diversity_equipment,
        # Per-room conditions
        "sp_override": inp.room_setpoint_override is not None,
        "sp_val":      inp.room_setpoint_override or float(s.get("gp_internal_setpoint", 23.0)),
        "rh_val":      inp.room_rh_override or float(s.get("gp_internal_rh", 50.0)),
    }


def _init_rd_keys(draft: dict) -> None:
    """Write all rd_* session state keys from a draft dict."""
    for k, v in draft.items():
        st.session_state[f"rd_{k}"] = v


# ---------------------------------------------------------------------------
# Build RoomInputs from current rd_* keys
# ---------------------------------------------------------------------------

def _draft_to_room_inputs() -> RoomInputs | None:
    """Read rd_* session state keys and return a RoomInputs. Returns None if incomplete."""
    s = st.session_state

    room_name = (s.get("rd_room_name") or "").strip()
    area = float(s.get("rd_area") or 0.0)
    if not room_name or area <= 0:
        return None

    # Activity
    occ_override = bool(s.get("rd_occ_override", False))
    if occ_override:
        activity_type_key = "custom"
        occ_s = float(s.get("rd_occ_sensible") or 75.0)
        occ_l = float(s.get("rd_occ_latent") or 55.0)
    else:
        act_label = s.get("rd_activity_label", "")
        activity_type_key = _activity_key_from_label(act_label)
        act_data = get_activity_types().get(activity_type_key, {})
        occ_s = float(act_data.get("sensible_w", 75.0))
        occ_l = float(act_data.get("latent_w", 55.0))

    # Glass
    glass_sel = s.get("rd_glass_sel", _MANUAL)
    glass_key = _glass_key_from_label(glass_sel)
    if glass_key:
        gd = get_glass_types()[glass_key]
        u_window = gd["u_value_summer"]
    else:
        u_window = float(s.get("rd_u_window") or 6.0)

    # Glazing face
    orientation = s.get("rd_orientation", _NO_ORIENTATION)
    if orientation and orientation != _NO_ORIENTATION:
        gl = float(s.get("rd_glazing_length") or 0.0)
        gh = float(s.get("rd_glazing_height") or 0.0)
        shgc = float(s.get("rd_shgc") or 0.6)
        glazing = (
            [GlazingFace(orientation=orientation, length=gl, height=gh,
                         u_window=u_window, shgc=shgc)]
            if gl > 0 and gh > 0 else []
        )
    else:
        glazing = []

    # Wall
    wall_sel = s.get("rd_wall_sel", _MANUAL)
    wall_key = _wall_key_from_option(wall_sel)
    if wall_key:
        u_wall = get_wall_types()[wall_key]["u_value"]
    else:
        u_wall = float(s.get("rd_u_wall") or 0.8)

    wall_length = float(s.get("rd_wall_length") or 0.0)
    wall_height = float(s.get("rd_wall_height") or 3.0)
    walls = (
        [WallSpec(length=wall_length, height=wall_height, u_wall=u_wall)]
        if wall_length > 0 else []
    )

    # Roof
    roof_sel = s.get("rd_roof_sel", _MANUAL)
    roof_key = _roof_key_from_option(roof_sel)
    if roof_key:
        rd = get_roof_types()[roof_key]
        u_roof_down = rd["u_value_up"]
        u_roof_up = rd["u_value_down"]
    else:
        u_roof_down = float(s.get("rd_u_roof_down") or 0.5)
        u_roof_up = float(s.get("rd_u_roof_up") or 0.5)

    # Per-room setpoint
    sp_override = bool(s.get("rd_sp_override", False))
    room_setpoint_override = float(s.get("rd_sp_val") or 23.0) if sp_override else None
    room_rh_override = float(s.get("rd_rh_val") or 50.0) if sp_override else None

    return RoomInputs(
        room_id=s.get("rd_room_id") or str(uuid.uuid4()),
        room_name=room_name,
        zone=(s.get("rd_zone") or "").strip(),
        length=float(s.get("rd_length") or 0.0),
        width=float(s.get("rd_width") or 0.0),
        area=area,
        height=float(s.get("rd_height") or 3.0),
        n_people=float(s.get("rd_n_people") or 0),
        fresh_air_per_person=float(s.get("rd_fresh_air") or 10.0),
        occupant_sensible_w=occ_s,
        occupant_latent_w=occ_l,
        glazing=glazing,
        walls=walls,
        roof_area=float(s.get("rd_roof_area") or 0.0),
        u_roof_down=u_roof_down,
        u_roof_up=u_roof_up,
        ach=float(s.get("rd_ach") or 0.5),
        equipment_w_per_person=float(s.get("rd_equipment") or 120.0),
        lighting_w_m2=float(s.get("rd_lighting") or 10.0),
        activity_type_key=activity_type_key,
        room_setpoint_override=room_setpoint_override,
        room_rh_override=room_rh_override,
        glass_type_key=glass_key,
        wall_type_key=wall_key,
        roof_type_key=roof_key,
        diversity_people=float(s.get("rd_div_people") or 1.0),
        diversity_lighting=float(s.get("rd_div_lighting") or 1.0),
        diversity_equipment=float(s.get("rd_div_equipment") or 1.0),
    )


# ---------------------------------------------------------------------------
# Mode transitions
# ---------------------------------------------------------------------------

def _enter_add_mode() -> None:
    draft = _build_default_draft()
    _init_rd_keys(draft)
    st.session_state["room_panel_mode"] = "edit"
    st.session_state["room_edit_id"] = None
    st.session_state["_save_error"] = None


def _enter_edit_mode(room_id: str) -> None:
    rooms = st.session_state.get("rooms", [])
    for r in rooms:
        if r["inputs"].room_id == room_id:
            draft = _room_inputs_to_draft(room_id, r["inputs"])
            _init_rd_keys(draft)
            break
    st.session_state["room_panel_mode"] = "edit"
    st.session_state["room_edit_id"] = room_id
    st.session_state["_save_error"] = None


def _delete_room(room_id: str) -> None:
    st.session_state["rooms"] = [
        r for r in st.session_state.get("rooms", [])
        if r["inputs"].room_id != room_id
    ]
    st.session_state["unsaved_changes"] = True


def _cancel_edit() -> None:
    st.session_state["room_panel_mode"] = "list"
    st.session_state["room_edit_id"] = None
    st.session_state["_save_error"] = None


def _save_room() -> None:
    room_inputs = _draft_to_room_inputs()

    if room_inputs is None:
        st.session_state["_save_error"] = "Room name and area (> 0) are required."
        return

    params = get_global_params()
    solar = get_solar_gains_safe(st.session_state.get("proj_location", ""))
    try:
        results = calc_room_totals(room_inputs, params, solar)
    except Exception as exc:
        st.session_state["_save_error"] = f"Calculation error: {exc}"
        return

    room_dict = {"inputs": room_inputs, "results": results}
    edit_id = st.session_state.get("room_edit_id")
    rooms = st.session_state.get("rooms", [])

    if edit_id is None:
        rooms = rooms + [room_dict]
    else:
        rooms = [room_dict if r["inputs"].room_id == edit_id else r for r in rooms]

    st.session_state["rooms"] = rooms
    st.session_state["room_panel_mode"] = "list"
    st.session_state["room_edit_id"] = None
    st.session_state["_save_error"] = None
    st.session_state["unsaved_changes"] = True


# ---------------------------------------------------------------------------
# LIST MODE
# ---------------------------------------------------------------------------

def _render_list_mode() -> None:
    from components.state_helpers import section_has_changes, autosave_section
    from components.validation import render_validation_status

    rooms: list[dict] = st.session_state.get("rooms", [])

    # Step completion indicator
    if not rooms:
        st.info("No rooms added yet. Click **➕ Add New Room** to begin.")
    else:
        total_s = sum(r["results"].room_sensible_heat for r in rooms)
        st.success(
            f"✓ {len(rooms)} room(s) defined — {total_s:.2f} kW total sensible load"
        )

    # Validation status (contextual — shown only in list mode)
    render_validation_status()

    btn_col, save_col = st.columns([2, 1])
    with btn_col:
        if st.button("➕ Add New Room", type="primary"):
            _enter_add_mode()
            st.rerun()
    with save_col:
        if rooms and section_has_changes("rooms"):
            if st.button("💾 Save Rooms", use_container_width=True):
                saved = autosave_section("rooms")
                if saved:
                    st.toast("Rooms saved.")
                st.rerun()

    if not rooms:
        return

    zones: dict[str, list[dict]] = {}
    for r in rooms:
        z = r["inputs"].zone or "Unzoned"
        zones.setdefault(z, []).append(r)

    for zone_name, zone_rooms in zones.items():
        st.subheader(zone_name)

        hdr = st.columns([2.5, 0.8, 0.7, 1.4, 0.8, 1.0, 1.0, 1.0, 0.6, 0.6])
        for col, lbl in zip(hdr, [
            "Room", "Area (m²)", "People", "Activity",
            "Setpoint", "Sens (kW)", "Lat (kW)", "Total (kW)", "Edit", "Del",
        ]):
            col.markdown(f"**{lbl}**")
        st.divider()

        for r in zone_rooms:
            inp: RoomInputs = r["inputs"]
            res = r["results"]
            cols = st.columns([2.5, 0.8, 0.7, 1.4, 0.8, 1.0, 1.0, 1.0, 0.6, 0.6])
            cols[0].write(inp.room_name)
            cols[1].write(f"{inp.area:.1f}")
            cols[2].write(f"{int(inp.n_people)}")
            act_disp = res.activity_label[:20] + "…" if len(res.activity_label) > 20 else res.activity_label
            cols[3].write(act_disp)
            cols[4].write(f"{res.effective_setpoint:.1f}°C")
            cols[5].write(f"{res.room_sensible_heat:.2f}")
            cols[6].write(f"{res.room_latent_heat:.2f}")
            cols[7].write(f"{res.room_total_heat:.2f}")

            if cols[8].button("✏️", key=f"edit_{inp.room_id}", help="Edit room"):
                _enter_edit_mode(inp.room_id)
                st.rerun()

            with cols[9].popover("🗑️", help="Delete room"):
                st.markdown(f"Delete **{inp.room_name}**?")
                if st.button("Yes, delete", type="primary", key=f"del_ok_{inp.room_id}"):
                    _delete_room(inp.room_id)
                    st.rerun()

    st.divider()
    total_s = sum(r["results"].room_sensible_heat for r in rooms)
    total_l = sum(r["results"].room_latent_heat for r in rooms)
    f1, f2, f3, f4 = st.columns(4)
    f1.metric("Total Rooms", len(rooms))
    f2.metric("Total Sensible", f"{total_s:.2f} kW")
    f3.metric("Total Latent", f"{total_l:.2f} kW")
    f4.metric("Total Combined", f"{total_s + total_l:.2f} kW")


# ---------------------------------------------------------------------------
# EDIT MODE
# ---------------------------------------------------------------------------

def _render_edit_mode() -> None:
    s = st.session_state
    is_new = s.get("room_edit_id") is None

    # Breadcrumb
    edit_id   = s.get("room_edit_id")
    room_name = (s.get("rd_room_name") or "").strip()
    crumb_leaf = "New Room" if not edit_id else (room_name or "Edit Room")
    st.caption(f"Rooms → {crumb_leaf}")

    st.subheader("New Room" if is_new else f"Edit — {room_name or 'Room'}")

    if s.get("_save_error"):
        st.error(s["_save_error"])

    params = get_global_params()
    solar_gains = get_solar_gains_safe(s.get("proj_location", ""))

    col_left, col_right = st.columns([1, 1])

    # ================================================================
    # LEFT COLUMN — Identity, Geometry, Occupancy
    # ================================================================
    with col_left:

        # ---- Room Details ----
        st.subheader("Room Details")
        st.text_input("Room name *", key="rd_room_name")
        st.text_input("Zone / Floor", key="rd_zone")

        # ---- Geometry ----
        col_lw, col_area = st.columns(2)
        with col_lw:
            length = st.number_input(
                "Length (m)", min_value=0.0, step=0.5, format="%.2f", key="rd_length"
            )
            width = st.number_input(
                "Width (m)", min_value=0.0, step=0.5, format="%.2f", key="rd_width"
            )

        with col_area:
            if length > 0 and width > 0:
                auto_area = round(length * width, 2)
                s["rd_area"] = auto_area
                st.metric("Area (m²)", f"{auto_area:.2f}")
            else:
                st.number_input(
                    "Area (m²)", min_value=0.0, step=1.0, format="%.2f", key="rd_area"
                )

        area = float(s.get("rd_area") or 0.0)
        height = st.number_input(
            "Height (m)", min_value=0.1, step=0.1, format="%.2f", key="rd_height"
        )
        st.metric("Conditioned volume", f"{area * height:.1f} m³")

        # ---- Occupancy ----
        st.subheader("Occupancy")
        n_people = st.number_input(
            "Number of people", min_value=0, step=1, key="rd_n_people"
        )
        st.number_input(
            "Fresh air per person (L/s)",
            min_value=0.0, max_value=50.0, step=1.0, format="%.1f",
            key="rd_fresh_air",
        )

        # Activity type selectbox
        _, act_labels = _activity_options()
        if s.get("rd_activity_label") not in act_labels:
            s["rd_activity_label"] = act_labels[0]
        st.selectbox(
            "Occupant activity type",
            options=act_labels,
            key="rd_activity_label",
        )

        act_key_now = _activity_key_from_label(s.get("rd_activity_label", act_labels[0]))
        act_data = get_activity_types().get(act_key_now, {})
        sensible_w = float(act_data.get("sensible_w", 75.0))
        latent_w = float(act_data.get("latent_w", 55.0))

        if act_key_now == "light_machine_work":
            st.warning(
                "⚠️ Latent heat value not available in AIRAH source table for this "
                "activity type. A value of 0 W/person has been assumed. "
                "Override manually if required."
            )

        occ_override = st.checkbox(
            "Override occupant loads manually", key="rd_occ_override"
        )
        if occ_override:
            col_os, col_ol = st.columns(2)
            with col_os:
                st.number_input(
                    "Sensible W/person",
                    min_value=0.0, max_value=500.0, step=5.0, format="%.0f",
                    key="rd_occ_sensible",
                )
            with col_ol:
                st.number_input(
                    "Latent W/person",
                    min_value=0.0, max_value=500.0, step=5.0, format="%.0f",
                    key="rd_occ_latent",
                )
            sensible_w = float(s.get("rd_occ_sensible") or 75.0)
            latent_w = float(s.get("rd_occ_latent") or 55.0)
        else:
            col_m1, col_m2 = st.columns(2)
            col_m1.metric("Sensible heat (W/person)", int(sensible_w))
            col_m2.metric("Latent heat (W/person)", int(latent_w))

        n_ppl = float(s.get("rd_n_people") or 0)
        col_op, col_ol2 = st.columns(2)
        col_op.metric("Occupant sensible gain", f"{n_ppl * sensible_w / 1000:.3f} kW")
        col_ol2.metric("Occupant latent gain",   f"{n_ppl * latent_w   / 1000:.3f} kW")

    # ================================================================
    # RIGHT COLUMN — Envelope
    # ================================================================
    with col_right:

        # ---- Glazing ----
        dT_summer = params.delta_T_summer
        st.subheader("Glazing")
        orient_options = [_NO_ORIENTATION] + ORIENTATIONS
        if s.get("rd_orientation") not in orient_options:
            s["rd_orientation"] = _NO_ORIENTATION

        st.selectbox(
            "Orientation",
            options=orient_options,
            key="rd_orientation",
        )
        orientation = s.get("rd_orientation", _NO_ORIENTATION)

        if orientation != _NO_ORIENTATION:
            col_gl, col_gh = st.columns(2)
            with col_gl:
                glazing_length = st.number_input(
                    "Length (m)", min_value=0.0, step=0.5, format="%.2f",
                    key="rd_glazing_length",
                )
            with col_gh:
                glazing_height = st.number_input(
                    "Height (m)", min_value=0.0, step=0.1, format="%.2f",
                    key="rd_glazing_height",
                )
            glazing_area = glazing_length * glazing_height
            st.metric("Glazing area", f"{glazing_area:.2f} m²")

            # Glass type selectbox
            glass_opts = _glass_options()
            if s.get("rd_glass_sel") not in glass_opts:
                s["rd_glass_sel"] = _MANUAL
            st.selectbox(
                "Glass type (AIRAH database)",
                options=glass_opts,
                key="rd_glass_sel",
            )
            glass_key = _glass_key_from_label(s.get("rd_glass_sel", _MANUAL))

            if glass_key:
                gd = get_glass_types()[glass_key]
                u_summer = gd["u_value_summer"]
                u_winter = gd["u_value_winter"]
                col_gs, col_gw = st.columns(2)
                col_gs.metric("U-value Summer (W/m²·K)", u_summer)
                col_gw.metric("U-value Winter (W/m²·K)", u_winter)
                u_win_for_gain = u_summer
                u_win_for_loss = u_winter
            else:
                u_summer_manual = st.number_input(
                    "Window U-value (W/m²·K)",
                    min_value=0.0, max_value=10.0, step=0.1, format="%.2f",
                    key="rd_u_window",
                )
                u_win_for_gain = u_summer_manual
                u_win_for_loss = u_summer_manual

            shgc = st.number_input(
                "SHGC", min_value=0.0, max_value=1.0, step=0.01, format="%.2f",
                key="rd_shgc",
            )

            solar_w_m2 = solar_gains.get(orientation, 0.0)
            dT_winter = params.delta_T_winter
            # Solar gain now includes conduction through glazing (matching calc_solar_gain)
            glazing_gain_kw = (
                glazing_area * solar_w_m2 * shgc / 1000
                + glazing_area * u_win_for_gain * dT_summer / 1000
            )
            col_sg, col_gl_loss = st.columns(2)
            col_sg.metric(
                "Glazing gain (solar + cond.)",
                f"{glazing_gain_kw:.3f} kW",
            )
            col_gl_loss.metric(
                "Glazing heat loss",
                f"{glazing_area * u_win_for_loss * dT_winter / 1000:.3f} kW",
            )
        else:
            glazing_area = 0.0

        # ---- External Walls ----
        st.subheader("External Walls")
        col_wl, col_wh = st.columns(2)
        with col_wl:
            wall_length = st.number_input(
                "Wall length (m)", min_value=0.0, step=0.5, format="%.2f",
                key="rd_wall_length",
            )
        with col_wh:
            wall_height_in = st.number_input(
                "Wall height (m)",
                min_value=0.0, step=0.1, format="%.2f",
                key="rd_wall_height",
            )

        wall_opts = _wall_options()
        if s.get("rd_wall_sel") not in wall_opts:
            s["rd_wall_sel"] = _MANUAL
        st.selectbox(
            "Wall type (AIRAH database)",
            options=wall_opts,
            key="rd_wall_sel",
        )
        wall_key = _wall_key_from_option(s.get("rd_wall_sel", _MANUAL))

        if wall_key:
            u_wall = get_wall_types()[wall_key]["u_value"]
            st.metric("Wall U-value (W/m²·K)", u_wall)
        else:
            u_wall = st.number_input(
                "Wall U-value (W/m²·K)",
                min_value=0.0, max_value=10.0, step=0.05, format="%.2f",
                key="rd_u_wall",
            )

        net_wall = max(0.0, wall_length * wall_height_in - glazing_area)
        col_wg, col_wl_loss = st.columns(2)
        col_wg.metric(
            "Wall heat gain",
            f"{u_wall * net_wall * dT_summer / 1000:.3f} kW",
        )
        col_wl_loss.metric(
            "Wall heat loss",
            f"{u_wall * net_wall * params.delta_T_winter / 1000:.3f} kW",
        )

        # ---- Roofing ----
        st.subheader("Roofing")
        # Default roof area to room area when area changes
        current_roof_area = s.get("rd_roof_area") or 0.0
        if current_roof_area == 0.0 and area > 0:
            s["rd_roof_area"] = area
        roof_area = st.number_input(
            "Roof area (m²)", min_value=0.0, step=1.0, format="%.2f",
            key="rd_roof_area",
        )

        roof_opts = _roof_options()
        if s.get("rd_roof_sel") not in roof_opts:
            s["rd_roof_sel"] = _MANUAL
        st.selectbox(
            "Roof type (AIRAH database)",
            options=roof_opts,
            key="rd_roof_sel",
        )
        roof_key = _roof_key_from_option(s.get("rd_roof_sel", _MANUAL))

        if roof_key:
            rd = get_roof_types()[roof_key]
            u_roof_down = rd["u_value_up"]
            u_roof_up = rd["u_value_down"]
            col_rup, col_rdn = st.columns(2)
            col_rup.metric("U-value Up / Summer (W/m²·K)", u_roof_down)
            col_rdn.metric("U-value Down / Winter (W/m²·K)", u_roof_up)
        else:
            col_rud, col_ruu = st.columns(2)
            with col_rud:
                u_roof_down = st.number_input(
                    "U-roof Summer (W/m²·K)",
                    min_value=0.0, max_value=10.0, step=0.05, format="%.2f",
                    key="rd_u_roof_down",
                )
            with col_ruu:
                u_roof_up = st.number_input(
                    "U-roof Winter (W/m²·K)",
                    min_value=0.0, max_value=10.0, step=0.05, format="%.2f",
                    key="rd_u_roof_up",
                )

        col_rg, col_rl = st.columns(2)
        col_rg.metric(
            "Roof heat gain",
            f"{u_roof_down * roof_area * dT_summer / 1000:.3f} kW",
        )
        col_rl.metric(
            "Roof heat loss",
            f"{u_roof_up * roof_area * params.delta_T_winter / 1000:.3f} kW",
        )

    # ================================================================
    # BELOW COLUMNS — Other loads
    # ================================================================
    st.subheader("Other Loads")
    col_ach, col_eq, col_lt = st.columns(3)
    with col_ach:
        ach = st.number_input(
            "Infiltration (ACH)", min_value=0.0, max_value=5.0, step=0.1, format="%.2f",
            key="rd_ach",
        )
    with col_eq:
        equipment = st.number_input(
            "Equipment W/person", min_value=0.0, max_value=1000.0, step=5.0, format="%.0f",
            key="rd_equipment",
        )
    with col_lt:
        lighting = st.number_input(
            "Lighting W/m²", min_value=0.0, max_value=100.0, step=1.0, format="%.1f",
            key="rd_lighting",
        )

    volume = area * float(s.get("rd_height") or 3.0)
    inf = calc_infiltration(volume, ach, dT_summer, params.delta_T_winter, params.delta_omega_summer)
    col_is, col_eq_p, col_lt_p = st.columns(3)
    col_is.metric("Infiltration sensible", f"{inf['sensible_gain']:.3f} kW")
    col_eq_p.metric("Equipment gain", f"{n_ppl * equipment / 1000:.3f} kW")
    col_lt_p.metric("Lighting gain",   f"{area * lighting / 1000:.3f} kW")

    # Diversity factors
    with st.expander("Diversity factors (optional)", expanded=False):
        st.caption(
            "Reduce peak loads for realistic simultaneous usage. "
            "Only adjust from 1.0 with a specific engineering basis."
        )
        st.slider("People diversity",    0.0, 1.0, step=0.05, key="rd_div_people",
                  help="Fraction of peak occupant load to apply.")
        st.slider("Lighting diversity",  0.0, 1.0, step=0.05, key="rd_div_lighting",
                  help="Fraction of peak lighting load to apply.")
        st.slider("Equipment diversity", 0.0, 1.0, step=0.05, key="rd_div_equipment",
                  help="Fraction of peak equipment load to apply.")

    # Per-room design conditions
    global_sp = float(s.get("gp_internal_setpoint", 23.0))
    global_rh = float(s.get("gp_internal_rh", 50.0))
    with st.expander("Per-room design conditions (optional)", expanded=False):
        sp_override = st.checkbox(
            "Override internal set-point for this room", key="rd_sp_override"
        )
        if sp_override:
            col_sp, col_rh = st.columns(2)
            with col_sp:
                st.number_input(
                    "Internal set-point (°C DB)",
                    min_value=15.0, max_value=30.0, step=0.5, format="%.1f",
                    key="rd_sp_val",
                )
            with col_rh:
                st.number_input(
                    "Internal design RH (%)",
                    min_value=30, max_value=70, step=5,
                    key="rd_rh_val",
                )
        st.caption(
            "The per-room set-point is used for heat load ΔT calculations only. "
            "DA09 psychrometric calculations use the global set-point."
        )

    # ================================================================
    # TOTAL LOAD PREVIEW BAR
    # ================================================================
    st.divider()
    try:
        preview_inputs = _draft_to_room_inputs()
        if preview_inputs is not None and preview_inputs.area > 0:
            preview = calc_room_totals(preview_inputs, params, solar_gains)
            pv_cont = st.container(border=True)
            with pv_cont:
                st.caption("Live load preview — updates on every change")
                pc1, pc2, pc3, pc4 = st.columns(4)
                pc1.metric("Total Sensible", f"{preview.room_sensible_heat:.2f} kW")
                pc2.metric("Total Latent",   f"{preview.room_latent_heat:.2f} kW")
                pc3.metric("Total Heat Gain",f"{preview.room_total_heat:.2f} kW")
                pc4.metric("Heat Loss",      f"{preview.room_heat_loss:.2f} kW")
        else:
            st.info("Complete room details above to see load preview.")
    except Exception:
        st.info("Complete room details above to see load preview.")

    # ================================================================
    # SAVE / CANCEL
    # ================================================================
    st.divider()
    col_save, col_cancel = st.columns([1, 4])
    with col_save:
        save_label = "💾 Save Room" if is_new else "💾 Update Room"
        if st.button(save_label, type="primary", use_container_width=True):
            _save_room()
            st.rerun()
    with col_cancel:
        if st.button("Cancel", use_container_width=True):
            _cancel_edit()
            st.rerun()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def render_room_panel() -> None:
    """Render the Rooms tab. Mode is controlled by room_panel_mode in session state."""
    mode = st.session_state.get("room_panel_mode", "list")
    if mode == "edit":
        _render_edit_mode()
    else:
        _render_list_mode()
