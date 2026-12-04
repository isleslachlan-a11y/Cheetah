"""
Heat Loads tab and Summary tab renderers.

Heat Loads tab:
  Wide table matching the Excel heat load sheet layout, grouped by Zone/Floor
  with subtotals per zone and project totals at the bottom.

Summary tab:
  KPI cards for plant sizing, plus a Plotly bar chart of sensible vs latent
  load by zone.

No calculation logic lives here — all values come from st.session_state['rooms'].
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from calculations.constants import CHW_DELTA_T
from calculations.heat_loads import RoomResults
from components.styles import section_header, content_divider

# ---------------------------------------------------------------------------
# Column definitions (display name → RoomResults attribute or derived key)
# ---------------------------------------------------------------------------

_COLUMNS: list[tuple[str, str]] = [
    ("Room",             "room_name"),
    ("Area (m²)",        "area"),
    ("Vol (m³)",         "conditioned_volume"),
    ("People",           "_people"),         # from inputs
    ("OA (L/s)",         "q_oa_ls"),
    ("Glaz. (m²)",       "total_glazing_area"),
    ("Solar (kW)",       "solar_heat_gain"),
    ("Glaz. Loss (kW)",  "glazing_heat_loss"),
    ("Wall (m²)",        "net_wall_area"),
    ("Wall Gain (kW)",   "wall_heat_gain"),
    ("Wall Loss (kW)",   "wall_heat_loss"),
    ("Roof (m²)",        "area"),             # mapped per-room below
    ("Roof Gain (kW)",   "roof_heat_gain"),
    ("Roof Loss (kW)",   "roof_heat_loss"),
    ("Inf.S (kW)",       "infiltration_sensible_gain"),
    ("Inf.L (kW)",       "infiltration_latent_gain"),
    ("Inf.Loss (kW)",    "infiltration_heat_loss"),
    ("Equip. (kW)",      "equipment_gain"),
    ("Light. (kW)",      "lighting_gain"),
    ("RSH (kW)",         "room_sensible_heat"),
    ("RLH (kW)",         "room_latent_heat"),
    ("Total (kW)",       "room_total_heat"),
    ("W/m²",             "_w_per_m2"),
    ("Loss (kW)",        "room_heat_loss"),
    ("Loss W/m²",        "_loss_w_per_m2"),
    ("RSHF",             "rshf"),
    ("OA Tot (kW)",      "oa_total_load"),
    ("OA Sens (kW)",     "oa_sensible_load"),
    ("OA Lat (kW)",      "oa_latent_load"),
]

_KW_COLS = {name for name, _ in _COLUMNS if "kW" in name}
_WM2_COLS = {"W/m²", "Loss W/m²"}
_M2_COLS = {"Area (m²)", "Vol (m³)", "Glaz. (m²)", "Wall (m²)", "Roof (m²)"}


def _room_to_row(room_dict: dict) -> dict:
    """Convert a room dict (inputs + results) to a flat dict for the table."""
    res: RoomResults = room_dict["results"]
    inp = room_dict["inputs"]
    row = {}
    for col_name, attr in _COLUMNS:
        if attr == "_people":
            row[col_name] = int(inp.n_people)
        elif attr == "_w_per_m2":
            row[col_name] = (res.room_total_heat * 1000 / res.area) if res.area else 0.0
        elif attr == "_loss_w_per_m2":
            row[col_name] = (res.room_heat_loss * 1000 / res.area) if res.area else 0.0
        elif col_name == "Roof (m²)":
            row[col_name] = inp.roof_area
        else:
            row[col_name] = getattr(res, attr, 0.0)
    return row


def _subtotal_row(label: str, rows: list[dict]) -> dict:
    """Build a subtotal/total row by summing numeric columns."""
    totals: dict = {"Room": label}
    for col_name, _ in _COLUMNS[1:]:
        if col_name in ("People",):
            totals[col_name] = sum(int(r[col_name]) for r in rows)
        elif col_name in _KW_COLS | _M2_COLS | {"OA (L/s)"}:
            totals[col_name] = sum(r[col_name] for r in rows)
        elif col_name == "W/m²":
            total_kw = sum(r["Total (kW)"] for r in rows)
            total_area = sum(r["Area (m²)"] for r in rows)
            totals[col_name] = (total_kw * 1000 / total_area) if total_area else 0.0
        elif col_name == "Loss W/m²":
            total_loss = sum(r["Loss (kW)"] for r in rows)
            total_area = sum(r["Area (m²)"] for r in rows)
            totals[col_name] = (total_loss * 1000 / total_area) if total_area else 0.0
        elif col_name == "RSHF":
            total_s = sum(r["RSH (kW)"] for r in rows)
            total_t = sum(r["Total (kW)"] for r in rows)
            totals[col_name] = (total_s / total_t) if total_t else 1.0
        else:
            totals[col_name] = ""
    return totals


def _format_df(df: pd.DataFrame) -> pd.io.formats.style.Styler:
    """Apply number formatting to a heat loads DataFrame."""
    fmt: dict[str, str] = {}
    for col in df.columns:
        if col in _KW_COLS:
            fmt[col] = "{:.2f}"
        elif col in _WM2_COLS:
            fmt[col] = "{:.0f}"
        elif col in _M2_COLS:
            fmt[col] = "{:.1f}"
        elif col == "RSHF":
            fmt[col] = "{:.3f}"
        elif col == "People":
            fmt[col] = "{:.0f}"
        elif col == "OA (L/s)":
            fmt[col] = "{:.0f}"
    return df.style.format(fmt, na_rep="—")


def _highlight_total(styler, total_label: str = "PROJECT TOTAL"):
    """Highlight total rows with a distinct background."""
    def _bg(row):
        if row["Room"] == total_label:
            return ["background-color: #1f4e79; color: white; font-weight: bold"] * len(row)
        if str(row["Room"]).startswith("Subtotal"):
            return ["background-color: #dce6f1; font-weight: bold"] * len(row)
        return [""] * len(row)
    return styler.apply(_bg, axis=1)


# ---------------------------------------------------------------------------
# Public renderers
# ---------------------------------------------------------------------------

def render_heat_loads() -> None:
    """Render the Heat Loads tab — wide results table grouped by zone."""
    rooms: list[dict] = st.session_state.get("rooms", [])

    if not rooms:
        st.info("No rooms calculated yet. Add rooms in the Room Inputs tab.")
        return

    # Group by zone
    zones: dict[str, list[dict]] = {}
    for r in rooms:
        z = r["inputs"].zone or "Unzoned"
        zones.setdefault(z, []).append(r)

    all_rows: list[dict] = []

    for zone_name, zone_rooms in zones.items():
        zone_rows = [_room_to_row(r) for r in zone_rooms]

        # Add zone label column
        for row in zone_rows:
            row["Zone"] = zone_name

        all_rows.extend(zone_rows)

        sub = _subtotal_row(f"Subtotal — {zone_name}", zone_rows)
        sub["Zone"] = zone_name
        all_rows.append(sub)

    # Project total
    data_rows = [r for r in all_rows if not str(r["Room"]).startswith("Subtotal")]
    total_row = _subtotal_row("PROJECT TOTAL", data_rows)
    total_row["Zone"] = ""
    all_rows.append(total_row)

    # Build DataFrame — Zone first, then Room, then rest
    col_order = ["Zone", "Room"] + [name for name, _ in _COLUMNS if name != "Room"]
    df = pd.DataFrame(all_rows, columns=col_order)

    styled = _format_df(df)
    styled = _highlight_total(styled)

    st.dataframe(
        styled,
        use_container_width=True,
        height=min(60 + 35 * len(df), 900),
        hide_index=True,
    )

    # Download button
    csv = df.to_csv(index=False)
    st.download_button(
        "Download CSV",
        data=csv,
        file_name="heat_loads.csv",
        mime="text/csv",
    )


def render_summary() -> None:
    """Render the Summary tab — KPI cards and zone load chart."""
    rooms: list[dict] = st.session_state.get("rooms", [])

    if not rooms:
        st.info("No rooms calculated yet. Add rooms in the Room Inputs tab.")
        return

    results = [r["results"] for r in rooms]

    # Aggregate
    total_s    = sum(r.room_sensible_heat for r in results)
    total_l    = sum(r.room_latent_heat   for r in results)
    total_room = total_s + total_l
    total_oa   = sum(r.oa_total_load      for r in results)
    total_chiller = total_room + total_oa
    chw_flow   = total_chiller / (4.18 * CHW_DELTA_T)
    total_oa_ls = sum(r.q_oa_ls           for r in results)
    total_area  = sum(r.area              for r in results)

    zones = {r["inputs"].zone or "Unzoned" for r in rooms}

    # ---- KPI cards ----
    section_header("Plant Sizing Summary")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Sensible",    f"{total_s:.1f} kW")
    c2.metric("Total Latent",      f"{total_l:.1f} kW")
    c3.metric("Total Room Load",   f"{total_room:.1f} kW")
    c4.metric("Total Chiller",     f"{total_chiller:.1f} kW",
              help="Room loads + outside air loads")

    c5, c6, c7, c8 = st.columns(4)
    c5.metric("CHW Flow Rate",     f"{chw_flow:.1f} L/s",
              help="Based on 6 K ΔT chilled water")
    c6.metric("Total OA Flow",     f"{total_oa_ls:.0f} L/s")
    c7.metric("Number of Zones",   len(zones))
    c8.metric("Number of Rooms",   len(rooms))

    content_divider()

    # ---- Secondary metrics ----
    c9, c10, c11 = st.columns(3)
    c9.metric("OA Load",           f"{total_oa:.1f} kW")
    c10.metric("Total Area",       f"{total_area:.0f} m²")
    c11.metric("Load Intensity",   f"{total_room * 1000 / total_area:.0f} W/m²" if total_area else "—")

    content_divider()

    # ---- Zone bar chart ----
    section_header("Load by Zone")

    zone_data: dict[str, dict] = {}
    for r in rooms:
        z = r["inputs"].zone or "Unzoned"
        res = r["results"]
        if z not in zone_data:
            zone_data[z] = {"sensible": 0.0, "latent": 0.0}
        zone_data[z]["sensible"] += res.room_sensible_heat
        zone_data[z]["latent"]   += res.room_latent_heat

    zone_names = list(zone_data.keys())
    sensible_vals = [zone_data[z]["sensible"] for z in zone_names]
    latent_vals   = [zone_data[z]["latent"]   for z in zone_names]

    fig = go.Figure(data=[
        go.Bar(name="Sensible (kW)", x=zone_names, y=sensible_vals,
               marker_color="#1f77b4"),
        go.Bar(name="Latent (kW)",   x=zone_names, y=latent_vals,
               marker_color="#ff7f0e"),
    ])
    fig.update_layout(
        barmode="stack",
        xaxis_title="Zone / Floor",
        yaxis_title="Heat Load (kW)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(t=40, b=40),
        height=400,
    )
    st.plotly_chart(fig, use_container_width=True)
