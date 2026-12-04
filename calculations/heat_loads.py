"""
Room-by-room sensible and latent heat load calculations.

All loads in kW, temperatures in °C, areas in m², flows in L/s or m³/s as noted.
Formulas follow AIRAH DA09 and standard Australian building services practice,
as defined in CLAUDE.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, TypedDict

from calculations.constants import (
    CP_AIR,
    CHW_DELTA_T,
    L_WATER,
    RHO_AIR,
)


# ---------------------------------------------------------------------------
# Typed input structures
# ---------------------------------------------------------------------------

class GlazingFace(TypedDict):
    """One glazing face (window) in a room. Rooms may have multiple faces."""
    orientation: str   # N, NE, E, SE, S, SW, W, NW
    length: float      # m
    height: float      # m
    u_window: float    # W/m²·K
    shgc: float        # Solar Heat Gain Coefficient (dimensionless)


class WallSpec(TypedDict):
    """One external wall section. Rooms may have multiple walls."""
    length: float   # m
    height: float   # m
    u_wall: float   # W/m²·K


@dataclass
class GlobalParams:
    """Project-level parameters shared across all rooms."""
    location: str

    # Design conditions
    internal_setpoint: float         # °C DB
    summer_db: float                 # °C
    summer_wb: float                 # °C
    summer_enthalpy: float           # kJ/kg
    summer_humidity_ratio: float     # kg/kg
    winter_db: float                 # °C
    winter_enthalpy: float           # kJ/kg
    winter_humidity_ratio: float     # kg/kg
    internal_humidity_ratio: float   # kg/kg

    # System parameters
    warmup_factor: float             # e.g. 0.10 = 10%
    bypass_factor: float             # BF, e.g. 0.15
    t_off_coil: float                # °C, default 12.0

    @property
    def delta_T_summer(self) -> float:
        """°C — temperature difference driving summer heat gain."""
        return self.summer_db - self.internal_setpoint

    @property
    def delta_T_winter(self) -> float:
        """°C — temperature difference driving winter heat loss."""
        return self.internal_setpoint - self.winter_db

    @property
    def delta_omega_summer(self) -> float:
        """kg/kg — humidity ratio difference driving summer latent infiltration gain."""
        return self.summer_humidity_ratio - self.internal_humidity_ratio


@dataclass
class RoomInputs:
    """All user-supplied inputs for a single room."""
    room_id: str
    room_name: str
    zone: str                        # Floor / zone label for grouping

    # Geometry
    length: float                    # m (informational; area may be entered directly)
    width: float                     # m (informational)
    area: float                      # m² (conditioned floor area)
    height: float                    # m (floor-to-ceiling)

    # Occupancy
    n_people: float
    fresh_air_per_person: float      # L/s per person
    occupant_sensible_w: float       # W/person
    occupant_latent_w: float         # W/person

    # Envelope
    glazing: list[GlazingFace] = field(default_factory=list)
    walls: list[WallSpec] = field(default_factory=list)
    roof_area: float = 0.0           # m²
    u_roof_down: float = 0.0         # W/m²·K — heat gain direction (summer)
    u_roof_up: float = 0.0           # W/m²·K — heat loss direction (winter)

    # Infiltration / internal loads
    ach: float = 0.5                 # Air changes per hour
    equipment_w_per_person: float = 120.0
    lighting_w_m2: float = 10.0

    # Activity type — drives occupant sensible/latent when not "custom".
    # Default is "custom" to preserve backwards compatibility with rooms that
    # explicitly set occupant_sensible_w/latent_w. The UI defaults new rooms to
    # "moderately_active_office" by setting this key explicitly.
    activity_type_key: str = "custom"

    # Per-room design condition overrides (None = use global params)
    room_setpoint_override: Optional[float] = None   # °C DB
    room_rh_override: Optional[float] = None         # % RH (0–100)

    # Material type keys into reference data (None = manual entry)
    glass_type_key: Optional[str] = None
    wall_type_key: Optional[str] = None
    roof_type_key: Optional[str] = None

    # Diversity factors (0.0–1.0, default 1.0 = no diversity)
    diversity_people: float = 1.0
    diversity_lighting: float = 1.0
    diversity_equipment: float = 1.0


@dataclass
class RoomResults:
    """All computed outputs for a single room."""
    room_id: str
    room_name: str
    zone: str
    area: float                      # m²
    conditioned_volume: float        # m³

    # Outside air
    q_oa_ls: float                   # L/s

    # Glazing
    total_glazing_area: float        # m²
    solar_heat_gain: float           # kW — summer
    glazing_heat_loss: float         # kW — winter

    # Walls
    total_gross_wall_area: float     # m²
    net_wall_area: float             # m² (gross − glazing)
    wall_heat_gain: float            # kW — summer
    wall_heat_loss: float            # kW — winter

    # Roof
    roof_heat_gain: float            # kW — summer
    roof_heat_loss: float            # kW — winter

    # Infiltration
    infiltration_sensible_gain: float  # kW
    infiltration_latent_gain: float    # kW
    infiltration_heat_loss: float      # kW

    # Occupants
    occupant_sensible_gain: float    # kW
    occupant_latent_gain: float      # kW

    # Equipment & lighting
    equipment_gain: float            # kW
    lighting_gain: float             # kW

    # Outside air loads (for plant sizing, not added to room RSH/RLH)
    oa_total_load: float             # kW
    oa_sensible_load: float          # kW
    oa_latent_load: float            # kW

    # Room totals
    room_sensible_heat: float        # kW — RSH
    room_latent_heat: float          # kW — RLH
    room_total_heat: float           # kW
    room_heat_loss: float            # kW
    rshf: float                      # Room Sensible Heat Factor
    supply_air_flow: float           # L/s

    # Resolved design condition and activity metadata
    effective_setpoint: float        # °C — setpoint used for ΔT calculations
    effective_rh: float              # % RH — design RH used (0.0 if using global)
    activity_label: str              # Human-readable activity type label


# ---------------------------------------------------------------------------
# Individual calculation functions
# ---------------------------------------------------------------------------

def calc_glazing_area(glazing_length: float, glazing_height: float) -> float:
    """
    Glazing area (m²).

    Formula: A_glazing = length × height

    Args:
        glazing_length: Glazing width (m)
        glazing_height: Glazing height (m)

    Returns: Glazing area (m²)
    """
    return glazing_length * glazing_height


def calc_solar_gain(
    glazing_area: float, solar_w_m2: float, shgc: float, summer_db: float, internal_setpoint: float, u_window: float
) -> float:
    """
    Solar heat gain through glazing (kW).

    Formula (AIRAH Technical Handbook):
        Q_solar = solar_W/m² × A_glazing × SHGC / 1000
        Q_tf = A_glazing * window_u * (T_summer_db - T_internal_setpoint) / 1000
        Q_glazing = Q_solar + Q_tf

    Args:
        glazing_area: Glazing area (m²)
        solar_w_m2:   Peak solar irradiance for orientation and location (W/m²)
        shgc:         Solar Heat Gain Coefficient (dimensionless)
        window_u:     U-value of the glazing (W/m²·K)
        summer_db:    Summer design dry bulb temperature (°C)
        internal_setpoint: Internal setpoint temperature (°C)

    Returns: Solar heat gain (kW)
    """
    return (solar_w_m2 * glazing_area * shgc / 1000.0) + (glazing_area * u_window * (summer_db - internal_setpoint) / 1000.0)


def calc_glazing_heat_loss(
    glazing_area: float, u_window: float, internal_setpoint: float, winter_db: float
) -> float:
    """
    Conduction heat loss through glazing in winter (kW).

    Formula:
        Q_loss = A_glazing * U_window * (T_internal_setpoint - T_winter_db) / 1000

    Args:
        glazing_area:   Glazing area (m²)
        u_window:       Window U-value (W/m²·K)
        internal_setpoint: Internal setpoint temperature (°C)
        winter_db:      Winter design dry bulb temperature (°C)

    Returns: Glazing heat loss (kW)
    """
    return u_window * glazing_area * (internal_setpoint - winter_db) / 1000.0


def calc_wall_area(
    wall_length: float, wall_height: float, glazing_area: float
) -> float:
    """
    Net external wall area excluding glazing (m²).

    Formula: A_wall_net = wall_length × wall_height − A_glazing

    Args:
        wall_length:  Wall length (m)
        wall_height:  Wall height (m)
        glazing_area: Glazing area already accounted for in this wall (m²)

    Returns: Net wall area (m²)
    """
    return max(0.0, wall_length * wall_height - glazing_area)


def calc_wall_heat_gain(
    wall_area: float,
    u_wall: float,
    delta_T_summer: float,
) -> float:
    """
    Conduction heat gain through external walls in summer (kW).

    Formula:
        Q_gain = U_wall × A_wall_net × ΔT_summer / 1000

    Args:
        wall_area:     Net wall area excluding glazing (m²)
        u_wall:        Wall U-value (W/m²·K)
        delta_T_summer: T_summer_design_DB − T_internal_setpoint (°C)

    Returns: Wall heat gain (kW)
    """
    return u_wall * wall_area * delta_T_summer / 1000.0


def calc_wall_heat_loss(
    wall_area: float, u_wall: float, delta_T_winter: float
) -> float:
    """
    Conduction heat loss through external walls in winter (kW).

    Formula:
        Q_loss = U_wall × A_wall_net × ΔT_winter / 1000

    Args:
        wall_area:     Net wall area excluding glazing (m²)
        u_wall:        Wall U-value (W/m²·K)
        delta_T_winter: T_internal_setpoint − T_winter_design_DB (°C)

    Returns: Wall heat loss (kW)
    """
    return u_wall * wall_area * delta_T_winter / 1000.0


def calc_roof_heat_gain(
    roof_area: float,
    u_roof: float,
    delta_T_summer: float,
) -> float:
    """
    Conduction heat gain through roof in summer (kW).

    Formula:
        Q_gain = U_roof_down × A_roof × ΔT_summer / 1000

    Args:
        roof_area:     Roof area (m²)
        u_roof:        Roof U-value for downward heat flow (W/m²·K)
        delta_T_summer: T_summer_design_DB − T_internal_setpoint (°C)

    Returns: Roof heat gain (kW)
    """
    return u_roof * roof_area * delta_T_summer / 1000.0


def calc_roof_heat_loss(
    roof_area: float, u_roof: float, delta_T_winter: float
) -> float:
    """
    Conduction heat loss through roof in winter (kW).

    Formula:
        Q_loss = U_roof_up × A_roof × ΔT_winter / 1000

    Args:
        roof_area:     Roof area (m²)
        u_roof:        Roof U-value for upward heat flow (W/m²·K)
        delta_T_winter: T_internal_setpoint − T_winter_design_DB (°C)

    Returns: Roof heat loss (kW)
    """
    return u_roof * roof_area * delta_T_winter / 1000.0


def calc_infiltration(
    conditioned_volume: float,
    ach: float,
    delta_T_summer: float,
    delta_T_winter: float,
    delta_omega_summer: float,
) -> dict[str, float]:
    """
    Infiltration sensible gain, latent gain, and heat loss (kW).

    Intermediate (CLAUDE.md):
        Q_inf = ACH × V_conditioned / 3600           [m³/s]

    Formulas:
        sensible_gain = ρ × Cp × Q_inf × ΔT_summer   [kW]
        latent_gain   = ρ × L  × Q_inf × Δω_summer   [kW]
        heat_loss     = ρ × Cp × Q_inf × ΔT_winter   [kW]

    Where ρ=1.2 kg/m³, Cp=1.005 kJ/kg·K, L=2450 kJ/kg (from constants).

    Args:
        conditioned_volume: Room volume (m³)
        ach:               Air changes per hour
        delta_T_summer:    T_summer_DB − T_internal (°C)
        delta_T_winter:    T_internal − T_winter_DB (°C)
        delta_omega_summer: ω_summer − ω_internal (kg/kg)

    Returns:
        dict with keys: sensible_gain (kW), latent_gain (kW), heat_loss (kW)
    """
    q_inf = ach * conditioned_volume / 3600.0  # m³/s
    return {
        "sensible_gain": RHO_AIR * CP_AIR * q_inf * delta_T_summer,
        "latent_gain":   0.8 * ach * conditioned_volume * delta_omega_summer,
        "heat_loss":     RHO_AIR * CP_AIR * q_inf * delta_T_winter,
    }


def calc_occupant_gains(
    n_people: float, sensible_w: float, latent_w: float
) -> dict[str, float]:
    """
    Occupant sensible and latent heat gains (kW).

    Formulas:
        sensible_gain = n_people × sensible_W / 1000
        latent_gain   = n_people × latent_W   / 1000

    Args:
        n_people:   Number of occupants
        sensible_w: Sensible heat output per person (W/person)
        latent_w:   Latent heat output per person (W/person)

    Returns:
        dict with keys: sensible_gain (kW), latent_gain (kW)
    """
    return {
        "sensible_gain": n_people * sensible_w / 1000.0,
        "latent_gain":   n_people * latent_w   / 1000.0,
    }


def calc_equipment_gain(
    n_people: float, equipment_w_per_person: float
) -> float:
    """
    Equipment heat gain (kW).

    Formula: Q_equip = n_people × equipment_W_per_person / 1000

    Args:
        n_people:              Number of occupants
        equipment_w_per_person: Equipment load per person (W/person)

    Returns: Equipment gain (kW)
    """
    return n_people * equipment_w_per_person / 1000.0


def calc_lighting_gain(area: float, lighting_w_m2: float) -> float:
    """
    Lighting heat gain (kW).

    Formula: Q_lighting = lighting_W/m² × A_floor / 1000

    Args:
        area:          Floor area (m²)
        lighting_w_m2: Lighting power density (W/m²)

    Returns: Lighting gain (kW)
    """
    return area * lighting_w_m2 / 1000.0


def calc_outside_air_loads(
    q_oa_ls: float,
    h_outside: float,
    h_inside: float,
    omega_outside: float,
    omega_inside: float,
    summer_db: float,
    internal_setpoint: float,
) -> dict[str, float]:
    """
    Outside air sensible, latent, and total loads (kW).

    Formulas (CLAUDE.md):
        Q_OA   = q_oa_ls / 1000                              [m³/s]
        total   = ρ × Q_OA × (h_outside − h_inside)          [kW]
        sensible = ρ × Cp × Q_OA × (summer_db − internal_setpoint)    [kW]
        latent   = total − sensible                           [kW]

    The latent term is derived from total to ensure energy balance, absorbing
    small errors from the simplified enthalpy formula (ignores 1.86·T·ω cross term).

    Args:
        q_oa_ls:    Outside air flow rate (L/s)
        h_outside:  Summer design enthalpy (kJ/kg)
        h_inside:   Internal design enthalpy (kJ/kg)
        omega_outside: Summer design humidity ratio (kg/kg)
        omega_inside:  Internal humidity ratio (kg/kg)
        summer_db:  Summer design dry bulb (°C)
        internal_setpoint:   Internal design dry bulb (°C)

    Returns:
        dict with keys: total (kW), sensible (kW), latent (kW)
    """
    q_oa_m3s = q_oa_ls / 1000.0
    total    = RHO_AIR * q_oa_m3s * (h_outside - h_inside)
    sensible = RHO_AIR * CP_AIR * q_oa_m3s * (summer_db - internal_setpoint)
    latent   = total - sensible
    return {"total": total, "sensible": sensible, "latent": latent}


def calc_supply_air_flow(
    rsh_kw: float, T_room: float, T_off_coil: float
) -> float:
    """
    Supply air flow rate (L/s) from the Heat Loads sheet formula.

    Formula:
        Q_supply = (RSH / (1.2 × 1.005 × ΔT)) × 1000
        where ΔT = T_room − T_off_coil

    Args:
        rsh_kw:     Room Sensible Heat (kW)
        T_room:     Room dry bulb temperature (°C)
        T_off_coil: Off-coil supply air temperature (°C)

    Returns: Supply air flow (L/s)
    """
    dT = T_room - T_off_coil
    if dT <= 0:
        return 0.0
    return (rsh_kw / (1.2 * 1.005 * dT)) * 1000.0


# ---------------------------------------------------------------------------
# Room orchestrator
# ---------------------------------------------------------------------------

def calc_room_totals(
    room: RoomInputs,
    params: GlobalParams,
    solar_gains: dict[str, float],
) -> RoomResults:
    """
    Compute all heat load outputs for a single room.

    Orchestrates all individual calc_* functions. Rooms may have multiple
    glazing faces and wall sections; each is summed to room totals.

    The solar_gains dict maps orientation string (e.g. "E") to W/m² for the
    project location. Values must be pre-loaded from data/solar_gains.json.

    Outside air loads are computed separately from room loads — they are not
    added to RSH/RLH (DA09 accounts for them separately at plant level).

    Args:
        room:        Room inputs dataclass
        params:      Project-level global parameters
        solar_gains: {orientation: W/m²} for the project location

    Returns: RoomResults with all computed fields
    """
    from calculations.psychrometrics import enthalpy_moist_air
    from data.reference_data import get_activity_type, get_glass_type, get_wall_type, get_roof_type

    # --- Resolve effective setpoint ---
    effective_setpoint = (
        room.room_setpoint_override
        if room.room_setpoint_override is not None
        else params.internal_setpoint
    )
    effective_rh = room.room_rh_override if room.room_rh_override is not None else 0.0

    dT_s = params.summer_db - effective_setpoint
    dT_w = effective_setpoint - params.winter_db
    d_omega = params.delta_omega_summer
    volume = room.area * room.height

    # --- Resolve activity type ---
    if room.activity_type_key != "custom":
        activity = get_activity_type(room.activity_type_key)
        act_sensible_w = float(activity["sensible_w"])
        act_latent_w = float(activity["latent_w"])
        activity_label = activity["label"]
    else:
        act_sensible_w = room.occupant_sensible_w
        act_latent_w = room.occupant_latent_w
        activity_label = "Custom"

    # --- Resolve glass U-values ---
    if room.glass_type_key is not None:
        glass = get_glass_type(room.glass_type_key)
        u_win_summer = glass["u_value_summer"]
        u_win_winter = glass["u_value_winter"]
    else:
        u_win_summer = None  # use per-face u_window for both directions
        u_win_winter = None

    # --- Resolve wall U-value override ---
    if room.wall_type_key is not None:
        wall_u_override = get_wall_type(room.wall_type_key)["u_value"]
    else:
        wall_u_override = None

    # --- Resolve roof U-values ---
    if room.roof_type_key is not None:
        rt = get_roof_type(room.roof_type_key)
        eff_u_roof_down = rt["u_value_up"]    # u_value_up for summer heat gain
        eff_u_roof_up   = rt["u_value_down"]  # u_value_down for winter heat loss
    else:
        eff_u_roof_down = room.u_roof_down
        eff_u_roof_up   = room.u_roof_up

    # --- Glazing (sum across all faces) ---
    total_glazing_area = 0.0
    total_solar_gain = 0.0
    total_glazing_loss = 0.0

    for face in room.glazing:
        a = calc_glazing_area(face["length"], face["height"])
        solar_irr = solar_gains.get(face["orientation"], 0.0)
        total_glazing_area += a
        u_win_gain = u_win_summer if u_win_summer is not None else face["u_window"]
        total_solar_gain   += calc_solar_gain(a, solar_irr, face["shgc"], params.summer_db, effective_setpoint, u_win_gain)
        uw = u_win_winter if u_win_winter is not None else face["u_window"]
        total_glazing_loss += calc_glazing_heat_loss(a, uw, effective_setpoint, params.winter_db)

    # --- Walls (gross area summed; glazing deducted at room level) ---
    total_gross_wall = sum(w["length"] * w["height"] for w in room.walls)
    net_wall = max(0.0, total_gross_wall - total_glazing_area)

    if wall_u_override is not None:
        avg_u_wall = wall_u_override
    elif room.walls:
        total_gain_ua = sum(w["u_wall"] * w["length"] * w["height"] for w in room.walls)
        avg_u_wall = total_gain_ua / total_gross_wall if total_gross_wall > 0 else 0.0
    else:
        avg_u_wall = 0.0

    wall_heat_gain = calc_wall_heat_gain(net_wall, avg_u_wall, dT_s)
    wall_heat_loss = calc_wall_heat_loss(net_wall, avg_u_wall, dT_w)

    # --- Roof ---
    roof_gain = calc_roof_heat_gain(room.roof_area, eff_u_roof_down, dT_s)
    roof_loss = calc_roof_heat_loss(room.roof_area, eff_u_roof_up, dT_w)

    # --- Infiltration ---
    inf = calc_infiltration(volume, room.ach, dT_s, dT_w, d_omega)

    # --- Occupants (with diversity) ---
    occ = calc_occupant_gains(room.n_people, act_sensible_w, act_latent_w)
    occ_sensible = occ["sensible_gain"] * room.diversity_people
    occ_latent   = occ["latent_gain"]   * room.diversity_people

    # --- Equipment & lighting (with diversity) ---
    equip   = calc_equipment_gain(room.n_people, room.equipment_w_per_person) * room.diversity_equipment
    lighting = calc_lighting_gain(room.area, room.lighting_w_m2) * room.diversity_lighting

    # --- Room totals ---
    rsh = (
        total_solar_gain
        + wall_heat_gain
        + roof_gain
        + inf["sensible_gain"]
        + occ_sensible
        + equip
        + lighting
    )
    rlh = inf["latent_gain"] + occ_latent
    total = rsh + rlh
    heat_loss = total_glazing_loss + wall_heat_loss + roof_loss + inf["heat_loss"]
    rshf = rsh / total if total > 0.0 else 1.0

    # --- Outside air ---
    q_oa_ls = room.n_people * room.fresh_air_per_person
    h_inside = enthalpy_moist_air(params.internal_setpoint, params.internal_humidity_ratio)
    oa = calc_outside_air_loads(
        q_oa_ls,
        params.summer_enthalpy,
        h_inside,
        params.summer_humidity_ratio,
        params.internal_humidity_ratio,
        params.summer_db,
        params.internal_setpoint,
    )

    # --- Supply air flow ---
    supply_flow = calc_supply_air_flow(rsh, effective_setpoint, params.t_off_coil)

    return RoomResults(
        room_id=room.room_id,
        room_name=room.room_name,
        zone=room.zone,
        area=room.area,
        conditioned_volume=volume,
        q_oa_ls=q_oa_ls,
        total_glazing_area=total_glazing_area,
        solar_heat_gain=total_solar_gain,
        glazing_heat_loss=total_glazing_loss,
        total_gross_wall_area=total_gross_wall,
        net_wall_area=net_wall,
        wall_heat_gain=wall_heat_gain,
        wall_heat_loss=wall_heat_loss,
        roof_heat_gain=roof_gain,
        roof_heat_loss=roof_loss,
        infiltration_sensible_gain=inf["sensible_gain"],
        infiltration_latent_gain=inf["latent_gain"],
        infiltration_heat_loss=inf["heat_loss"],
        occupant_sensible_gain=occ_sensible,
        occupant_latent_gain=occ_latent,
        equipment_gain=equip,
        lighting_gain=lighting,
        oa_total_load=oa["total"],
        oa_sensible_load=oa["sensible"],
        oa_latent_load=oa["latent"],
        room_sensible_heat=rsh,
        room_latent_heat=rlh,
        room_total_heat=total,
        room_heat_loss=heat_loss,
        rshf=rshf,
        supply_air_flow=supply_flow,
        effective_setpoint=effective_setpoint,
        effective_rh=effective_rh,
        activity_label=activity_label,
    )


# ---------------------------------------------------------------------------
# Project summary
# ---------------------------------------------------------------------------

def calc_project_summary(results: list[RoomResults]) -> dict[str, float]:
    """
    Aggregate all rooms into project-level plant sizing totals.

    Formulas (CLAUDE.md):
        total_sensible = Σ RSH
        total_latent   = Σ RLH
        total_combined = total_sensible + total_latent
        chw_flow (L/s) = total_combined / (4.18 × CHW_DELTA_T)

    Args:
        results: List of RoomResults, one per room.

    Returns:
        dict with keys:
            total_sensible (kW), total_latent (kW),
            total_combined (kW), chw_flow (L/s)
    """
    total_s = sum(r.room_sensible_heat for r in results)
    total_l = sum(r.room_latent_heat for r in results)
    total   = total_s + total_l
    chw_flow = total / (4.18 * CHW_DELTA_T)
    return {
        "total_sensible": total_s,
        "total_latent":   total_l,
        "total_combined": total,
        "chw_flow":       chw_flow,
    }
