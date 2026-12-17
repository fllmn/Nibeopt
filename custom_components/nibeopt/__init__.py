"""nibeopt — price-aware curve-offset control for a Nibe VVM300."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .coordinator import NibeoptCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up nibeopt from a config entry."""
    coordinator = NibeoptCoordinator(hass, entry)
    await coordinator.async_setup()
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register services
    _async_register_services(hass, coordinator)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator: NibeoptCoordinator = hass.data[DOMAIN].get(entry.entry_id)
    if coordinator:
        coordinator.async_shutdown()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update."""
    await hass.config_entries.async_reload(entry.entry_id)


def _async_register_services(hass: HomeAssistant, coordinator: NibeoptCoordinator) -> None:
    """Register nibeopt services."""
    from homeassistant.core import ServiceCall

    async def handle_run(call: ServiceCall) -> None:
        """Manually trigger a planning tick."""
        await coordinator.async_run_tick()

    async def handle_probe(call: ServiceCall) -> dict:
        """Hold an offset for measurement."""
        depth = call.data.get("depth", 4)
        hours = call.data.get("hours", 3.0)
        return await coordinator.async_probe(depth=depth, hours=hours)

    hass.services.async_register(DOMAIN, "run", handle_run)
    hass.services.async_register(DOMAIN, "probe", handle_probe, supports_response=True)
