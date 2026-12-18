"""Select platform for nibeopt — the operating mode."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MODES
from .coordinator import NibeoptCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the nibeopt mode select."""
    coordinator: NibeoptCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([NibeoptModeSelect(coordinator, entry)])


class NibeoptModeSelect(CoordinatorEntity, SelectEntity):
    """The operating mode: off / shadow / advise / act.

    off     nothing is written and no advisories are raised
    shadow  plan is published, nothing is written (default after restart)
    advise  as shadow, with the offset it would have written advertised
    act     the plan's first offset is written to the knob
    """

    _attr_has_entity_name = False
    _attr_name = "nibeopt mode"
    _attr_icon = "mdi:heat-pump-outline"
    _attr_options = MODES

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
    def current_option(self) -> str:
        return self.coordinator.mode

    async def async_select_option(self, option: str) -> None:
        """Change the mode. Applies immediately, not at the next tick."""
        await self.coordinator.async_set_mode(option)
