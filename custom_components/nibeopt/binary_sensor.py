"""Binary sensor platform for nibeopt."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NibeoptCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up nibeopt binary sensors."""
    coordinator: NibeoptCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            NibeoptHoldingBinarySensor(coordinator, entry),
        ]
    )


class NibeoptHoldingBinarySensor(CoordinatorEntity, BinarySensorEntity):
    """On when the controller is deliberately not writing."""

    _attr_has_entity_name = False
    _attr_name = "nibeopt holding"
    _attr_icon = "mdi:hand-back-right-outline"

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
    def is_on(self) -> bool:
        return self.coordinator.data.get("holding", True)

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "reason": self.coordinator.data.get("hold_reason"),
            "mode": self.coordinator.data.get("mode"),
        }
