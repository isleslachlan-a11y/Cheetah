"""
Excel report generation for the heat load calculator.

Produces a workbook with two sheets:
  - Heat Loads: room-by-room results table with all load components
  - Summary: plant sizing KPIs and material assumptions per room

Dependencies: openpyxl
"""

from __future__ import annotations

from io import BytesIO

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from calculations.heat_loads import RoomInputs, RoomResults


# ---------------------------------------------------------------------------
# Style helpers
# ---------------------------------------------------------------------------

_HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_SUBTOTAL_FILL = PatternFill("solid", fgColor="DCE6F1")
_SUBTOTAL_FONT = Font(bold=True)
_TOTAL_FILL = PatternFill("solid", fgColor="1F4E79")
_TOTAL_FONT = Font(bold=True, color="FFFFFF")
_SECTION_FONT = Font(bold=True, color="2F5496")


def _header(ws, row: int, col: int, value: str) -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.fill = _HEADER_FILL
    cell.font = _HEADER_FONT
    cell.alignment = Alignment(horizontal="center", wrap_text=True)


def _subtotal(ws, row: int, col: int, value) -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.fill = _SUBTOTAL_FILL
    cell.font = _SUBTOTAL_FONT


def _total(ws, row: int, col: int, value) -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.fill = _TOTAL_FILL
    cell.font = _TOTAL_FONT


def _num(ws, row: int, col: int, value, fmt: str = "0.00") -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.number_format = fmt


# ---------------------------------------------------------------------------
# Heat Loads sheet
# ---------------------------------------------------------------------------

_HL_COLUMNS = [
    # (header, attr_or_key, number_format)
    ("Zone",              "_zone",              "@"),
    ("Room",              "room_name",          "@"),
    ("Activity Type",     "_activity_label",    "@"),
    ("Set-point (°C)",    "_effective_setpoint","0.0"),
    ("Area (m²)",         "area",               "0.0"),
    ("Vol (m³)",          "conditioned_volume", "0.0"),
    ("People",            "_people",            "0"),
    ("OA (L/s)",          "q_oa_ls",            "0.0"),
    ("Glaz. (m²)",        "total_glazing_area", "0.0"),
    ("Solar (kW)",        "solar_heat_gain",    "0.000"),
    ("Glaz. Loss (kW)",   "glazing_heat_loss",  "0.000"),
    ("Wall (m²)",         "net_wall_area",      "0.0"),
    ("Wall Gain (kW)",    "wall_heat_gain",     "0.000"),
    ("Wall Loss (kW)",    "wall_heat_loss",     "0.000"),
    ("Roof (m²)",         "_roof_area",         "0.0"),
    ("Roof Gain (kW)",    "roof_heat_gain",     "0.000"),
    ("Roof Loss (kW)",    "roof_heat_loss",     "0.000"),
    ("Inf.S (kW)",        "infiltration_sensible_gain", "0.000"),
    ("Inf.L (kW)",        "infiltration_latent_gain",   "0.000"),
    ("Inf.Loss (kW)",     "infiltration_heat_loss",     "0.000"),
    ("Div – People",      "_div_people",        "0.00"),
    ("Equip. (kW)",       "equipment_gain",     "0.000"),
    ("Div – Lighting",    "_div_lighting",      "0.00"),
    ("Light. (kW)",       "lighting_gain",      "0.000"),
    ("Div – Equip.",      "_div_equipment",     "0.00"),
    ("RSH (kW)",          "room_sensible_heat", "0.00"),
    ("RLH (kW)",          "room_latent_heat",   "0.00"),
    ("Total (kW)",        "room_total_heat",    "0.00"),
    ("W/m²",              "_w_per_m2",          "0"),
    ("Loss (kW)",         "room_heat_loss",     "0.00"),
    ("RSHF",              "rshf",               "0.000"),
    ("OA Tot (kW)",       "oa_total_load",      "0.00"),
    ("OA Sens (kW)",      "oa_sensible_load",   "0.00"),
    ("OA Lat (kW)",       "oa_latent_load",     "0.00"),
]


