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
    CONF_POLLED_ENTITY,
    CONF_PRICE_ENTITY,
    CONF_ROOM_ENTITY,
    CONF_SCREEN_ROW_ENTITY,
    CONF_TANK_ROW_ENTITY,
    CONF_WEATHER_ENTITY,
    CONF_WRITE_SCRIPT,
    DEFAULT_ELECTRIC_KW,
    DEFAULT_TARGET_C,
    DEFAULT_TEMP_MAX_C,
    DEFAULT_TEMP_MIN_C,
    DOMAIN,
)


def _entity_selector(domain: str) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))


class NibeoptConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for nibeopt."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial step — collect the entity mappings."""
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=user_input.get(CONF_NAME, "nibeopt"),
                data=user_input,
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default="nibeopt"): str,
                vol.Required(CONF_PRICE_ENTITY): _entity_selector("sensor"),
                vol.Required(CONF_ROOM_ENTITY): _entity_selector("sensor"),
                vol.Required(CONF_OUTDOOR_ENTITY): _entity_selector("sensor"),
                vol.Optional(CONF_WEATHER_ENTITY): _entity_selector("weather"),
                vol.Required(CONF_EMULATION_SWITCH): _entity_selector("switch"),
                vol.Required(CONF_POLLED_ENTITY): _entity_selector("binary_sensor"),
                vol.Required(CONF_SCREEN_ROW_ENTITY): _entity_selector("sensor"),
                vol.Required(CONF_KNOB_ENTITY): _entity_selector("number"),
                vol.Required(CONF_COMPRESSOR_ENTITY): _entity_selector("binary_sensor"),
                vol.Required(CONF_WRITE_SCRIPT): _entity_selector("script"),
                vol.Optional(CONF_TANK_ROW_ENTITY): _entity_selector("sensor"),
                vol.Optional(CONF_MENU_ROW_ENTITY): _entity_selector("sensor"),
                vol.Optional("electric_kw", default=DEFAULT_ELECTRIC_KW): vol.Coerce(float),
                vol.Optional("target_c", default=DEFAULT_TARGET_C): vol.Coerce(float),
                vol.Optional("temp_min_c", default=DEFAULT_TEMP_MIN_C): vol.Coerce(float),
                vol.Optional("temp_max_c", default=DEFAULT_TEMP_MAX_C): vol.Coerce(float),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return NibeoptOptionsFlow(config_entry)


class NibeoptOptionsFlow(config_entries.OptionsFlow):
    """Handle nibeopt options."""

    def __init__(self, config_entry):
        self._config_entry = config_entry

    async def async_step_init(self, user_input=None):
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = {**self._config_entry.data, **self._config_entry.options}
        schema = vol.Schema(
            {
                vol.Optional("electric_kw", default=current.get("electric_kw", DEFAULT_ELECTRIC_KW)): vol.Coerce(float),
                vol.Optional("target_c", default=current.get("target_c", DEFAULT_TARGET_C)): vol.Coerce(float),
                vol.Optional("temp_min_c", default=current.get("temp_min_c", DEFAULT_TEMP_MIN_C)): vol.Coerce(float),
                vol.Optional("temp_max_c", default=current.get("temp_max_c", DEFAULT_TEMP_MAX_C)): vol.Coerce(float),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
