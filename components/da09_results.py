"""
DA09 Results tab renderer.

Displays AIRAH DA09 Cooling & Dehumidification outputs for each room in two
side-by-side sections: "With Outside Air" and "Without Outside Air".

DA09 calculations are run on-demand from the current room results and global
params. Results are also cached in st.session_state['da09_results'] so other
tabs can reference them.

No calculation logic lives here — calls calculations/da09.py only.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from calculations.da09 import (
    DA09Results,
    DA09Variant,
    calc_da09_project,
    da09_inputs_from_room_results,
)
from calculations.heat_loads import RoomResults
from components.state_helpers import get_global_params

_NA = "N/A"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fmt(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return _NA
    return f"{value:.{decimals}f}"


def _variant_rows(
    rooms: list[dict],
    da09: list[DA09Results],
    use_with_oa: bool,
    params=None,
) -> list[dict]:
    """Build table rows for one variant (with-OA or without-OA)."""
    rows = []
    for room_dict, res in zip(rooms, da09):
        inp = room_dict["inputs"]
        room_res: RoomResults = room_dict["results"]
        var: DA09Variant = res.with_oa if use_with_oa else res.without_oa

        row = {
            "Zone":            inp.zone or "Unzoned",
            "Room":            inp.room_name,
            "RSH (kW)":        room_res.room_sensible_heat,
            "RLH (kW)":        room_res.room_latent_heat,
            "OA (L/s)":        room_res.q_oa_ls,
            "OA Load (kW)":    room_res.oa_total_load if use_with_oa else 0.0,
            "OA Sens (kW)":    room_res.oa_sensible_load if use_with_oa else 0.0,
            "OA Lat (kW)":     room_res.oa_latent_load if use_with_oa else 0.0,
            "BF":              inp.ach,           # overwritten below from DA09 inputs
            "ESHF":            var.eshf,
            "ADP (°C)":        var.adp,
            "Supply (L/s)":    var.supply_air_ls,
            "T Leave (°C)":    var.t_leaving_coil,
            "_valid":          var.valid,
        }
        # BF comes from params — get from the da09 inputs reconstruction
        da09_inp = da09_inputs_from_room_results(room_res, params)
        row["BF"] = da09_inp.bf

        rows.append(row)
    return rows


def _subtotal_row(label: str, rows: list[dict]) -> dict:
    """Aggregate numeric columns; N/A for psychrometric outputs."""
    return {
        "Zone":         "",
        "Room":         label,
        "RSH (kW)":     sum(r["RSH (kW)"] for r in rows),
        "RLH (kW)":     sum(r["RLH (kW)"] for r in rows),
        "OA (L/s)":     sum(r["OA (L/s)"] for r in rows),
        "OA Load (kW)": sum(r["OA Load (kW)"] for r in rows),
        "OA Sens (kW)": sum(r["OA Sens (kW)"] for r in rows),
        "OA Lat (kW)":  sum(r["OA Lat (kW)"] for r in rows),
        "BF":           rows[0]["BF"] if rows else "",
        "ESHF":         "—",
        "ADP (°C)":     None,
        "Supply (L/s)": None,
        "T Leave (°C)": None,
        "_valid":       True,
    }


def _make_df(rows: list[dict]) -> pd.DataFrame:
    display_cols = [
        "Zone", "Room", "RSH (kW)", "RLH (kW)", "OA (L/s)",
        "OA Load (kW)", "OA Sens (kW)", "OA Lat (kW)",
        "BF", "ESHF", "ADP (°C)", "Supply (L/s)", "T Leave (°C)",
    ]
    records = []
    for r in rows:
        record = {col: r.get(col) for col in display_cols}
        # Format psychrometric outputs: N/A when invalid or None
        is_subtotal = str(r.get("Room", "")).startswith("Subtotal") or \
                      str(r.get("Room", "")) == "PROJECT TOTAL"

        if not is_subtotal:
            valid = r.get("_valid", True)
            record["ADP (°C)"]     = _fmt(r["ADP (°C)"], 1)     if valid else _NA
            record["Supply (L/s)"] = _fmt(r["Supply (L/s)"], 0) if valid else _NA
            record["T Leave (°C)"] = _fmt(r["T Leave (°C)"], 1) if valid else _NA
            record["ESHF"]         = f"{r['ESHF']:.3f}"
        else:
            record["ADP (°C)"]     = "—"
            record["Supply (L/s)"] = "—"
            record["T Leave (°C)"] = "—"
            record["ESHF"]         = r.get("ESHF", "—")

        records.append(record)

    df = pd.DataFrame(records, columns=display_cols)
    return df


def _style_df(df: pd.DataFrame) -> "pd.io.formats.style.Styler":
    fmt = {
        "RSH (kW)":     "{:.2f}",
        "RLH (kW)":     "{:.2f}",
        "OA (L/s)":     "{:.0f}",
        "OA Load (kW)": "{:.2f}",
        "OA Sens (kW)": "{:.2f}",
        "OA Lat (kW)":  "{:.2f}",
        "BF":           "{:.2f}",
    }

    def _highlight(row):
        if row["Room"] == "PROJECT TOTAL":
            return ["background-color: #1f4e79; color: white; font-weight: bold"] * len(row)
        if str(row["Room"]).startswith("Subtotal"):
            return ["background-color: #dce6f1; font-weight: bold"] * len(row)
        if "N/A" in str(row.get("ADP (°C)", "")):
            return ["color: #888"] * len(row)
        return [""] * len(row)

    return df.style.format(fmt, na_rep="—").apply(_highlight, axis=1)


# ---------------------------------------------------------------------------
# Public renderer
# ---------------------------------------------------------------------------

def render_da09_results() -> None:
    """Render the DA09 Results tab."""
    rooms: list[dict] = st.session_state.get("rooms", [])

    if not rooms:
        st.info("No rooms calculated yet. Add rooms in the Room Inputs tab.")
        return

    params = get_global_params()

    # Run DA09 for all rooms and cache in session state
    room_results = [r["results"] for r in rooms]
    da09_list = calc_da09_project(room_results, params)
    st.session_state["da09_results"] = da09_list

    # Group by zone
    zones: dict[str, list[int]] = {}
    for i, r in enumerate(rooms):
        z = r["inputs"].zone or "Unzoned"
        zones.setdefault(z, []).append(i)

    def _build_full_rows(use_with_oa: bool) -> list[dict]:
        all_rows = []
        data_rows_for_total = []
        for zone_name, indices in zones.items():
            zone_room_dicts = [rooms[i] for i in indices]
            zone_da09 = [da09_list[i] for i in indices]
            zone_rows = _variant_rows(zone_room_dicts, zone_da09, use_with_oa, params)
            all_rows.extend(zone_rows)
            data_rows_for_total.extend(zone_rows)
            if len(zones) > 1:
                sub = _subtotal_row(f"Subtotal — {zone_name}", zone_rows)
                all_rows.append(sub)
        total = _subtotal_row("PROJECT TOTAL", data_rows_for_total)
        all_rows.append(total)
        return all_rows

    view = st.radio(
        "View",
        ["With Outside Air", "Without Outside Air"],
        horizontal=True,
        label_visibility="collapsed",
        key="da09_view_mode",
    )
    use_with_oa = view == "With Outside Air"

    if use_with_oa:
        st.caption(
            "Standard design case: room loads + outside air contribution through bypass factor."
        )
        rows = _build_full_rows(use_with_oa=True)
        df   = _make_df(rows)
        st.dataframe(
            _style_df(df),
            use_container_width=True,
            height=min(60 + 35 * len(df), 900),
            hide_index=True,
        )
        n_invalid = sum(
            1 for r in rows
            if not r.get("_valid", True)
            and r["Room"] not in ("PROJECT TOTAL",)
            and not str(r["Room"]).startswith("Subtotal")
        )
        if n_invalid:
            st.caption(
                f"⚠ {n_invalid} room(s) show N/A — ESHF ≥ 0.995 (near-sensible-only load); "
                "no dehumidification required."
            )
    else:
        st.caption(
            "Comparison: room internal loads only (no outside air). "
            "Used to assess coil selection without ventilation load."
        )
        rows = _build_full_rows(use_with_oa=False)
        df   = _make_df(rows)
        st.dataframe(
            _style_df(df),
            use_container_width=True,
            height=min(60 + 35 * len(df), 900),
            hide_index=True,
        )