def _room_to_hl_row(
    room_dict: dict, zone_name: str
) -> list:
    inp: RoomInputs = room_dict["inputs"]
    res: RoomResults = room_dict["results"]
    row = []
    for _, key, _ in _HL_COLUMNS:
        if key == "_zone":
            row.append(zone_name)
        elif key == "_activity_label":
            row.append(res.activity_label)
        elif key == "_effective_setpoint":
            row.append(res.effective_setpoint)
        elif key == "_people":
            row.append(int(inp.n_people))
        elif key == "_roof_area":
            row.append(inp.roof_area)
        elif key == "_w_per_m2":
            row.append(res.room_total_heat * 1000 / res.area if res.area else 0.0)
        elif key == "_div_people":
            row.append(inp.diversity_people)
        elif key == "_div_lighting":
            row.append(inp.diversity_lighting)
        elif key == "_div_equipment":
            row.append(inp.diversity_equipment)
        else:
            row.append(getattr(res, key, ""))
    return row


def _write_heat_loads_sheet(ws, rooms: list[dict]) -> None:
    ws.title = "Heat Loads"

    # Headers
    for col_idx, (header, _, _) in enumerate(_HL_COLUMNS, start=1):
        _header(ws, 1, col_idx, header)
        ws.column_dimensions[get_column_letter(col_idx)].width = max(10, len(header) + 2)

    ws.row_dimensions[1].height = 45

    # Group by zone
    zones: dict[str, list[dict]] = {}
    for r in rooms:
        z = r["inputs"].zone or "Unzoned"
        zones.setdefault(z, []).append(r)

    current_row = 2
    data_rows_all: list[list] = []

    for zone_name, zone_rooms in zones.items():
        zone_data: list[list] = []
        for r in zone_rooms:
            row_data = _room_to_hl_row(r, zone_name)
            zone_data.append(row_data)
            data_rows_all.append(row_data)
            for col_idx, (_, _, fmt) in enumerate(_HL_COLUMNS, start=1):
                cell = ws.cell(row=current_row, column=col_idx, value=row_data[col_idx - 1])
                if fmt != "@":
                    cell.number_format = fmt
            current_row += 1

        # Zone subtotal
        n_cols = len(_HL_COLUMNS)
        for col_idx in range(1, n_cols + 1):
            key = _HL_COLUMNS[col_idx - 1][1]
            fmt = _HL_COLUMNS[col_idx - 1][2]
            if col_idx == 2:
                val = f"Subtotal — {zone_name}"
            elif key in ("_people",):
                val = sum(int(r[col_idx - 1]) for r in zone_data)
            elif fmt not in ("@",) and key not in (
                "_zone", "_activity_label", "_div_people", "_div_lighting", "_div_equipment",
                "rshf", "_effective_setpoint",
            ):
                try:
                    val = sum(float(r[col_idx - 1]) for r in zone_data)
                except (TypeError, ValueError):
                    val = ""
            else:
                val = ""
            _subtotal(ws, current_row, col_idx, val)
        current_row += 1

    # Project total
    for col_idx in range(1, len(_HL_COLUMNS) + 1):
        key = _HL_COLUMNS[col_idx - 1][1]
        fmt = _HL_COLUMNS[col_idx - 1][2]
        if col_idx == 2:
            val = "PROJECT TOTAL"
        elif key == "_people":
            val = sum(int(r[col_idx - 1]) for r in data_rows_all)
        elif fmt not in ("@",) and key not in (
            "_zone", "_activity_label", "_div_people", "_div_lighting", "_div_equipment",
            "rshf", "_effective_setpoint",
        ):
            try:
                val = sum(float(r[col_idx - 1]) for r in data_rows_all)
            except (TypeError, ValueError):
                val = ""
        else:
            val = ""
        _total(ws, current_row, col_idx, val)

    ws.freeze_panes = "A2"


# ---------------------------------------------------------------------------
# Summary sheet
# ---------------------------------------------------------------------------

