"""
Unit tests for calculations/heat_loads.py.

Two categories:
  1. Formula-level tests — test each calc_* function with exact hand-calculated values.
  2. Integration tests — test calc_room_totals and calc_project_summary with a
     fully-specified synthetic room and an approximate P03 validation.

P03 validation target (from CLAUDE.md):
  Total Sensible ≈ 19.3 kW, Total Latent ≈ 6.9 kW, Total Chiller ≈ 52.5 kW
  (project totals; the Open Workspace room alone: RSH ≈ 16.24 kW, RLH ≈ 3.20 kW)
"""

import pytest

from calculations.heat_loads import (
    GlobalParams,
    GlazingFace,
    RoomInputs,
    WallSpec,
    calc_equipment_gain,
    calc_glazing_area,
    calc_glazing_heat_loss,
    calc_infiltration,
    calc_lighting_gain,
    calc_occupant_gains,
    calc_outside_air_loads,
    calc_project_summary,
    calc_room_totals,
    calc_roof_heat_gain,
    calc_roof_heat_loss,
    calc_solar_gain,
    calc_supply_air_flow,
    calc_wall_area,
    calc_wall_heat_gain,
    calc_wall_heat_loss,
)
from calculations.constants import RHO_AIR, CP_AIR, L_WATER, CHW_DELTA_T


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def brisbane_params() -> GlobalParams:
    """Approximate Brisbane design conditions (AIRAH DA09)."""
    return GlobalParams(
        location="Brisbane",
        internal_setpoint=23.0,
        summer_db=34.0,
        summer_wb=26.0,
        summer_enthalpy=82.5,
        summer_humidity_ratio=0.0195,
        winter_db=5.0,
        winter_enthalpy=17.2,
        winter_humidity_ratio=0.004,
        internal_humidity_ratio=0.0087,
        warmup_factor=0.10,
        bypass_factor=0.15,
        t_off_coil=12.0,
    )


@pytest.fixture
def simple_room() -> RoomInputs:
    """
    Minimal room with no glazing, no walls, no roof — only people/lights/equipment
    and infiltration. All outputs are computable by hand.

    Area=100 m², Height=3 m, 10 people.
    """
    return RoomInputs(
        room_id="test-simple",
        room_name="Simple Room",
        zone="Level 1",
        length=10.0,
        width=10.0,
        area=100.0,
        height=3.0,
        n_people=10,
        fresh_air_per_person=10.0,
        occupant_sensible_w=120.0,
        occupant_latent_w=120.0,
        glazing=[],
        walls=[],
        roof_area=0.0,
        u_roof_down=0.0,
        u_roof_up=0.0,
        ach=0.5,
        equipment_w_per_person=120.0,
        lighting_w_m2=10.0,
    )


# ---------------------------------------------------------------------------
# Formula unit tests
# ---------------------------------------------------------------------------

class TestCalcGlazingArea:
    def test_basic(self):
        assert calc_glazing_area(5.0, 2.0) == pytest.approx(10.0)

    def test_square(self):
        assert calc_glazing_area(3.0, 3.0) == pytest.approx(9.0)

    def test_zero_height(self):
        assert calc_glazing_area(5.0, 0.0) == pytest.approx(0.0)


class TestCalcSolarGain:
    def test_solar_only(self):
        # 430 W/m² × 10 m² × 0.87 SHGC / 1000 = 3.741 kW (u_window=0 → no conduction)
        assert calc_solar_gain(10.0, 430.0, 0.87, 32.0, 23.0, 0.0) == pytest.approx(3.741, rel=1e-4)

    def test_conduction_only(self):
        # solar=0, u_window=5.0, ΔT=(32-23)=9 K → 10 × 5.0 × 9 / 1000 = 0.45 kW
        assert calc_solar_gain(10.0, 0.0, 0.0, 32.0, 23.0, 5.0) == pytest.approx(0.45, rel=1e-4)

    def test_combined(self):
        # solar: 430×10×0.87/1000 = 3.741 kW
        # cond:  10×5.0×9/1000   = 0.45 kW
        assert calc_solar_gain(10.0, 430.0, 0.87, 32.0, 23.0, 5.0) == pytest.approx(4.191, rel=1e-4)

    def test_units_kw(self):
        # 1000 W/m² × 1 m² × 1.0 SHGC = 1.0 kW (u_window=0 → no conduction)
        assert calc_solar_gain(1.0, 1000.0, 1.0, 32.0, 23.0, 0.0) == pytest.approx(1.0)


