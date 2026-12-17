"""Config flow for the nibeopt integration."""

from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_COMPRESSOR_ENTITY,
    CONF_EMULATION_SWITCH,
    CONF_KNOB_ENTITY,
    CONF_MENU_ROW_ENTITY,
    CONF_OUTDOOR_ENTITY,
    CONF_OUTDOOR_FALLBACK_ENTITY,
    CONF_POLLED_ENTITY,
    CONF_PRICE_ENTITY,
    CONF_ROOM_ENTITY,
    CONF_SCREEN_ROW_ENTITY,
    CONF_TANK_ROW_ENTITY,
    CONF_WEATHER_ENTITY,
    CONF_WRITE_SCRIPT,
    DEFAULT_COAST_LEAD_MIN,
    DEFAULT_COAST_MAX_DROP_K,
    DEFAULT_COP_CARNOT_FRACTION,
    DEFAULT_ELECTRIC_KW,
    DEFAULT_ENVELOPE_KW_PER_K,
    DEFAULT_FLOW_LAG_MIN,
    DEFAULT_HOLD_BIAS_DEADBAND_C,
    DEFAULT_HOLD_BIAS_GAIN,
    DEFAULT_HOLD_BIAS_LIMIT,
    DEFAULT_MAX_ROOM_AGE_S,
    DEFAULT_MIN_DWELL_MIN,
    DEFAULT_MIN_MOVE_GAIN_SEK,
    DEFAULT_MIN_PRICE_COVERAGE_H,
    DEFAULT_MOVE_PENALTY,
    DEFAULT_PREHEAT_ALLOWANCE,
    DEFAULT_RADIATOR_EXPONENT,
    DEFAULT_RADIATOR_KW_PER_K,
    DEFAULT_ROOM_CAPACITY,
    DEFAULT_START_PENALTY,
    DEFAULT_TANK_START_C,
    DEFAULT_TARGET_C,
    DEFAULT_TEMP_MAX_C,
    DEFAULT_TEMP_MIN_C,
    DEFAULT_WEIGHT_TARGET,
    DOMAIN,
)


def _entity_selector(domain: str) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))


def _float_selector(min_val: float, max_val: float, step: float, unit: str = "") -> selector.NumberSelector:
    config = selector.NumberSelectorConfig(
        min=min_val,
        max=max_val,
        step=step,
        mode=selector.NumberSelectorMode.BOX,
    )
    if unit:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(config)


class NibeoptConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for nibeopt."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Step 1: collect the entity mappings."""
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            self._entity_data = user_input
            return await self.async_step_parameters()

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default="nibeopt"): str,
                vol.Required(CONF_PRICE_ENTITY): _entity_selector("sensor"),
                vol.Required(CONF_ROOM_ENTITY): _entity_selector("sensor"),
                vol.Required(CONF_OUTDOOR_ENTITY): _entity_selector("sensor"),
                vol.Optional(CONF_OUTDOOR_FALLBACK_ENTITY): _entity_selector("sensor"),
                vol.Optional(CONF_WEATHER_ENTITY): _entity_selector("weather"),
                vol.Required(CONF_EMULATION_SWITCH): _entity_selector("switch"),
                vol.Required(CONF_POLLED_ENTITY): _entity_selector("binary_sensor"),
                vol.Required(CONF_SCREEN_ROW_ENTITY): _entity_selector("sensor"),
                vol.Required(CONF_KNOB_ENTITY): _entity_selector("number"),
                vol.Required(CONF_COMPRESSOR_ENTITY): _entity_selector("binary_sensor"),
                vol.Required(CONF_WRITE_SCRIPT): _entity_selector("script"),
                vol.Optional(CONF_TANK_ROW_ENTITY): _entity_selector("sensor"),
                vol.Optional(CONF_MENU_ROW_ENTITY): _entity_selector("sensor"),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_parameters(self, user_input=None):
        """Step 2: collect the numeric parameters."""
        if user_input is not None:
            data = {**self._entity_data, **user_input}
            return self.async_create_entry(
                title=self._entity_data.get(CONF_NAME, "nibeopt"),
                data=data,
            )

        schema = vol.Schema(
            {
                vol.Optional("electric_kw", default=DEFAULT_ELECTRIC_KW): _float_selector(0.5, 10.0, 0.1, "kW"),
                vol.Optional("target_c", default=DEFAULT_TARGET_C): _float_selector(15.0, 25.0, 0.5, "°C"),
                vol.Optional("temp_min_c", default=DEFAULT_TEMP_MIN_C): _float_selector(14.0, 24.0, 0.5, "°C"),
                vol.Optional("temp_max_c", default=DEFAULT_TEMP_MAX_C): _float_selector(16.0, 26.0, 0.5, "°C"),
                vol.Optional("tank_start_c", default=DEFAULT_TANK_START_C): _float_selector(30.0, 55.0, 1.0, "°C"),
                vol.Optional("room_capacity_kwh_per_k", default=DEFAULT_ROOM_CAPACITY): _float_selector(1.0, 50.0, 0.5, "kWh/K"),
                vol.Optional("envelope_kw_per_k", default=DEFAULT_ENVELOPE_KW_PER_K): _float_selector(0.05, 1.0, 0.01, "kW/K"),
                vol.Optional("radiator_kw_per_k", default=DEFAULT_RADIATOR_KW_PER_K): _float_selector(0.01, 1.0, 0.001, "kW/K"),
                vol.Optional("radiator_exponent", default=DEFAULT_RADIATOR_EXPONENT): _float_selector(1.0, 2.0, 0.1),
                vol.Optional("cop_carnot_fraction", default=DEFAULT_COP_CARNOT_FRACTION): _float_selector(0.1, 1.0, 0.01),
            }
        )
        return self.async_show_form(step_id="parameters", data_schema=schema, errors={})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return NibeoptOptionsFlow(config_entry)


