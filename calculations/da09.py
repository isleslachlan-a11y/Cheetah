"""
AIRAH DA09 Cooling and Dehumidification calculations.

Implements the DA09 psychrometric method for determining:
  - Effective Sensible Heat Factor (ESHF)
  - Apparatus Dew Point (ADP) via intersection with the saturation curve
  - Supply air volume
  - Leaving coil dry bulb temperature

Two variants are computed per room:
  - with_oa:    standard — room loads + outside air contribution through bypass factor
  - without_oa: internal loads only (for comparison / checking)

Formula source: AIRAH DA09 — Cooling and Dehumidification (as defined in CLAUDE.md).
All temperatures in °C, loads in kW, flows in L/s.
"""

from __future__ import annotations

from dataclasses import dataclass

from calculations.constants import DEFAULT_BF, MIN_LEAVING_COIL_TEMP
from calculations.heat_loads import GlobalParams, RoomResults
from calculations.psychrometrics import (
    enthalpy_moist_air,
    find_adp,
    humidity_ratio_from_enthalpy_temp,
    off_coil_temp,
)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class DA09Inputs:
    """Inputs for a single DA09 room calculation."""
    room_id: str
    room_name: str
    zone: str

    # Room heat loads (kW)
    rsh: float   # Room Sensible Heat
    rlh: float   # Room Latent Heat

    # Outside air loads (kW)
    oash: float  # Outside Air Sensible Heat
    oalh: float  # Outside Air Latent Heat

    # Outside air flow and room conditions
    q_oa_ls: float      # Outside air volume flow (L/s)
    T_room: float       # Room dry bulb temperature (°C)
    omega_room: float   # Room humidity ratio (kg/kg)

    # Coil parameters
    bf: float = DEFAULT_BF   # Bypass factor (dimensionless)


@dataclass
class DA09Variant:
    """Results for one DA09 variant (with-OA or without-OA)."""
    eshf: float             # Effective Sensible Heat Factor
    adp: float | None       # Apparatus Dew Point (°C), None if no solution
    supply_air_ls: float | None  # Supply air flow (L/s), None if ADP invalid
    t_leaving_coil: float | None  # Off-coil dry bulb (°C), None if ADP invalid
    valid: bool             # False if ADP could not be solved (flag as N/A)


@dataclass
class DA09Results:
    """Full DA09 output for a single room — both with-OA and without-OA variants."""
    room_id: str
    room_name: str
    zone: str
    with_oa: DA09Variant
    without_oa: DA09Variant


# ---------------------------------------------------------------------------
# Calculation functions
# ---------------------------------------------------------------------------

def calc_eshf(
    rsh: float,
    rlh: float,
    oash: float,
    oalh: float,
    bf: float,
) -> float:
    """
    Effective Sensible Heat Factor (ESHF).

    Formula (AIRAH DA09 / CLAUDE.md):
        numerator   = RSH + BF × OASH
        denominator = (RSH + BF × OASH) + (RLH + BF × OALH)
        ESHF        = numerator / denominator

    Args:
        rsh:  Room Sensible Heat (kW)
        rlh:  Room Latent Heat (kW)
        oash: Outside Air Sensible Heat (kW)
        oalh: Outside Air Latent Heat (kW)
        bf:   Bypass factor (dimensionless)

    Returns:
        ESHF (dimensionless, 0–1). Returns 1.0 if denominator is zero
        (pure sensible load, no latent component).
    """
    effective_sensible = rsh + bf * oash
    effective_latent   = rlh + bf * oalh
    denominator = effective_sensible + effective_latent
    if denominator <= 0.0:
        return 1.0
    return effective_sensible / denominator


def calc_da09_supply_air(
    rsh: float,
    oash: float,
    bf: float,
    T_room: float,
    T_adp: float,
) -> float | None:
    """
    Supply air volume flow (L/s) per the DA09 method.

    Formula (AIRAH DA09 / CLAUDE.md):
        Q_supply = ((RSH + OASH × BF) / (1.2 × (T_room − T_adp) × (1 − BF))) × 1000

    Args:
        rsh:    Room Sensible Heat (kW)
        oash:   Outside Air Sensible Heat (kW)
        bf:     Bypass factor (dimensionless)
        T_room: Room dry bulb temperature (°C)
        T_adp:  Apparatus Dew Point temperature (°C)

    Returns:
        Supply air flow (L/s), or None if T_room ≈ T_adp (degenerate case).
    """
    dT = T_room - T_adp
    if abs(dT) < 1e-6:
        return None
    numerator = rsh + oash * bf
    denominator = 1.2 * dT * (1.0 - bf)
    return (numerator / denominator) * 1000.0