class TestCalcGlazingHeatLoss:
    def test_basic(self):
        # 5.8 W/m²K × 10 m² × (23 − 5) K / 1000 = 1.044 kW
        assert calc_glazing_heat_loss(10.0, 5.8, 23.0, 5.0) == pytest.approx(1.044)

    def test_zero_u_value(self):
        assert calc_glazing_heat_loss(10.0, 0.0, 23.0, 5.0) == pytest.approx(0.0)


class TestCalcWallArea:
    def test_basic(self):
        # 10 m × 3 m − 5 m² = 25 m²
        assert calc_wall_area(10.0, 3.0, 5.0) == pytest.approx(25.0)

    def test_no_glazing(self):
        assert calc_wall_area(10.0, 3.0, 0.0) == pytest.approx(30.0)

    def test_floor_at_zero(self):
        # Glazing larger than wall should not give negative area
        assert calc_wall_area(2.0, 2.0, 10.0) == pytest.approx(0.0)


class TestCalcWallHeatGain:
    def test_basic(self):
        # 0.35 W/m²K × 25 m² × 11 K / 1000 = 0.09625 kW
        assert calc_wall_heat_gain(25.0, 0.35, 11.0) == pytest.approx(0.09625)

    def test_zero_area(self):
        assert calc_wall_heat_gain(0.0, 0.35, 11.0) == pytest.approx(0.0)


class TestCalcWallHeatLoss:
    def test_basic(self):
        # 0.35 × 25 m² × 18 K / 1000 = 0.1575 kW
        assert calc_wall_heat_loss(25.0, 0.35, 18.0) == pytest.approx(0.1575)


class TestCalcRoofHeatGain:
    def test_basic(self):
        # 0.3 W/m²K × 100 m² × 11 K / 1000 = 0.33 kW
        assert calc_roof_heat_gain(100.0, 0.3, 11.0) == pytest.approx(0.33)

    def test_zero_area(self):
        assert calc_roof_heat_gain(0.0, 0.3, 11.0) == pytest.approx(0.0)


class TestCalcRoofHeatLoss:
    def test_basic(self):
        # 0.3 × 100 m² × 18 K / 1000 = 0.54 kW
        assert calc_roof_heat_loss(100.0, 0.3, 18.0) == pytest.approx(0.54)


class TestCalcInfiltration:
    def test_sensible_gain(self):
        # Volume=300 m³, ACH=0.5, dT_summer=11°C
        # Q_inf = 0.5*300/3600 = 0.04167 m³/s
        # Sensible = 1.2 * 1.005 * 0.04167 * 11 = 0.5534 kW
        result = calc_infiltration(300.0, 0.5, 11.0, 18.0, 0.0108)
        assert result["sensible_gain"] == pytest.approx(
            RHO_AIR * CP_AIR * (0.5 * 300 / 3600) * 11.0, rel=1e-5
        )

    def test_latent_gain(self):
        # Latent = 0.8 × ACH × volume × Δω = 0.8 × 0.5 × 300 × 0.0108 = 1.296 kW
        result = calc_infiltration(300.0, 0.5, 11.0, 18.0, 0.0108)
        assert result["latent_gain"] == pytest.approx(0.8 * 0.5 * 300.0 * 0.0108, rel=1e-5)

    def test_heat_loss(self):
        # Q_inf = 0.04167, dT_winter=18°C
        # Loss = 1.2 * 1.005 * 0.04167 * 18 = 0.9055 kW
        result = calc_infiltration(300.0, 0.5, 11.0, 18.0, 0.0108)
        assert result["heat_loss"] == pytest.approx(
            RHO_AIR * CP_AIR * (0.5 * 300 / 3600) * 18.0, rel=1e-5
        )

    def test_zero_ach(self):
        result = calc_infiltration(300.0, 0.0, 11.0, 18.0, 0.0108)
        assert result["sensible_gain"] == pytest.approx(0.0)
        assert result["latent_gain"] == pytest.approx(0.0)
        assert result["heat_loss"] == pytest.approx(0.0)


