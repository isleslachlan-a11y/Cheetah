"""
Unit tests for calculations/psychrometrics.py.

Validation targets (±2% per CLAUDE.md):
  - enthalpy_moist_air(23, 0.0087) ≈ 45.37 kJ/kg  (P03 internal design condition)
  - enthalpy_moist_air(32, 0.01794) ≈ 78.09 kJ/kg  (P03 summer design condition)
"""

import pytest

from calculations.constants import MIN_LEAVING_COIL_TEMP
from calculations.psychrometrics import (
    enthalpy_moist_air,
    find_adp,
    humidity_ratio_from_enthalpy_temp,
    humidity_ratio_from_rh,
    off_coil_temp,
    saturation_pressure,
    wet_bulb_from_db_rh,
)


class TestSaturationPressure:
    def test_at_0_celsius(self):
        # Known value: 0.6113 kPa at 0 °C (triple point of water)
        assert saturation_pressure(0) == pytest.approx(0.6113, rel=0.01)

    def test_at_20_celsius(self):
        # Known value: ~2.338 kPa at 20 °C
        assert saturation_pressure(20) == pytest.approx(2.338, rel=0.01)

    def test_at_23_celsius(self):
        # Known value: ~2.809 kPa at 23 °C
        assert saturation_pressure(23) == pytest.approx(2.809, rel=0.01)

    def test_at_34_celsius(self):
        # Brisbane summer DB: ~5.325 kPa at 34 °C
        assert saturation_pressure(34) == pytest.approx(5.325, rel=0.01)

    def test_below_zero_ice_branch(self):
        # Known value: ~0.2599 kPa at -10 °C (ice branch)
        assert saturation_pressure(-10) == pytest.approx(0.2599, rel=0.02)

    def test_monotonically_increasing(self):
        temps = [0, 10, 20, 30, 40]
        pressures = [saturation_pressure(t) for t in temps]
        assert pressures == sorted(pressures)

    def test_continuity_at_zero(self):
        # Both branches should agree at 0 °C (within 1 %)
        assert saturation_pressure(0.0) == pytest.approx(saturation_pressure(-0.001), rel=0.01)


class TestHumidityRatioFromRH:
    def test_saturated_air_23c(self):
        # At 100 % RH, 23 °C: ω ≈ 0.01776 kg/kg
        omega = humidity_ratio_from_rh(23, 1.0)
        assert omega == pytest.approx(0.01776, rel=0.01)

    def test_internal_design_condition(self):
        # ω = 0.0087 kg/kg corresponds to ~49 % RH at 23 °C
        omega = humidity_ratio_from_rh(23, 0.49)
        assert omega == pytest.approx(0.0087, abs=0.0005)

    def test_dry_air_zero_humidity(self):
        assert humidity_ratio_from_rh(20, 0.0) == pytest.approx(0.0, abs=1e-9)

    def test_increases_with_rh(self):
        assert humidity_ratio_from_rh(25, 0.8) > humidity_ratio_from_rh(25, 0.5)

    def test_increases_with_temperature_at_same_rh(self):
        assert humidity_ratio_from_rh(30, 0.5) > humidity_ratio_from_rh(20, 0.5)

    def test_invalid_rh_above_one_raises(self):
        with pytest.raises(ValueError):
            humidity_ratio_from_rh(20, 1.5)

    def test_invalid_rh_negative_raises(self):
        with pytest.raises(ValueError):
            humidity_ratio_from_rh(20, -0.1)


