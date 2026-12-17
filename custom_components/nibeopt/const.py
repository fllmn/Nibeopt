"""Constants and defaults for the nibeopt integration."""

from __future__ import annotations

DOMAIN = "nibeopt"

# Config entry keys — entity selectors (filled in by the config flow)
CONF_PRICE_ENTITY = "price_entity"
CONF_ROOM_ENTITY = "room_entity"
CONF_OUTDOOR_ENTITY = "outdoor_entity"
CONF_OUTDOOR_FALLBACK_ENTITY = "outdoor_fallback_entity"
CONF_WEATHER_ENTITY = "weather_entity"
CONF_EMULATION_SWITCH = "emulation_switch"
CONF_POLLED_ENTITY = "polled_entity"
CONF_SCREEN_ROW_ENTITY = "screen_row_entity"
CONF_TANK_ROW_ENTITY = "tank_row_entity"
CONF_MENU_ROW_ENTITY = "menu_row_entity"
CONF_KNOB_ENTITY = "knob_entity"
CONF_COMPRESSOR_ENTITY = "compressor_entity"
CONF_WRITE_SCRIPT = "write_script"

# Config entry keys — numeric parameters (with defaults from the pyscript CONFIG)
CONF_ELECTRIC_KW = "electric_kw"
CONF_TARGET_C = "target_c"
CONF_TEMP_MIN_C = "temp_min_c"
CONF_TEMP_MAX_C = "temp_max_c"
CONF_TANK_START_C = "tank_start_c"
CONF_ROOM_CAPACITY = "room_capacity_kwh_per_k"
CONF_ENVELOPE_KW_PER_K = "envelope_kw_per_k"
CONF_RADIATOR_KW_PER_K = "radiator_kw_per_k"
CONF_RADIATOR_EXPONENT = "radiator_exponent"
CONF_COP_CARNOT_FRACTION = "cop_carnot_fraction"
CONF_STEP_K = "step_k"
CONF_BASE = "base"
CONF_READINGS_PER_STEP = "readings_per_step"

# Defaults (from pyscript/nibeopt.py CONFIG)
DEFAULT_ELECTRIC_KW = 1.8
DEFAULT_TARGET_C = 21.5
DEFAULT_TEMP_MIN_C = 19.5
DEFAULT_TEMP_MAX_C = 22.5
DEFAULT_TANK_START_C = 40.0
DEFAULT_ROOM_CAPACITY = 10.0
DEFAULT_ENVELOPE_KW_PER_K = 0.23
DEFAULT_RADIATOR_KW_PER_K = 0.109
DEFAULT_RADIATOR_EXPONENT = 1.3
DEFAULT_COP_CARNOT_FRACTION = 0.42

# Timing (from pyscript CONFIG)
DEFAULT_INTERVAL_MIN = 15
DEFAULT_INTERVAL_H = 0.25
DEFAULT_HORIZON_H = 24.0
DEFAULT_MAX_ROOM_AGE_S = 2400.0
DEFAULT_MIN_PRICE_COVERAGE_H = 12.0
DEFAULT_MIN_DWELL_MIN = 60.0
DEFAULT_MIN_MOVE_GAIN_SEK = 1.0
DEFAULT_FORECAST_CACHE_S = 1800.0
DEFAULT_PRICE_TRIGGER_THROTTLE_S = 120.0

# Planner policy (from pyscript CONFIG)
DEFAULT_PREHEAT_ALLOWANCE = 1.0
DEFAULT_WEIGHT_TARGET = 0.5
DEFAULT_MOVE_PENALTY = 1.0
DEFAULT_START_PENALTY = 0.5
DEFAULT_FLOW_LAG_MIN = 45.0
DEFAULT_COAST_LEAD_MIN = 90.0
DEFAULT_COAST_MAX_DROP_K = 3.0
DEFAULT_HOLD_BIAS_GAIN = 0.04
DEFAULT_HOLD_BIAS_LIMIT = 3.0
DEFAULT_HOLD_BIAS_DEADBAND_C = 0.15

# Tank / DHW (from pyscript CONFIG)
DEFAULT_TANK_MAX_AGE_S = 2700.0
DEFAULT_TANK_SAMPLE_S = 60.0
DEFAULT_TANK_HORIZON_H = 6.0
DEFAULT_ARB_WINDOW_H = 24.0

# Modes (mirrors core.MODES)
MODE_OFF = "off"
MODE_SHADOW = "shadow"
MODE_ADVISE = "advise"
MODE_ACT = "act"
MODES = [MODE_OFF, MODE_SHADOW, MODE_ADVISE, MODE_ACT]
DEFAULT_MODE = MODE_SHADOW

# Platforms
PLATFORMS = ["sensor", "binary_sensor", "select", "number"]

# Storage
STORAGE_VERSION = 1
STORAGE_KEY = "nibeopt"
ARB_ROWS_FILENAME = "nibeopt-arb-rows.json"