def _write_summary_sheet(ws, rooms: list[dict], project: dict) -> None:
    ws.title = "Summary"
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 25
    ws.column_dimensions["C"].width = 20

    r = 1

    # Project info
    ws.cell(row=r, column=1, value="Project").font = _SECTION_FONT
    ws.cell(row=r, column=2, value=project.get("name", ""))
    r += 1
    ws.cell(row=r, column=1, value="Project Number")
    ws.cell(row=r, column=2, value=project.get("number", ""))
    r += 1
    ws.cell(row=r, column=1, value="Engineer")
    ws.cell(row=r, column=2, value=project.get("engineer", ""))
    r += 2

    # KPI totals
    ws.cell(row=r, column=1, value="Plant Sizing").font = _SECTION_FONT
    r += 1
    results = [rd["results"] for rd in rooms]
    total_s = sum(res.room_sensible_heat for res in results)
    total_l = sum(res.room_latent_heat for res in results)
    total_room = total_s + total_l
    total_oa = sum(res.oa_total_load for res in results)
    total_chiller = total_room + total_oa
    chw_flow = total_chiller / (4.18 * 6.0)

    for label, value, fmt in [
        ("Total Sensible (kW)", total_s, "0.00"),
        ("Total Latent (kW)", total_l, "0.00"),
        ("Total Room Load (kW)", total_room, "0.00"),
        ("Total Chiller (kW)", total_chiller, "0.00"),
        ("CHW Flow (L/s)", chw_flow, "0.0"),
        ("Total OA Load (kW)", total_oa, "0.00"),
    ]:
        ws.cell(row=r, column=1, value=label)
        cell = ws.cell(row=r, column=2, value=value)
        cell.number_format = fmt
        r += 1
    r += 1

    # Material assumptions
    ws.cell(row=r, column=1, value="Material Assumptions").font = _SECTION_FONT
    ws.cell(row=r, column=2, value="Glass").font = _SECTION_FONT
    ws.cell(row=r, column=3, value="Wall").font = _SECTION_FONT
    ws.cell(row=r, column=4, value="Roof").font = _SECTION_FONT
    ws.column_dimensions["D"].width = 30
    r += 1

    from data.reference_data import get_glass_types, get_wall_types, get_roof_types
    glass_data = get_glass_types()
    wall_data = get_wall_types()
    roof_data = get_roof_types()

    for rd in rooms:
        inp: RoomInputs = rd["inputs"]

        ws.cell(row=r, column=1, value=inp.room_name)

        if inp.glass_type_key and inp.glass_type_key in glass_data:
            gd = glass_data[inp.glass_type_key]
            glass_str = (
                f"{gd['label']} "
                f"(S: {gd['u_value_summer']} / W: {gd['u_value_winter']} W/m²·K)"
            )
        else:
            u_vals = list({f["u_window"] for f in inp.glazing}) if inp.glazing else []
            if u_vals:
                glass_str = f"Manual – {u_vals[0]:.2f} W/m²·K"
            else:
                glass_str = "No glazing"
        ws.cell(row=r, column=2, value=glass_str)

        if inp.wall_type_key and inp.wall_type_key in wall_data:
            wd = wall_data[inp.wall_type_key]
            wall_str = f"{wd['label']} ({wd['u_value']} W/m²·K)"
        elif inp.walls:
            avg_u = sum(w["u_wall"] for w in inp.walls) / len(inp.walls)
            wall_str = f"Manual – {avg_u:.2f} W/m²·K"
        else:
            wall_str = "No walls"
        ws.cell(row=r, column=3, value=wall_str)

        if inp.roof_type_key and inp.roof_type_key in roof_data:
            rtd = roof_data[inp.roof_type_key]
            roof_str = (
                f"{rtd['label']} "
                f"(up {rtd['u_value_up']} / dn {rtd['u_value_down']} W/m²·K)"
            )
        elif inp.roof_area > 0:
            roof_str = (
                f"Manual – up {inp.u_roof_down:.2f} / dn {inp.u_roof_up:.2f} W/m²·K"
            )
        else:
            roof_str = "No roof"
        ws.cell(row=r, column=4, value=roof_str)

        r += 1


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_excel_report(rooms: list[dict], project: dict) -> bytes:
    """
    Build an Excel workbook and return it as bytes.

    Args:
        rooms:   List of room dicts from st.session_state['rooms'].
        project: Project metadata dict from st.session_state['project'].

    Returns: Raw .xlsx bytes suitable for st.download_button.
    """
    wb = openpyxl.Workbook()
    ws_hl = wb.active
    _write_heat_loads_sheet(ws_hl, rooms)
    ws_sum = wb.create_sheet()
    _write_summary_sheet(ws_sum, rooms, project)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
