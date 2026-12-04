# Physical constants
RHO_AIR = 1.2        # kg/m³ — air density (fixed)
CP_AIR = 1.005       # kJ/kg·K — specific heat of air (fixed)
L_WATER = 2450       # kJ/kg — latent heat of water vapourisation (fixed)

# Coil / system defaults
DEFAULT_BF = 0.15              # Bypass factor
DEFAULT_OFF_COIL_TEMP = 12.0   # °C — off-coil (supply air) dry bulb temperature
MIN_LEAVING_COIL_TEMP = 10.0   # °C — minimum allowable leaving coil temperature
CHW_DELTA_T = 6.0              # K — chilled water temperature rise for CHW flow calculation

# Ventilation defaults
DEFAULT_FRESH_AIR_PER_PERSON = 10.0   # L/s per person
DEFAULT_INFILTRATION_ACH = 0.5        # Air changes per hour

# Occupant load defaults (commercial)
DEFAULT_OCCUPANT_SENSIBLE = 100.0   # W/person
DEFAULT_OCCUPANT_LATENT = 100.0     # W/person

# Lighting and equipment defaults
DEFAULT_LIGHTING_W_M2 = 10.0        # W/m²
DEFAULT_EQUIPMENT_W_PERSON = 120.0  # W/person

# Zone/room defaults
DEFAULT_WARMUP_FACTOR = 0.10       # 10% — applied to conduction heat gains
DEFAULT_INTERNAL_SETPOINT = 23.0   # °C DB — internal design set-point

# Alias kept for clarity in DA09 calculations
DEFAULT_OFF_COIL = DEFAULT_OFF_COIL_TEMP