class TestCalcOccupantGains:
    def test_commercial_defaults(self):
        # 10 people × 120 W / 1000 = 1.2 kW each
        result = calc_occupant_gains(10, 120.0, 120.0)
        assert result["sensible_gain"] == pytest.approx(1.2)
        assert result["latent_gain"] == pytest.approx(1.2)

    def test_zero_people(self):
        result = calc_occupant_gains(0, 120.0, 120.0)
        assert result["sensible_gain"] == pytest.approx(0.0)
        assert result["latent_gain"] == pytest.approx(0.0)

    def test_asymmetric_loads(self):
        result = calc_occupant_gains(5, 100.0, 80.0)
        assert result["sensible_gain"] == pytest.approx(0.5)
        assert result["latent_gain"] == pytest.approx(0.4)


class TestCalcEquipmentGain:
    def test_basic(self):
        # 10 people × 120 W / 1000 = 1.2 kW
        assert calc_equipment_gain(10, 120.0) == pytest.approx(1.2)

    def test_zero_people(self):
        assert calc_equipment_gain(0, 120.0) == pytest.approx(0.0)


class TestCalcLightingGain:
    def test_basic(self):
        # 100 m² × 10 W/m² / 1000 = 1.0 kW
        assert calc_lighting_gain(100.0, 10.0) == pytest.approx(1.0)

    def test_zero_area(self):
        assert calc_lighting_gain(0.0, 10.0) == pytest.approx(0.0)


class TestCalcOutsideAirLoads:
    def test_total_dominates_sensible_in_humid_climate(self):
        """Brisbane summer — total OA load should exceed sensible component."""
        result = calc_outside_air_loads(
            q_oa_ls=150.0,
            h_outside=82.5,
            h_inside=45.27,
            omega_outside=0.0195,
            omega_inside=0.0087,
            summer_db=34.0,
            internal_setpoint=23.0,
        )
        assert result["total"] > result["sensible"]
        assert result["latent"] > 0.0

    def test_energy_balance(self):
        """total = sensible + latent (by construction)."""
        result = calc_outside_air_loads(
            q_oa_ls=100.0,
            h_outside=82.5,
            h_inside=45.27,
            omega_outside=0.0195,
            omega_inside=0.0087,
            summer_db=34.0,
            internal_setpoint=23.0,
        )
        assert result["total"] == pytest.approx(
            result["sensible"] + result["latent"], abs=1e-6
        )

    def test_sensible_formula(self):
        # Sensible = ρ × Cp × Q_m3s × ΔT
        q_ls = 100.0
        T_out, T_in = 34.0, 23.0
        result = calc_outside_air_loads(q_ls, 82.5, 45.27, 0.0195, 0.0087, T_out, T_in)
        expected_sensible = RHO_AIR * CP_AIR * (q_ls / 1000) * (T_out - T_in)
        assert result["sensible"] == pytest.approx(expected_sensible, rel=1e-6)


class TestCalcSupplyAirFlow:
    def test_basic(self):
        # RSH=5 kW, T_room=23, T_off_coil=12 → dT=11
        # Q = (5 / (1.2 * 1.005 * 11)) * 1000 = 377.6 L/s
        expected = (5.0 / (1.2 * 1.005 * 11.0)) * 1000.0
        assert calc_supply_air_flow(5.0, 23.0, 12.0) == pytest.approx(expected, rel=1e-5)

    def test_larger_load_gives_more_flow(self):
        assert calc_supply_air_flow(10.0, 23.0, 12.0) > calc_supply_air_flow(5.0, 23.0, 12.0)

    def test_zero_delta_t_returns_zero(self):
        assert calc_supply_air_flow(5.0, 12.0, 12.0) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Integration: simple room with fully known hand-calculated outputs
# ---------------------------------------------------------------------------

