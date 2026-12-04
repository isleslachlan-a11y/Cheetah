# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Streamlit-based HVAC Heat Load Calculator for mechanical/building services engineers. Replicates validated Excel-based calculation sheets. V1 prototype — intended for later migration to Next.js.

Implements the AIRAH DA09 psychrometric methodology for cooling/dehumidification load calculations, and a room-by-room sensible/latent heat load methodology aligned with standard Australian building services practice.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the app
streamlit run app.py

# Run all tests
pytest tests/

# Run a single test file
pytest tests/test_heat_loads.py

# Run a single test by name
pytest tests/test_psychrometrics.py::test_function_name -v
```

## Architecture

### Layer separation (strictly enforced)
- `calculations/` — pure Python functions only. No Streamlit imports, no side effects, no global state. All constants passed as parameters or defined in `constants.py`.
- `components/` — Streamlit UI only. Must not contain calculation logic; call functions from `calculations/`.
- `export/` — Excel report generation via openpyxl.
- `data/` — JSON reference data plus Python loader modules (`locations.py`, `reference_data.py`).
- `project_io.py` — Pure Python project persistence. Serialises/deserialises project dicts to `/projects/` as JSON, with schema versioning and forward-compatible room deserialization.

### State management
`st.session_state` is the single source of truth. State is partitioned into sections matching the project JSON schema:
- `project_info` — project-level metadata (name, number, location, engineer)
- `building_defaults` — global defaults (setpoint, ACH, warmup factor, etc.)
- `design_conditions` — summer/winter DB, WB, enthalpy, humidity ratio
- `rooms` — list of room dicts (inputs + computed results), each identified by UUID
- `da09_results` — list of DA09 output dicts, one per room
- `active_step` — active wizard step index
- `room_panel_mode` — `"list"` (summary table) or `"edit"` (live form for a single room)
- `unsaved_changes` — bool; set by `mark_unsaved()` on any widget change, cleared by `autosave()`
- `current_project_file` — path of the loaded project JSON

Rooms have a `zone`/`floor` string field for grouping. Never store computed results outside `st.session_state`.

All state init flows through `components/state_helpers.py`: `init_session_state()` (runs once per session, gated by `_session_ready` sentinel), `load_blank_project()`, `load_project_into_state()`, `collect_project_data()`, `autosave()`. Autosave is section-aware: `autosave_section(section)` saves only changed sections using snapshot-based dirty detection.

### UI layout
9-step wizard (`app.py`): Project Manager → Project Info → Building Defaults → Design Conditions → Rooms → Heat Loads → DA09 Results → Summary → Export. Two-column layout (1:4 ratio): left column is the step navigator (`components/navigator.py`), right column renders the active step. Results steps (Heat Loads onward) are locked until at least one room exists. `autosave()` is called on every step change.

Room editing has two modes: `"list"` shows a summary table of all rooms; `"edit"` shows a live-preview form that recomputes totals on every widget interaction without a submit button.

Key components: `project_manager.py`, `project_inputs.py` (project info + building defaults + design conditions), `room_input.py` (largest, ~1000 lines), `results_summary.py`, `da09_results.py`, `validation.py`, `styles.py`.

### Key dataclasses (`calculations/heat_loads.py`)
- `GlobalParams` — location, summer/winter design conditions, setpoint, warmup factor, bypass factor, off-coil temp
- `GlazingFace`, `WallSpec` — per-face/wall geometry and material type
- `RoomInputs` — geometry, occupancy, glazing faces, wall/roof types, infiltration ACH, `activity_type_key` (resolves to metabolic rates from `data/activity_types.json`), diversity factors (`diversity_people`, `diversity_lighting`, `diversity_equipment`), per-room setpoint/RH overrides
- `RoomResults` — all computed outputs (20+ fields: glazing area/gain/loss, wall/roof/infiltration loads, occupant/equipment/lighting, OA loads, RSH/RLH/RSHF/supply flow)
- `DA09Inputs`, `DA09Variant`, `DA09Results` — per-room DA09 inputs and two output variants (with OA, without OA)

### project_io.py schema
Schema v1 uses `SECTION_KEYS` dict mapping JSON section names to `st.session_state` keys: `project_info`, `building_defaults`, `design_conditions`, `rooms`. Backward-compatible: reads old flat schema (`project`, `global_params`) and migrates transparently. Functions: `create_full_file()`, `patch_section()`, `load_project()`, `save_project()`, `list_projects()`, `delete_project()`.

### Reference data files
- `data/solar_gains.json` — W/m² by location × 8 orientations (AIRAH Technical Handbook). Only Brisbane currently populated; others are null placeholders.
- `data/design_conditions.json` — summer/winter DB, WB, enthalpy, humidity ratio per location (AIRAH DA09 / BOM). Currently null for most locations.
- `data/activity_types.json` — occupant metabolic rates (sensible W, latent W) by activity label. **Populated.**
- `data/glass_types.json`, `data/wall_types.json`, `data/roof_types.json` — AIRAH material U-values and categories. **All populated.**

## Calculation Methodology

### Engineering constants (`calculations/constants.py`)
- Air density ρ = 1.2 kg/m³
- Specific heat Cp = 1.005 kJ/kg·K
- Latent heat L = 2450 kJ/kg
- ΔT_summer = T_summer_design_DB − T_internal_setpoint
- ΔT_winter = T_internal_setpoint − T_winter_design_DB
- Δω_summer = ω_summer_design − ω_internal
- Wall area for heat transfer = gross wall area − glazing area

### Heat Load Sheet (Room-by-Room)

Key derived formulas:

```
Solar heat gain (kW)        = solar_W_per_m2 × glazing_area × SHGC / 1000
Wall heat gain (kW)         = warm_up_factor × U_wall × wall_area × ΔT_summer / 1000
Roof heat gain (kW)         = warm_up_factor × U_roof × roof_area × ΔT_summer / 1000