class TestEnthalpyMoistAir:
    def test_p03_internal_design_condition(self):
        """P03 internal design: T=23 °C, ω=0.0087 → h ≈ 45.37 kJ/kg."""
        h = enthalpy_moist_air(23, 0.0087)
        assert h == pytest.approx(45.37, abs=0.5)

    def test_p03_summer_design_condition(self):
        """P03 summer design: T=32 °C, ω=0.01794 → h ≈ 78.09 kJ/kg."""
        h = enthalpy_moist_air(32, 0.01794)
        assert h == pytest.approx(78.09, abs=0.5)

    def test_dry_air_at_zero(self):
        # h = 1.006*0 + 0*(2501 + 0) = 0
        assert enthalpy_moist_air(0, 0.0) == pytest.approx(0.0, abs=0.01)

    def test_increases_with_temperature(self):
        omega = 0.0087
        assert enthalpy_moist_air(30, omega) > enthalpy_moist_air(20, omega)

    def test_increases_with_humidity_ratio(self):
        assert enthalpy_moist_air(23, 0.015) > enthalpy_moist_air(23, 0.010)

    def test_formula_correctness(self):
        # Direct formula check: h = 1.006*T + ω*(2501 + 1.86*T)
        T, omega = 15.0, 0.010
        expected = 1.006 * 15.0 + 0.010 * (2501.0 + 1.86 * 15.0)
        assert enthalpy_moist_air(T, omega) == pytest.approx(expected, rel=1e-6)


class TestWetBulbFromDbRh:
    def test_saturated_air_wb_equals_db(self):
        """At 100 % RH, wet bulb must equal dry bulb."""
        wb = wet_bulb_from_db_rh(23, 1.0)
        assert wb == pytest.approx(23.0, abs=0.05)

    def test_wb_always_leq_db(self):
        for rh in [0.3, 0.5, 0.7, 0.9]:
            wb = wet_bulb_from_db_rh(25, rh)
            assert wb <= 25.0 + 1e-6

    def test_wb_increases_with_rh(self):
        """Higher RH → wet bulb closer to dry bulb."""
        wb_low = wet_bulb_from_db_rh(25, 0.4)
        wb_high = wet_bulb_from_db_rh(25, 0.8)
        assert wb_high > wb_low

    def test_typical_summer_range(self):
        """At T_db=34 °C, 60 % RH, wet bulb should be in a plausible range."""
        wb = wet_bulb_from_db_rh(34, 0.60)
        assert 22.0 < wb < 30.0

    def test_roundtrip_via_humidity_ratio(self):
        """
        If we compute ω from (T_db, rh) and then wet bulb, feeding T_wb back
        into the psychrometric equation should recover ω within tolerance.
        """
        T_db, rh = 26.0, 0.55
        omega = humidity_ratio_from_rh(T_db, rh)
        T_wb = wet_bulb_from_db_rh(T_db, rh)
        # Use the psychrometric equation to recover ω from T_wb
        from calculations.psychrometrics import _omega_sat
        omega_wb = _omega_sat(T_wb)
        omega_recovered = (
            (2501.0 - 2.381 * T_wb) * omega_wb - 1.006 * (T_db - T_wb)
        ) / (2501.0 + 1.805 * T_db - 4.186 * T_wb)
        assert omega_recovered == pytest.approx(omega, abs=1e-5)


class TestHumidityRatioFromEnthalpyTemp:
    def test_roundtrip_with_enthalpy_moist_air(self):
        """Should be the exact inverse of enthalpy_moist_air."""
        T, omega = 23.0, 0.0087
        h = enthalpy_moist_air(T, omega)
        omega_recovered = humidity_ratio_from_enthalpy_temp(h, T)
        assert omega_recovered == pytest.approx(omega, rel=1e-6)

    def test_summer_design_roundtrip(self):
        T, omega = 32.0, 0.01794
        h = enthalpy_moist_air(T, omega)
        assert humidity_ratio_from_enthalpy_temp(h, T) == pytest.approx(omega, rel=1e-5)

    def test_zero_enthalpy_at_zero(self):
        # ω at h=0, T=0 should be 0
        assert humidity_ratio_from_enthalpy_temp(0.0, 0.0) == pytest.approx(0.0, abs=1e-9)


