"""
Psychrometric functions for HVAC heat load calculations.

All temperatures in °C (dry bulb unless stated), pressures in kPa,
humidity ratios in kg water / kg dry air, enthalpies in kJ / kg dry air.

Formula sources:
  ASHRAE Fundamentals Handbook 2017, Chapter 1 — Psychrometrics
  AIRAH DA09 — Cooling and Dehumidification
"""

import math

from calculations.constants import MIN_LEAVING_COIL_TEMP

# Standard atmospheric pressure (kPa)
P_ATM_DEFAULT = 101.325

# ---------------------------------------------------------------------------
# ASHRAE saturation pressure correlation coefficients
# ---------------------------------------------------------------------------
# Over ice: valid -60 °C to 0 °C (Eq. 5, ASHRAE 2017 Ch.1)
_C1 = -5.6745359e+03
_C2 =  6.3925247
_C3 = -9.677843e-03
_C4 =  6.2215701e-07
_C5 =  2.0747825e-09
_C6 = -9.484024e-13
_C7 =  4.1635019

# Over liquid water: valid 0 °C to 200 °C (Eq. 6, ASHRAE 2017 Ch.1)
_C8  = -5.8002206e+03
_C9  =  1.3914993
_C10 = -4.8640239e-02
_C11 =  4.1764768e-05
_C12 = -1.4452093e-08
_C13 =  6.5459673


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def saturation_pressure(T_celsius: float) -> float:
    """
    Saturation vapour pressure of water (kPa) at a given dry bulb temperature.

    Uses the ASHRAE Handbook of Fundamentals 2017 Chapter 1 correlation:
      - T >= 0 °C (liquid water): Eq. 6, valid 0–200 °C
      - T <  0 °C (ice):         Eq. 5, valid -60–0 °C

    Both equations have the form:
        ln(Pws [Pa]) = Σ Ci · f(T_K)
    Result is converted from Pa to kPa.

    Args:
        T_celsius: Dry bulb temperature (°C)

    Returns:
        Saturation vapour pressure (kPa)
    """
    T_K = T_celsius + 273.15
    if T_celsius >= 0.0:
        ln_pws = (
            _C8 / T_K
            + _C9
            + _C10 * T_K
            + _C11 * T_K ** 2
            + _C12 * T_K ** 3
            + _C13 * math.log(T_K)
        )
    else:
        ln_pws = (
            _C1 / T_K
            + _C2
            + _C3 * T_K
            + _C4 * T_K ** 2
            + _C5 * T_K ** 3
            + _C6 * T_K ** 4
            + _C7 * math.log(T_K)
        )
    return math.exp(ln_pws) / 1000.0  # Pa → kPa


def humidity_ratio_from_rh(
    T_celsius: float, rh: float, P_atm: float = P_ATM_DEFAULT
) -> float:
    """
    Humidity ratio (kg/kg) from dry bulb temperature and relative humidity.

    Formula (ASHRAE Fundamentals 2017, Ch.1, Eq. 20 & 22):
        Pws = saturation_pressure(T_celsius)
        Pw  = rh · Pws                      [partial pressure of water vapour, kPa]
        ω   = 0.62198 · Pw / (P_atm − Pw)

    Args:
        T_celsius: Dry bulb temperature (°C)
        rh:        Relative humidity, dimensionless (0–1, where 1.0 = 100 %)
        P_atm:     Atmospheric pressure (kPa), default 101.325

    Returns:
        Humidity ratio (kg water / kg dry air)

    Raises:
        ValueError: if rh is outside [0, 1]
    """
    if not 0.0 <= rh <= 1.0:
        raise ValueError(f"Relative humidity must be in [0, 1], got {rh}")
    pws = saturation_pressure(T_celsius)
    pw = rh * pws
    return 0.62198 * pw / (P_atm - pw)


def enthalpy_moist_air(T_celsius: float, omega: float) -> float:
    """
    Specific enthalpy of moist air (kJ / kg dry air).

    Formula (ASHRAE Fundamentals 2017, Ch.1, Eq. 32):
        h = 1.006 · T + ω · (2501 + 1.86 · T)

    Where:
        1.006  kJ/kg·K  — specific heat of dry air
        2501   kJ/kg    — latent heat of vapourisation at 0 °C
        1.86   kJ/kg·K  — specific heat of water vapour

    Args:
        T_celsius: Dry bulb temperature (°C)
        omega:     Humidity ratio (kg/kg dry air)

    Returns:
        Specific enthalpy (kJ / kg dry air)
    """
    return 1.006 * T_celsius + omega * (2501.0 + 1.86 * T_celsius)


def wet_bulb_from_db_rh(
    T_db: float, rh: float, P_atm: float = P_ATM_DEFAULT
) -> float:
    """
    Wet bulb temperature (°C) from dry bulb temperature and relative humidity.

    Solves the ASHRAE psychrometric equation for T_wb by bisection:
        ω = ((2501 − 2.381·T_wb)·ω_sat(T_wb) − 1.006·(T_db − T_wb))
            / (2501 + 1.805·T_db − 4.186·T_wb)

    (ASHRAE Fundamentals 2017, Ch.1, Eq. 35 — sling psychrometer form)

    Finds T_wb ∈ [-40, T_db] such that the equation matches ω from (T_db, rh).

    Args:
        T_db:  Dry bulb temperature (°C)
        rh:    Relative humidity (0–1)
        P_atm: Atmospheric pressure (kPa), default 101.325

    Returns:
        Wet bulb temperature (°C)
    """
    omega_target = humidity_ratio_from_rh(T_db, rh, P_atm)

    def _omega_from_wb(T_wb: float) -> float:
        omega_wb = _omega_sat(T_wb, P_atm)
        num = (2501.0 - 2.381 * T_wb) * omega_wb - 1.006 * (T_db - T_wb)
        den = 2501.0 + 1.805 * T_db - 4.186 * T_wb
        return num / den

    lo, hi = -40.0, T_db
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if _omega_from_wb(mid) < omega_target:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-7:
            break
    return (lo + hi) / 2.0


