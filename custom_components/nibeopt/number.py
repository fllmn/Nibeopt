"""Number platform for nibeopt — the comfort temperature helpers."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DEFAULT_TANK_START_C,
    DEFAULT_TARGET_C,
    DEFAULT_TEMP_MAX_C,
    DEFAULT_TEMP_MIN_C,
    DOMAIN,
)
from .coordinator import NibeoptCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up nibeopt number entities."""
    coordinator: NibeoptCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            NibeoptTargetNumber(coordinator, entry),
            NibeoptTempMinNumber(coordinator, entry),
            NibeoptTempMaxNumber(coordinator, entry),
            NibeoptDhwChargeStartNumber(coordinator, entry),
        ]
    )


class NibeoptBaseNumber(CoordinatorEntity, NumberEntity):
    """Base class for nibeopt number entities."""

    _attr_has_entity_name = False
    _attr_mode = NumberMode.SLIDER
    _attr_native_unit_of_measurement = "°C"
    _attr_native_step = 0.5

    def __init__(self, coordinator: NibeoptCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{self._attr_name.replace(' ', '_')}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "nibeopt",
            "manufacturer": "fllmn",
            "model": "VVM300 curve optimizer",
        }

    @property
    def native_value(self) -> float:
        return float(self.coordinator.config.get(self._config_key, self._default))

    async def async_set_native_value(self, value: float) -> None:
        """Update the config value and trigger a replan."""
        self.coordinator.update_config_value(self._config_key, value)
        # Replan within the throttle window
        await self.coordinator.async_request_refresh()


class NibeoptTargetNumber(NibeoptBaseNumber):
    """The temperature to hold."""

    _attr_name = "nibeopt target"
    _attr_icon = "mdi:thermometer"
    _attr_native_min_value = 15.0
    _attr_native_max_value = 25.0
    _config_key = "target_c"
    _default = DEFAULT_TARGET_C


class NibeoptTempMinNumber(NibeoptBaseNumber):
    """The coldest the house may get (the floor a coast may reach)."""

    _attr_name = "nibeopt temp_min"
    _attr_icon = "mdi:thermometer-low"
    _attr_native_min_value = 14.0
    _attr_native_max_value = 24.0
    _config_key = "temp_min_c"
    _default = DEFAULT_TEMP_MIN_C


class NibeoptTempMaxNumber(NibeoptBaseNumber):
    """The warmest the house may get (before the preheat allowance)."""

    _attr_name = "nibeopt temp_max"
    _attr_icon = "mdi:thermometer-high"
    _attr_native_min_value = 16.0
    _attr_native_max_value = 26.0
    _config_key = "temp_max_c"
    _default = DEFAULT_TEMP_MAX_C


class NibeoptDhwChargeStartNumber(NibeoptBaseNumber):
    """The tank temperature at which the machine starts a charge."""

    _attr_name = "nibeopt dhw_charge_start"
    _attr_icon = "mdi:water-boiler"
    _attr_native_min_value = 30.0
    _attr_native_max_value = 55.0
    _attr_native_step = 1.0
    _config_key = "tank_start_c"
    _default = DEFAULT_TANK_START_C