def _solve_variant(
    rsh: float,
    rlh: float,
    oash: float,
    oalh: float,
    bf: float,
    T_room: float,
    omega_room: float,
) -> DA09Variant:
    """
    Solve one DA09 variant (with or without OA loads) and return a DA09Variant.

    Internal helper — not part of the public API.
    """
    eshf = calc_eshf(rsh, rlh, oash, oalh, bf)
    adp = find_adp(T_room, omega_room, eshf)

    if adp is None:
        return DA09Variant(
            eshf=eshf,
            adp=None,
            supply_air_ls=None,
            t_leaving_coil=None,
            valid=False,
        )

    supply = calc_da09_supply_air(rsh, oash, bf, T_room, adp)
    t_coil = off_coil_temp(adp, bf, T_room)

    return DA09Variant(
        eshf=eshf,
        adp=adp,
        supply_air_ls=supply,
        t_leaving_coil=t_coil,
        valid=True,
    )


def calc_da09_room(inputs: DA09Inputs, params: GlobalParams) -> DA09Results:
    """
    Full DA09 calculation for a single room — both with-OA and without-OA variants.

    With-OA variant:
        Uses full ESHF including outside air contribution through bypass factor.
        This is the standard design case.

    Without-OA variant:
        Uses ESHF from room loads only (OASH=0, OALH=0).
        Used for internal-load-only comparison / checking.

    The room condition (T_room, ω_room) is taken from GlobalParams:
        T_room   = params.internal_setpoint
        ω_room   = params.internal_humidity_ratio

    Args:
        inputs: DA09Inputs dataclass for the room
        params: Project-level GlobalParams

    Returns:
        DA09Results with both variants populated
    """
    # with-OA variant (standard)
    with_oa = _solve_variant(
        rsh=inputs.rsh,
        rlh=inputs.rlh,
        oash=inputs.oash,
        oalh=inputs.oalh,
        bf=inputs.bf,
        T_room=inputs.T_room,
        omega_room=inputs.omega_room,
    )

    # without-OA variant (internal loads only)
    without_oa = _solve_variant(
        rsh=inputs.rsh,
        rlh=inputs.rlh,
        oash=0.0,
        oalh=0.0,
        bf=inputs.bf,
        T_room=inputs.T_room,
        omega_room=inputs.omega_room,
    )

    return DA09Results(
        room_id=inputs.room_id,
        room_name=inputs.room_name,
        zone=inputs.zone,
        with_oa=with_oa,
        without_oa=without_oa,
    )


def da09_inputs_from_room_results(
    room: RoomResults,
    params: GlobalParams,
) -> DA09Inputs:
    """
    Build a DA09Inputs from a RoomResults and GlobalParams.

    Derives the room humidity ratio from the enthalpy/temperature pair in
    GlobalParams using the psychrometric formula. The room condition is
    the internal design setpoint — not the actual supply or return air condition.

    Args:
        room:   Computed RoomResults from calc_room_totals
        params: Project-level GlobalParams

    Returns:
        DA09Inputs ready to pass to calc_da09_room
    """
    omega_room = params.internal_humidity_ratio

    return DA09Inputs(
        room_id=room.room_id,
        room_name=room.room_name,
        zone=room.zone,
        rsh=room.room_sensible_heat,
        rlh=room.room_latent_heat,
        oash=room.oa_sensible_load,
        oalh=room.oa_latent_load,
        q_oa_ls=room.q_oa_ls,
        T_room=params.internal_setpoint,
        omega_room=omega_room,
        bf=params.bypass_factor,
    )


def calc_da09_project(
    room_results: list[RoomResults],
    params: GlobalParams,
) -> list[DA09Results]:
    """
    Run DA09 calculations for all rooms in the project.

    Converts each RoomResults to DA09Inputs then calls calc_da09_room.

    Args:
        room_results: List of RoomResults from calc_room_totals (one per room)
        params:       Project-level GlobalParams

    Returns:
        List of DA09Results, one per room, in the same order as room_results.
    """
    results = []
    for room in room_results:
        inputs = da09_inputs_from_room_results(room, params)
        results.append(calc_da09_room(inputs, params))
    return results