class TestCalcRoomTotalsSimple:
    """
    Simple room: no glazing, no walls, no roof.
    Area=100m², Height=3m, 10 people.
    Brisbane design conditions (ΔT_summer=11°C, ΔT_winter=18°C, Δω=0.0108 kg/kg).

    Expected (hand-calculated):
      Occupant sensible:     10 × 120/1000         = 1.2000 kW
      Occupant latent:       10 × 120/1000         = 1.2000 kW
      Lighting:             100 × 10/1000          = 1.0000 kW
      Equipment:             10 × 120/1000         = 1.2000 kW
      Infiltration Q:        0.5 × 300/3600        = 0.04167 m³/s
        Sensible:   1.2 × 1.005 × 0.04167 × 11    = 0.5534 kW
        Latent:     1.2 × 2450 × 0.04167 × 0.0108 = 1.3237 kW
      RSH = 1.2 + 1.0 + 1.2 + 0.5534             = 3.9534 kW
      RLH = 1.2 + 1.3237                          = 2.5237 kW
      Total = 6.4771 kW
    """

    def test_rsh(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        q_inf = 0.5 * 300.0 / 3600.0
        expected_rsh = (
            10 * 120 / 1000          # occupant sensible
            + 100 * 10 / 1000        # lighting
            + 10 * 120 / 1000        # equipment
            + RHO_AIR * CP_AIR * q_inf * 11.0  # infiltration sensible
        )
        assert result.room_sensible_heat == pytest.approx(expected_rsh, rel=1e-4)

    def test_rlh(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        expected_rlh = (
            10 * 120 / 1000                    # occupant latent
            + 0.8 * 0.5 * 300.0 * 0.0108      # infiltration latent (new formula)
        )
        assert result.room_latent_heat == pytest.approx(expected_rlh, rel=1e-4)

    def test_total_equals_rsh_plus_rlh(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        assert result.room_total_heat == pytest.approx(
            result.room_sensible_heat + result.room_latent_heat, rel=1e-6
        )

    def test_rshf(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        expected_rshf = result.room_sensible_heat / result.room_total_heat
        assert result.rshf == pytest.approx(expected_rshf, rel=1e-6)

    def test_supply_air_flow_positive(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        assert result.supply_air_flow > 0.0

    def test_oa_energy_balance(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        assert result.oa_total_load == pytest.approx(
            result.oa_sensible_load + result.oa_latent_load, abs=1e-6
        )

    def test_conditioned_volume(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        assert result.conditioned_volume == pytest.approx(100.0 * 3.0)

    def test_q_oa_ls(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        assert result.q_oa_ls == pytest.approx(10 * 10.0)  # 10 people × 10 L/s


class TestCalcRoomTotalsWithGlazing:
    """Room with a single E-facing glazing face. Verifies solar and glazing loss."""

    @pytest.fixture
    def glazed_room(self) -> RoomInputs:
        return RoomInputs(
            room_id="test-glazed",
            room_name="Glazed Room",
            zone="Level 1",
            length=0.0, width=0.0,
            area=50.0, height=3.0,
            n_people=0,
            fresh_air_per_person=10.0,
            occupant_sensible_w=120.0,
            occupant_latent_w=120.0,
            glazing=[
                GlazingFace(orientation="E", length=10.0, height=2.0,
                            u_window=5.8, shgc=0.87)
            ],
            walls=[WallSpec(length=10.0, height=3.0, u_wall=0.35)],
            roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=120.0, lighting_w_m2=0.0,
        )

    def test_glazing_area(self, glazed_room, brisbane_params):
        result = calc_room_totals(glazed_room, brisbane_params, {"E": 430.0})
        assert result.total_glazing_area == pytest.approx(20.0)  # 10×2

    def test_solar_gain(self, glazed_room, brisbane_params):
        # solar:      430 × 20 × 0.87 / 1000          = 7.482 kW
        # conduction: 20 × 5.8 × (34−23) / 1000       = 1.276 kW
        # total:                                         = 8.758 kW
        result = calc_room_totals(glazed_room, brisbane_params, {"E": 430.0})
        assert result.solar_heat_gain == pytest.approx(8.758, rel=1e-4)

    def test_glazing_loss(self, glazed_room, brisbane_params):
        # 5.8 × 20 m² × 18 K / 1000 = 2.088 kW
        result = calc_room_totals(glazed_room, brisbane_params, {"E": 430.0})
        assert result.glazing_heat_loss == pytest.approx(2.088, rel=1e-4)

    def test_net_wall_area(self, glazed_room, brisbane_params):
        # Gross wall = 10×3 = 30 m², minus glazing 20 m² = 10 m²
        result = calc_room_totals(glazed_room, brisbane_params, {"E": 430.0})
        assert result.net_wall_area == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Integration: approximate P03 Open Workspace validation
# ---------------------------------------------------------------------------

class TestP03OpenWorkspaceApproximate:
    """
    Approximate validation against P03 Architectural Office — Open Workspace.

    Given:  Area=141 m², Height=2.7 m, 15 people, E-facing glazing 22.5 m²
    Target: RSH ≈ 16.24 kW, RLH ≈ 3.20 kW, Total ≈ 19.44 kW  (±15 %)

    Tolerance is loose because unspecified inputs (wall areas, U-values, roof)
    are assumed. Exact validation requires the full P03 dataset.
    Uses Brisbane design conditions and approximate AIRAH solar gain for E face.
    """

    @pytest.fixture
    def p03_room(self) -> RoomInputs:
        # Glazing: 22.5 m² E-facing. Decompose as 15 m × 1.5 m.
        return RoomInputs(
            room_id="p03-open",
            room_name="Open Workspace",
            zone="Level 1",
            length=0.0, width=0.0,
            area=141.0, height=2.7,
            n_people=15,
            fresh_air_per_person=10.0,
            occupant_sensible_w=120.0,
            occupant_latent_w=120.0,
            glazing=[
                GlazingFace(orientation="E", length=15.0, height=1.5,
                            u_window=5.8, shgc=0.87)
            ],
            walls=[WallSpec(length=15.0, height=2.7, u_wall=0.35)],
            roof_area=141.0,
            u_roof_down=0.35,
            u_roof_up=0.35,
            ach=0.5,
            equipment_w_per_person=120.0,
            lighting_w_m2=10.0,
        )

    def test_rsh_approximate(self, p03_room, brisbane_params):
        result = calc_room_totals(p03_room, brisbane_params, {"E": 430.0})
        assert result.room_sensible_heat == pytest.approx(16.24, rel=0.15)

    def test_rlh_approximate(self, p03_room, brisbane_params):
        result = calc_room_totals(p03_room, brisbane_params, {"E": 430.0})
        assert result.room_latent_heat == pytest.approx(3.20, rel=0.20)

    def test_total_approximate(self, p03_room, brisbane_params):
        result = calc_room_totals(p03_room, brisbane_params, {"E": 430.0})
        assert result.room_total_heat == pytest.approx(19.44, rel=0.15)

    def test_occupant_components(self, p03_room, brisbane_params):
        result = calc_room_totals(p03_room, brisbane_params, {"E": 430.0})
        assert result.occupant_sensible_gain == pytest.approx(15 * 120 / 1000)
        assert result.occupant_latent_gain == pytest.approx(15 * 120 / 1000)

    def test_lighting_component(self, p03_room, brisbane_params):
        result = calc_room_totals(p03_room, brisbane_params, {"E": 430.0})
        assert result.lighting_gain == pytest.approx(141.0 * 10 / 1000)

    def test_rshf_above_half(self, p03_room, brisbane_params):
        """Sensible-dominated office should have RSHF > 0.5."""
        result = calc_room_totals(p03_room, brisbane_params, {"E": 430.0})
        assert result.rshf > 0.5


# ---------------------------------------------------------------------------
# Project summary
# ---------------------------------------------------------------------------

class TestCalcProjectSummary:
    def test_totals(self, simple_room, brisbane_params):
        r1 = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        r2 = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        summary = calc_project_summary([r1, r2])
        assert summary["total_sensible"] == pytest.approx(2 * r1.room_sensible_heat)
        assert summary["total_latent"] == pytest.approx(2 * r1.room_latent_heat)
        assert summary["total_combined"] == pytest.approx(
            summary["total_sensible"] + summary["total_latent"]
        )

    def test_chw_flow_formula(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        summary = calc_project_summary([result])
        expected_chw = summary["total_combined"] / (4.18 * CHW_DELTA_T)
        assert summary["chw_flow"] == pytest.approx(expected_chw, rel=1e-6)

    def test_single_room(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, solar_gains={})
        summary = calc_project_summary([result])
        assert summary["total_combined"] == pytest.approx(result.room_total_heat)

    def test_empty_list(self):
        summary = calc_project_summary([])
        assert summary["total_sensible"] == pytest.approx(0.0)
        assert summary["total_combined"] == pytest.approx(0.0)
        assert summary["chw_flow"] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Section 6 — New feature tests
# ---------------------------------------------------------------------------

class TestActivityTypeOverride:
    """Test 1: activity_type_key overrides occupant W values."""

    def test_athletics_sensible_and_latent(self, brisbane_params):
        """athletics: 210 W sensible, 315 W latent per person."""
        room = RoomInputs(
            room_id="test-act", room_name="Gym", zone="L1",
            length=0.0, width=0.0, area=100.0, height=3.0,
            n_people=5,
            fresh_air_per_person=0.0,
            occupant_sensible_w=999.0,   # should be ignored
            occupant_latent_w=999.0,     # should be ignored
            glazing=[], walls=[],
            roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=0.0, lighting_w_m2=0.0,
            activity_type_key="athletics",
        )
        result = calc_room_totals(room, brisbane_params, {})
        assert result.occupant_sensible_gain == pytest.approx(5 * 210 / 1000, rel=1e-5)
        assert result.occupant_latent_gain   == pytest.approx(5 * 315 / 1000, rel=1e-5)
        assert result.activity_label == "Athletics (gymnasium) (210W S, 315W L)"

    def test_custom_key_uses_manual_values(self, brisbane_params):
        """activity_type_key='custom' uses occupant_sensible_w/latent_w directly."""
        room = RoomInputs(
            room_id="test-custom", room_name="Room", zone="L1",
            length=0.0, width=0.0, area=50.0, height=3.0,
            n_people=3,
            fresh_air_per_person=0.0,
            occupant_sensible_w=80.0,
            occupant_latent_w=60.0,
            glazing=[], walls=[],
            roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=0.0, lighting_w_m2=0.0,
            activity_type_key="custom",
        )
        result = calc_room_totals(room, brisbane_params, {})
        assert result.occupant_sensible_gain == pytest.approx(3 * 80 / 1000, rel=1e-5)
        assert result.occupant_latent_gain   == pytest.approx(3 * 60 / 1000, rel=1e-5)
        assert result.activity_label == "Custom"


class TestDiversityFactors:
    """Test 2: diversity factors scale peak loads."""

    def test_people_diversity(self, brisbane_params):
        """diversity_people=0.5 → occupant gain is halved."""
        room = RoomInputs(
            room_id="test-div", room_name="Room", zone="L1",
            length=0.0, width=0.0, area=50.0, height=3.0,
            n_people=10,
            fresh_air_per_person=0.0,
            occupant_sensible_w=120.0,
            occupant_latent_w=120.0,
            glazing=[], walls=[],
            roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=0.0, lighting_w_m2=0.0,
            activity_type_key="custom",
            diversity_people=0.5,
        )
        result = calc_room_totals(room, brisbane_params, {})
        expected_sensible = 0.5 * (10 * 120 / 1000)
        assert result.occupant_sensible_gain == pytest.approx(expected_sensible, rel=1e-5)
        assert result.occupant_latent_gain   == pytest.approx(0.5 * (10 * 120 / 1000), rel=1e-5)

    def test_lighting_diversity(self, brisbane_params):
        room = RoomInputs(
            room_id="test-div-lt", room_name="Room", zone="L1",
            length=0.0, width=0.0, area=100.0, height=3.0,
            n_people=0,
            fresh_air_per_person=0.0,
            occupant_sensible_w=0.0, occupant_latent_w=0.0,
            glazing=[], walls=[],
            roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=0.0, lighting_w_m2=10.0,
            activity_type_key="custom",
            diversity_lighting=0.7,
        )
        result = calc_room_totals(room, brisbane_params, {})
        assert result.lighting_gain == pytest.approx(0.7 * (100 * 10 / 1000), rel=1e-5)

    def test_equipment_diversity(self, brisbane_params):
        room = RoomInputs(
            room_id="test-div-eq", room_name="Room", zone="L1",
            length=0.0, width=0.0, area=50.0, height=3.0,
            n_people=5,
            fresh_air_per_person=0.0,
            occupant_sensible_w=0.0, occupant_latent_w=0.0,
            glazing=[], walls=[],
            roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=120.0, lighting_w_m2=0.0,
            activity_type_key="custom",
            diversity_equipment=0.6,
        )
        result = calc_room_totals(room, brisbane_params, {})
        assert result.equipment_gain == pytest.approx(0.6 * (5 * 120 / 1000), rel=1e-5)


class TestRoomSetpointOverride:
    """Test 3: per-room setpoint override used for ΔT calculations."""

    def test_wall_gain_uses_override_setpoint(self, brisbane_params):
        """ΔT_summer = summer_db − override_setpoint, not global setpoint."""
        override_sp = 18.0
        room = RoomInputs(
            room_id="test-sp", room_name="Room", zone="L1",
            length=0.0, width=0.0, area=50.0, height=3.0,
            n_people=0,
            fresh_air_per_person=0.0,
            occupant_sensible_w=0.0, occupant_latent_w=0.0,
            glazing=[],
            walls=[WallSpec(length=10.0, height=3.0, u_wall=1.0)],
            roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=0.0, lighting_w_m2=0.0,
            activity_type_key="custom",
            room_setpoint_override=override_sp,
        )
        result = calc_room_totals(room, brisbane_params, {})
        assert result.effective_setpoint == pytest.approx(override_sp)

        # Expected wall gain with dT = 34 - 18 = 16 (not 34 - 23 = 11)
        glazing_area = 0.0
        net_wall = 10 * 3 - glazing_area
        dT_with_override = brisbane_params.summer_db - override_sp  # 16
        expected_wall_gain = 1.0 * net_wall * dT_with_override / 1000  # no warmup_factor
        assert result.wall_heat_gain == pytest.approx(expected_wall_gain, rel=1e-5)

    def test_global_setpoint_used_when_no_override(self, simple_room, brisbane_params):
        result = calc_room_totals(simple_room, brisbane_params, {})
        assert result.effective_setpoint == pytest.approx(brisbane_params.internal_setpoint)


class TestGlassTypeUValueResolution:
    """Test 4: glass_type_key overrides U-values for glazing calculations."""

    def test_double_glass_winter_u_value(self, brisbane_params):
        """double_glass: u_value_winter=3.31 used for glazing heat loss."""
        room = RoomInputs(
            room_id="test-glass", room_name="Room", zone="L1",
            length=0.0, width=0.0, area=50.0, height=3.0,
            n_people=0,
            fresh_air_per_person=0.0,
            occupant_sensible_w=0.0, occupant_latent_w=0.0,
            glazing=[GlazingFace(orientation="E", length=5.0, height=2.0,
                                 u_window=6.0, shgc=0.5)],
            walls=[], roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=0.0, lighting_w_m2=0.0,
            activity_type_key="custom",
            glass_type_key="double_glass",
        )
        result = calc_room_totals(room, brisbane_params, {"E": 430.0})
        glazing_area = 5.0 * 2.0  # 10 m²
        u_winter = 3.31  # from glass_types.json double_glass
        dT_winter = brisbane_params.delta_T_winter  # 23 - 5 = 18
        expected_loss = u_winter * glazing_area * dT_winter / 1000
        assert result.glazing_heat_loss == pytest.approx(expected_loss, rel=1e-5)

    def test_manual_entry_uses_face_u_value(self, brisbane_params):
        """Without glass_type_key, the face's u_window is used for heat loss."""
        room = RoomInputs(
            room_id="test-glass-manual", room_name="Room", zone="L1",
            length=0.0, width=0.0, area=50.0, height=3.0,
            n_people=0,
            fresh_air_per_person=0.0,
            occupant_sensible_w=0.0, occupant_latent_w=0.0,
            glazing=[GlazingFace(orientation="E", length=5.0, height=2.0,
                                 u_window=5.8, shgc=0.5)],
            walls=[], roof_area=0.0, u_roof_down=0.0, u_roof_up=0.0,
            ach=0.0,
            equipment_w_per_person=0.0, lighting_w_m2=0.0,
            activity_type_key="custom",
            glass_type_key=None,
        )
        result = calc_room_totals(room, brisbane_params, {"E": 430.0})
        glazing_area = 5.0 * 2.0
        expected_loss = 5.8 * glazing_area * brisbane_params.delta_T_winter / 1000
        assert result.glazing_heat_loss == pytest.approx(expected_loss, rel=1e-5)


class TestRegressionNoNewFields:
    """Test 5: rooms with no new fields produce identical results to pre-enhancement."""

    @pytest.fixture
    def p03_baseline(self) -> RoomInputs:
        """P03 Open Workspace exactly as in the original test — no new fields set."""
        return RoomInputs(
            room_id="p03-open",
            room_name="Open Workspace",
            zone="Level 1",
            length=0.0, width=0.0,
            area=141.0, height=2.7,
            n_people=15,
            fresh_air_per_person=10.0,
            occupant_sensible_w=120.0,
            occupant_latent_w=120.0,
            glazing=[
                GlazingFace(orientation="E", length=15.0, height=1.5,
                            u_window=5.8, shgc=0.87)
            ],
            walls=[WallSpec(length=15.0, height=2.7, u_wall=0.35)],
            roof_area=141.0,
            u_roof_down=0.35,
            u_roof_up=0.35,
            ach=0.5,
            equipment_w_per_person=120.0,
            lighting_w_m2=10.0,
            # All new fields use defaults — no explicit values set
        )

    def test_rsh_matches_validated_result(self, p03_baseline, brisbane_params):
        # RSH recalculated after formula updates (solar now includes conduction,
        # warmup_factor removed from wall/roof gain).
        # solar:    430×22.5×0.87/1000 + 22.5×5.8×11/1000 = 8.41725 + 1.4355 = 9.85275 kW
        # wall:     0.35×18×11/1000                         = 0.0693 kW
        # roof:     0.35×141×11/1000                        = 0.54285 kW
        # inf_s:    ρ·Cp·Q_inf·ΔT                           ≈ 0.70144 kW
        # occ_s:    15×120/1000                             = 1.8 kW
        # equip:    15×120/1000                             = 1.8 kW
        # lighting: 141×10/1000                             = 1.41 kW
        # RSH ≈ 16.176 kW
        result = calc_room_totals(p03_baseline, brisbane_params, {"E": 430.0})
        assert result.room_sensible_heat == pytest.approx(16.18, abs=0.01)

    def test_rlh_matches_validated_result(self, p03_baseline, brisbane_params):
        # RLH after latent infiltration formula update (0.8·ACH·V·Δω).
        # inf_l: 0.8×0.5×380.7×0.0108 ≈ 1.6447 kW
        # occ_l: 15×120/1000           = 1.8 kW
        # RLH ≈ 3.44 kW
        result = calc_room_totals(p03_baseline, brisbane_params, {"E": 430.0})
        assert result.room_latent_heat == pytest.approx(3.44, abs=0.01)

    def test_new_fields_at_default_are_transparent(self, p03_baseline, brisbane_params):
        """Explicitly setting new fields to their defaults gives the same result."""
        explicit = RoomInputs(
            room_id="p03-explicit",
            room_name="Open Workspace",
            zone="Level 1",
            length=0.0, width=0.0,
            area=141.0, height=2.7,
            n_people=15,
            fresh_air_per_person=10.0,
            occupant_sensible_w=120.0,
            occupant_latent_w=120.0,
            glazing=[
                GlazingFace(orientation="E", length=15.0, height=1.5,
                            u_window=5.8, shgc=0.87)
            ],
            walls=[WallSpec(length=15.0, height=2.7, u_wall=0.35)],
            roof_area=141.0,
            u_roof_down=0.35,
            u_roof_up=0.35,
            ach=0.5,
            equipment_w_per_person=120.0,
            lighting_w_m2=10.0,
            activity_type_key="custom",
            room_setpoint_override=None,
            room_rh_override=None,
            glass_type_key=None,
            wall_type_key=None,
            roof_type_key=None,
            diversity_people=1.0,
            diversity_lighting=1.0,
            diversity_equipment=1.0,
        )
        r_base = calc_room_totals(p03_baseline, brisbane_params, {"E": 430.0})
        r_expl = calc_room_totals(explicit, brisbane_params, {"E": 430.0})
        assert r_base.room_sensible_heat == pytest.approx(r_expl.room_sensible_heat, rel=1e-9)
        assert r_base.room_latent_heat   == pytest.approx(r_expl.room_latent_heat,   rel=1e-9)
