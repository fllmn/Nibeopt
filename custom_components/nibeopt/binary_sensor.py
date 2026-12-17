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

    _attr_has_entity_name = True
    _attr_name = "holding"
    _attr_icon = "mdi:hand-back-right-outline"

    def __init__(self, coordinator: NibeoptCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "nibeopt",
        }

    @property
    def is_on(self) -> bool:
        # Holding when mode is not "act" or when there's no plan
        mode = self.coordinator.data.get("mode", "shadow")
        has_plan = self.coordinator.data.get("plan") is not None
        return mode != "act" or not has_plan

    @property
    def extra_state_attributes(self):
        return {
            "mode": self.coordinator.data.get("mode"),
            "reason": self.coordinator.data.get("reason", "mode_" + self.coordinator.data.get("mode", "shadow")),
        }