class NibeoptOptionsFlow(config_entries.OptionsFlow):
    """Handle nibeopt options — all tunable parameters."""

    def __init__(self, config_entry):
        self._config_entry = config_entry

    async def async_step_init(self, user_input=None):
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = {**self._config_entry.data, **self._config_entry.options}

        schema = vol.Schema(
            {
                # Comfort
                vol.Optional("target_c", default=current.get("target_c", DEFAULT_TARGET_C)): _float_selector(15.0, 25.0, 0.5, "°C"),
                vol.Optional("temp_min_c", default=current.get("temp_min_c", DEFAULT_TEMP_MIN_C)): _float_selector(14.0, 24.0, 0.5, "°C"),
                vol.Optional("temp_max_c", default=current.get("temp_max_c", DEFAULT_TEMP_MAX_C)): _float_selector(16.0, 26.0, 0.5, "°C"),
                vol.Optional("preheat_allowance", default=current.get("preheat_allowance", DEFAULT_PREHEAT_ALLOWANCE)): _float_selector(0.0, 3.0, 0.1, "K"),
                vol.Optional("weight_target", default=current.get("weight_target", DEFAULT_WEIGHT_TARGET)): _float_selector(0.0, 5.0, 0.1, "SEK/K/h"),
                # Plant model
                vol.Optional("room_capacity_kwh_per_k", default=current.get("room_capacity_kwh_per_k", DEFAULT_ROOM_CAPACITY)): _float_selector(1.0, 50.0, 0.5, "kWh/K"),
                vol.Optional("envelope_kw_per_k", default=current.get("envelope_kw_per_k", DEFAULT_ENVELOPE_KW_PER_K)): _float_selector(0.05, 1.0, 0.01, "kW/K"),
                vol.Optional("radiator_kw_per_k", default=current.get("radiator_kw_per_k", DEFAULT_RADIATOR_KW_PER_K)): _float_selector(0.01, 1.0, 0.001, "kW/K"),
                vol.Optional("radiator_exponent", default=current.get("radiator_exponent", DEFAULT_RADIATOR_EXPONENT)): _float_selector(1.0, 2.0, 0.1),
                vol.Optional("cop_carnot_fraction", default=current.get("cop_carnot_fraction", DEFAULT_COP_CARNOT_FRACTION)): _float_selector(0.1, 1.0, 0.01),
                # Planner policy
                vol.Optional("move_penalty", default=current.get("move_penalty", DEFAULT_MOVE_PENALTY)): _float_selector(0.0, 10.0, 0.1, "SEK"),
                vol.Optional("start_penalty", default=current.get("start_penalty", DEFAULT_START_PENALTY)): _float_selector(0.0, 10.0, 0.1, "SEK"),
                vol.Optional("flow_lag_min", default=current.get("flow_lag_min", DEFAULT_FLOW_LAG_MIN)): _float_selector(0.0, 180.0, 5.0, "min"),
                vol.Optional("coast_lead_min", default=current.get("coast_lead_min", DEFAULT_COAST_LEAD_MIN)): _float_selector(0.0, 180.0, 5.0, "min"),
                vol.Optional("coast_max_drop_k", default=current.get("coast_max_drop_k", DEFAULT_COAST_MAX_DROP_K)): _float_selector(0.5, 10.0, 0.5, "K"),
                # Hold bias learning
                vol.Optional("hold_bias_gain", default=current.get("hold_bias_gain", DEFAULT_HOLD_BIAS_GAIN)): _float_selector(0.0, 0.5, 0.01),
                vol.Optional("hold_bias_limit", default=current.get("hold_bias_limit", DEFAULT_HOLD_BIAS_LIMIT)): _float_selector(0.0, 10.0, 0.5, "steps"),
                vol.Optional("hold_bias_deadband_c", default=current.get("hold_bias_deadband_c", DEFAULT_HOLD_BIAS_DEADBAND_C)): _float_selector(0.0, 1.0, 0.05, "K"),
                # Health and dwell
                vol.Optional("max_room_age_s", default=current.get("max_room_age_s", DEFAULT_MAX_ROOM_AGE_S)): _float_selector(60.0, 7200.0, 60.0, "s"),
                vol.Optional("min_price_coverage_h", default=current.get("min_price_coverage_h", DEFAULT_MIN_PRICE_COVERAGE_H)): _float_selector(1.0, 48.0, 1.0, "h"),
                vol.Optional("min_dwell_min", default=current.get("min_dwell_min", DEFAULT_MIN_DWELL_MIN)): _float_selector(0.0, 240.0, 15.0, "min"),
                vol.Optional("min_move_gain_sek", default=current.get("min_move_gain_sek", DEFAULT_MIN_MOVE_GAIN_SEK)): _float_selector(0.0, 10.0, 0.1, "SEK"),
                # Measurement
                vol.Optional("electric_kw", default=current.get("electric_kw", DEFAULT_ELECTRIC_KW)): _float_selector(0.5, 10.0, 0.1, "kW"),
                vol.Optional("tank_start_c", default=current.get("tank_start_c", DEFAULT_TANK_START_C)): _float_selector(30.0, 55.0, 1.0, "°C"),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