def humidity_ratio_from_enthalpy_temp(h: float, T: float) -> float:
    """
    Humidity ratio (kg/kg) from specific enthalpy and dry bulb temperature.

    Rearrangement of enthalpy_moist_air():
        h = 1.006·T + ω·(2501 + 1.86·T)
        ω = (h − 1.006·T) / (2501 + 1.86·T)

    Args:
        h: Specific enthalpy (kJ / kg dry air)
        T: Dry bulb temperature (°C)

    Returns:
        Humidity ratio (kg water / kg dry air)
    """
    return (h - 1.006 * T) / (2501.0 + 1.86 * T)


def find_adp(
    T_room: float,
    omega_room: float,
    eshf: float,
    P_atm: float = P_ATM_DEFAULT,
) -> float | None:
    """
    Apparatus Dew Point (ADP) temperature (°C) for DA09 coil analysis.

    The ESHF line runs from the room condition (T_room, ω_room) toward the
    saturation curve; ADP is the intersection point.

    Method — slope in (h, ω) space (Carrier/ASHRAE psychrometric chart):
        dh/dω = (2501 − 2381·ESHF) / ESHF  [kJ/kg per kg/kg]

    Bisects over T_adp ∈ [-5, T_room − 0.5] to find the temperature on the
    saturation curve that lies on the ESHF line from the room condition:
        h_sat(T_adp) = h_room + slope · (ω_sat(T_adp) − ω_room)

    Args:
        T_room:     Room dry bulb temperature (°C)
        omega_room: Room humidity ratio (kg/kg dry air)
        eshf:       Effective Sensible Heat Factor (dimensionless, 0–1)
        P_atm:      Atmospheric pressure (kPa), default 101.325

    Returns:
        ADP temperature (°C), or None if no valid solution exists
        (ESHF ≥ 0.995, ESHF ≤ 0, or room condition already near saturation).
    """
    if not 0.0 < eshf < 0.995:
        return None

    # Slope of the ESHF process line in (T, ω) space, derived from the ESHF definition:
    #   ESHF = Cp_air·ΔT / (Cp_air·ΔT + L_water·Δω)
    # Rearranging:  Δω/ΔT = Cp_air·(1−ESHF) / (L_water·ESHF)
    # Using Cp_air=1.006 kJ/kg·K, L_water=2501 kJ/kg (latent heat at 0 °C)
    slope = 1.006 * (1.0 - eshf) / (2501.0 * eshf)  # kg/kg per °C

    def _residual(T_adp: float) -> float:
        # ADP must lie on the saturation curve AND on the ESHF line from room conditions.
        # ESHF line: ω_line = ω_room − slope·(T_room − T_adp)
        omega_adp_sat = _omega_sat(T_adp, P_atm)
        omega_adp_line = omega_room - slope * (T_room - T_adp)
        return omega_adp_sat - omega_adp_line

    lo, hi = -5.0, T_room - 0.5
    f_lo = _residual(lo)
    f_hi = _residual(hi)

    if f_lo * f_hi > 0.0:
        # No sign change in range — no intersection found
        return None

    for _ in range(60):
        mid = (lo + hi) / 2.0
        f_mid = _residual(mid)
        if f_lo * f_mid <= 0.0:
            hi = mid
            f_hi = f_mid
        else:
            lo = mid
            f_lo = f_mid
        if hi - lo < 1e-7:
            break

    adp = (lo + hi) / 2.0
    if adp < -5.0 or adp >= T_room:
        return None
    return adp


def off_coil_temp(T_adp: float, BF: float, T_room: float) -> float:
    """
    Off-coil (leaving coil) dry bulb temperature (°C).

    The off-coil condition is a mix of fully-conditioned air at ADP and room
    air that bypasses the coil, weighted by the bypass factor BF.

    Formula (AIRAH DA09):
        T_off_coil = T_adp + BF · (T_room − T_adp)

    Enforces a minimum of MIN_LEAVING_COIL_TEMP (from constants) to prevent
    physically unrealistic sub-dew-point supply conditions.

    Args:
        T_adp:  Apparatus Dew Point temperature (°C)
        BF:     Bypass factor (dimensionless, typically 0.05–0.20)
        T_room: Room dry bulb temperature (°C)

    Returns:
        Off-coil dry bulb temperature (°C), ≥ MIN_LEAVING_COIL_TEMP
    """
    t = T_adp + BF * (T_room - T_adp)
    return max(MIN_LEAVING_COIL_TEMP, t)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _omega_sat(T_celsius: float, P_atm: float = P_ATM_DEFAULT) -> float:
    """
    Saturation humidity ratio (kg/kg) at a given dry bulb temperature.

    Formula: ω_sat = 0.62198 · Pws / (P_atm − Pws)
    """
    pws = saturation_pressure(T_celsius)
    return 0.62198 * pws / (P_atm - pws)