Infiltration flow (m³/s)    = ACH × conditioned_volume / 3600
Infiltration sensible (kW)  = ρ × Cp × Q_inf × ΔT_summer
Infiltration latent (kW)    = ρ × L × Q_inf × Δω_summer
Infiltration loss (kW)      = ρ × Cp × Q_inf × ΔT_winter

Outside air total (kW)      = ρ × Q_OA × (h_outside − h_inside)
Outside air sensible (kW)   = ρ × Cp × Q_OA × ΔT
Outside air latent (kW)     = ρ × L × Q_OA × Δω

Supply air flow (L/s)       = (RSH / (1.2 × 1.005 × (T_room − T_off_coil))) × 1000
Total CHW flow (L/s)        = total_kW / (4.18 × 6)   [ΔT_chw = 6K default]
RSHF                        = RSH / (RSH + RLH)
```

Global defaults: setpoint 23°C, internal ω 0.0087 kg/kg, warm-up 10%, ACH 0.5, fresh air 10 L/s/person, occupant sensible/latent 120/120 W (commercial), lighting 10 W/m², equipment 120 W/person, T_off_coil 12°C.

### AIRAH DA09 — Cooling & Dehumidification

Calculated per room, in two variants: with outside air (standard) and without (internal loads only).

```python
ESHF = (RSH + BF * OASH) / ((RSH + BF * OASH) + (RLH + BF * OALH))

# ADP: iterative solve of ESHF line intersection with saturation curve
# ω_sat(T) = 0.62198 × Pws(T) / (101.325 − Pws(T))
# Pws(T) via ASHRAE correlation: exp(C1/T + C2 + C3·T + C4·T² + C5·T³ + C6·ln(T))
# Flag N/A if ADP < 0°C or ESHF >= 0.995

Q_supply_ls = ((RSH + OASH * BF) / (1.2 * (T_room - ADP) * (1 - BF))) * 1000
T_leaving_coil = max(10, ADP + BF * (T_room - ADP))
```

BF (bypass factor) default = 0.15. Psychrometrics implemented in `calculations/psychrometrics.py` using ASHRAE Fundamentals 2017 two-branch saturation pressure correlation (water ≥0°C, ice <0°C).

## Validation Targets

Computed outputs must match these validated Excel results within ±2%:

| Project              | Total Sensible (kW) | Total Latent (kW) | Total Chiller (kW) |
|----------------------|--------------------:|------------------:|-------------------:|
| P03 Architectural Office | ~19.3          | ~6.9              | ~52.5              |
| P10 Residential House    | ~43.9          | ~5.2              | ~49.1              |
| P05 Heritage Mansion     | ~64.0          | ~12.5             | ~76.6              |

Integration tests in `tests/test_heat_loads.py` cover P03 at the room level. Test tolerance for integration tests is ±15% (formula-level tests use exact values).

## Code Quality Standards

- All calculation functions: pure, no side effects, docstring with formula reference and units
- No hardcoded values in `calculations/` — use parameters or `constants.py`
- Use dataclasses or TypedDicts for room and project data structures
- Write unit tests alongside each calculation function using known-good values from the Excel sheets
