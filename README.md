# Cheetah — Heat Load Calculator

A Streamlit-based HVAC heat load calculator for mechanical and building services engineers. Replicates and improves on validated Excel-based calculation sheets, implementing the AIRAH DA09 psychrometric methodology for Australian climate conditions.

## Setup

```bash
# 1. Install dependencies (Python 3.11+ required)
pip install -r requirements.txt

# 2. Run the application
streamlit run app.py
```

The app opens in your browser at `http://localhost:8501`.

## Running Tests

```bash
# All tests
pytest tests/

# Single module
pytest tests/test_psychrometrics.py -v

# Single test
pytest tests/test_heat_loads.py::TestCalcSolarGain::test_basic -v
```

## Usage

1. **Sidebar — Project Setup**: Enter project name, number, engineer. Select a location to auto-populate summer/winter design conditions. Adjust building defaults (U-values, occupancy loads, infiltration) as needed.

2. **Room Inputs tab**: Add rooms one at a time. Each room entry computes all heat load components immediately. Rooms are grouped by Zone/Floor label.

3. **Heat Loads tab**: Wide table showing all calculated components per room, matching the Excel sheet column layout. Grouped by zone with subtotals.

4. **DA09 Results tab**: AIRAH DA09 Cooling & Dehumidification outputs — ESHF, ADP, supply air flow, and leaving coil temperature. Two variants shown side by side: with and without outside air.

5. **Summary tab**: Project-level plant sizing — total sensible/latent loads, chiller plant size, CHW flow rate, and a bar chart of load by zone.

## Methodology

### Heat Load Calculation (Room-by-Room)

Follows standard Australian building services practice, consistent with AIRAH methodology:

- **Solar gain**: Peak summer irradiance (W/m²) from AIRAH Technical Handbook, scaled by glazing area and SHGC
- **Conduction gains/losses**: U-value × area × ΔT, with a warm-up factor applied to summer gains
- **Infiltration**: Volume flow from ACH, split into sensible (ρCpQΔT) and latent (ρLQΔω) components
- **Occupant, equipment, lighting loads**: Standard W/person or W/m² approach
- **Outside air load**: Enthalpy-based (ρ × Q_OA × Δh), with sensible component split out

### AIRAH DA09 — Cooling & Dehumidification

The DA09 method determines coil selection parameters:

1. **ESHF** (Effective Sensible Heat Factor): Combines room and outside air loads through the bypass factor
2. **ADP** (Apparatus Dew Point): Intersection of the ESHF process line with the saturation curve, solved iteratively using the ASHRAE Pws correlation
3. **Supply air flow**: Derived from RSH, ADP, room temperature, and bypass factor
4. **Leaving coil temperature**: ADP + BF × (T_room − ADP), minimum 10 °C

Design conditions are sourced from AIRAH DA09 / BOM 1% design values.

### Psychrometrics

Saturation pressure uses the ASHRAE Fundamentals 2017 Chapter 1 correlation (two-branch: liquid water ≥ 0 °C, ice < 0 °C). All psychrometric functions are pure Python with no external libraries.

## Data

Reference data lives in `data/`:

- `solar_gains.json` — Solar irradiance (W/m²) by Australian location and orientation (8 compass points). Values from AIRAH Technical Handbook for peak summer conditions. **Populate before use** — fields are null by default.
- `design_conditions.json` — Summer/winter design DB, WB, enthalpy, and humidity ratio by location. **Populate before use** — fields are null by default.

To add a new location, append an entry (in alphabetical order) to both JSON files. No code changes are required.

## Known Limitations

- **Reference data not included**: `solar_gains.json` and `design_conditions.json` ship with null values. Users must populate these from the AIRAH Technical Handbook before the app will produce correct results. The locations list is pre-configured; values must be entered.

- **Single external wall per room**: The room entry form supports one external wall section. Rooms with multiple external walls at different orientations should be entered with the net total wall length, or split into sub-rooms.

- **No inter-zone heat transfer**: Internal partition loads are not modelled. Each room is treated as an isolated thermal zone.

- **No time-of-day peak analysis**: Calculations use the AIRAH peak summer design condition, not a time-stepped simulation. East/West-facing rooms peak at different times of day; the solar gain table values represent the design peak.

- **No diversity factors**: Occupant and equipment loads use 100% simultaneous occupancy. Engineers should apply diversity factors at the summary/plant sizing stage.

- **Export not yet implemented**: The Export tab is a placeholder. Excel report generation via openpyxl is planned.

## Project Structure

```
calculations/       Pure Python calculation functions (no Streamlit)
  constants.py      All engineering constants and defaults
  psychrometrics.py Saturation pressure, enthalpy, ADP, wet bulb
  heat_loads.py     Room-by-room sensible/latent load calculations
  da09.py           AIRAH DA09 cooling & dehumidification method
  outside_air.py    (planned)

components/         Streamlit UI components (no calculation logic)
  project_setup.py  Sidebar — project info, design conditions, defaults
  room_input.py     Room Inputs tab — add/edit/delete rooms
  results_summary.py Heat Loads and Summary tabs
  da09_results.py   DA09 Results tab

data/               Reference data (JSON)
  locations.py      Python loader module for both JSON files

export/             Excel report generation (planned)
tests/              pytest unit tests for all calculation modules
```

## Next.js Migration Path

This application is a V1 prototype. All calculation functions in `calculations/` are pure Python functions with no side effects — they are designed to be wrapped as a FastAPI backend when migrating to a Next.js frontend.

Suggested migration approach:

1. **Backend**: Wrap `calculations/` functions in a FastAPI app. Each calculation function maps naturally to a POST endpoint:
   - `POST /api/rooms/calculate` → `calc_room_totals()`
   - `POST /api/da09/calculate` → `calc_da09_project()`
   - `POST /api/summary` → `calc_project_summary()`

2. **Data**: `data/solar_gains.json` and `data/design_conditions.json` can be served directly as static JSON or loaded into a database.

3. **Frontend**: The `components/` directory documents the UI state requirements. `st.session_state` maps to a React/Zustand store with `project`, `global_params`, `rooms`, and `da09_results` keys.

4. **Tests**: The `tests/` directory provides full calculation coverage and can be reused to validate the FastAPI backend independently of the frontend.