class TestFindADP:
    def test_typical_hvac_eshf_08(self):
        """ESHF=0.8, room at 23 °C / 0.0087 kg/kg → ADP in physically valid range."""
        adp = find_adp(T_room=23.0, omega_room=0.0087, eshf=0.8)
        assert adp is not None
        assert 5.0 < adp < 20.0

    def test_adp_below_room_temperature(self):
        """ADP is always below room dry bulb temperature."""
        adp = find_adp(23.0, 0.0087, eshf=0.75)
        assert adp is not None
        assert adp < 23.0

    def test_lower_eshf_gives_lower_adp(self):
        """
        Lower ESHF (more latent load) → steeper ESHF line → lower ADP
        (coil must work harder to dehumidify).
        """
        adp_08 = find_adp(23.0, 0.0087, eshf=0.8)
        adp_07 = find_adp(23.0, 0.0087, eshf=0.7)
        assert adp_08 is not None and adp_07 is not None
        assert adp_07 < adp_08

    def test_eshf_at_unity_returns_none(self):
        """ESHF >= 0.995 → no dehumidification needed → no ADP solution."""
        assert find_adp(23.0, 0.0087, eshf=0.999) is None
        assert find_adp(23.0, 0.0087, eshf=1.0) is None

    def test_eshf_zero_returns_none(self):
        assert find_adp(23.0, 0.0087, eshf=0.0) is None

    def test_adp_on_saturation_curve(self):
        """
        ADP must satisfy two conditions simultaneously:
          1. It lies on the saturation curve: ω_adp = ω_sat(T_adp)
          2. It lies on the ESHF line from room conditions:
             ω_adp = ω_room − slope·(T_room − T_adp)
             where slope = Cp_air·(1−ESHF) / (L_water·ESHF)
        """
        from calculations.psychrometrics import _omega_sat
        T_room, omega_room, eshf = 23.0, 0.0087, 0.8
        adp = find_adp(T_room, omega_room, eshf)
        assert adp is not None

        slope = 1.006 * (1.0 - eshf) / (2501.0 * eshf)
        omega_adp_sat = _omega_sat(adp)
        omega_on_line = omega_room - slope * (T_room - adp)
        assert omega_adp_sat == pytest.approx(omega_on_line, abs=1e-4)


class TestOffCoilTemp:
    def test_basic_formula(self):
        """T_off_coil = T_adp + BF*(T_room - T_adp)."""
        t = off_coil_temp(T_adp=10.0, BF=0.15, T_room=23.0)
        expected = 10.0 + 0.15 * (23.0 - 10.0)
        assert t == pytest.approx(expected, abs=0.001)

    def test_minimum_temperature_enforced(self):
        """Result must never fall below MIN_LEAVING_COIL_TEMP."""
        t = off_coil_temp(T_adp=5.0, BF=0.05, T_room=23.0)
        assert t >= MIN_LEAVING_COIL_TEMP

    def test_minimum_exactly_at_floor(self):
        """When formula gives exactly MIN_LEAVING_COIL_TEMP, no change."""
        t = off_coil_temp(T_adp=MIN_LEAVING_COIL_TEMP, BF=0.0, T_room=23.0)
        assert t == pytest.approx(MIN_LEAVING_COIL_TEMP, abs=0.001)

    def test_zero_bypass_equals_adp(self):
        """BF=0 → off-coil is ADP (or floor if ADP is below it)."""
        adp = 12.0
        t = off_coil_temp(T_adp=adp, BF=0.0, T_room=23.0)
        assert t == pytest.approx(max(MIN_LEAVING_COIL_TEMP, adp), abs=0.001)

    def test_full_bypass_equals_room(self):
        """BF=1 → no cooling occurs, off-coil equals room temperature."""
        t = off_coil_temp(T_adp=10.0, BF=1.0, T_room=23.0)
        assert t == pytest.approx(23.0, abs=0.001)

    def test_consistent_with_adp_from_find_adp(self):
        """Integration: off_coil_temp using a find_adp result stays in valid range."""
        adp = find_adp(23.0, 0.0087, eshf=0.8)
        assert adp is not None
        t = off_coil_temp(adp, BF=0.15, T_room=23.0)
        assert MIN_LEAVING_COIL_TEMP <= t < 23.0
