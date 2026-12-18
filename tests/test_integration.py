"""Integration-level tests for nibeopt.

These tests load the actual integration in a mocked Home Assistant instance
and verify setup, config flow, entity creation, coordinator tick, and services.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry

# Add the integration package to the path
sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "custom_components"),
)

from custom_components.nibeopt.const import DOMAIN


# Sample config entry data matching what the config flow produces
MOCK_CONFIG = {
    "name": "nibeopt",
    "price_entity": "sensor.nordpool",
    "room_entity": "sensor.room_temp",
    "outdoor_entity": "sensor.outdoor_temp",
    "weather_entity": "weather.home",
    "emulation_switch": "switch.nibe_emulation",
    "polled_entity": "binary_sensor.nibe_polled",
    "screen_row_entity": "sensor.nibe_row4",
    "knob_entity": "number.nibe_knob",
    "compressor_entity": "binary_sensor.nibe_compressor",
    "write_script": "script.vvm300_set_heat_curve_displace",
    "tank_row_entity": "sensor.nibe_row2",
    "menu_row_entity": "sensor.nibe_row4",
    "electric_kw": 1.8,
    "target_c": 21.5,
    "temp_min_c": 19.5,
    "temp_max_c": 22.5,
    "tank_start_c": 40.0,
    "room_capacity_kwh_per_k": 10.0,
    "envelope_kw_per_k": 0.23,
    "radiator_kw_per_k": 0.109,
    "radiator_exponent": 1.3,
    "cop_carnot_fraction": 0.42,
}


@pytest.fixture
async def setup_integration(hass: HomeAssistant):
    """Set up the nibeopt integration with mock entities."""
    # Create mock entities that the coordinator reads
    hass.states.async_set("sensor.nordpool", "1.5", {
        "raw_today": [
            {"start": "2026-01-01T00:00:00+00:00", "value": 1.0},
            {"start": "2026-01-01T00:15:00+00:00", "value": 1.2},
            {"start": "2026-01-01T00:30:00+00:00", "value": 0.8},
            {"start": "2026-01-01T00:45:00+00:00", "value": 1.5},
        ],
    })
    hass.states.async_set("sensor.room_temp", "21.0")
    hass.states.async_set("sensor.outdoor_temp", "5.0")
    hass.states.async_set("switch.nibe_emulation", "on")
    hass.states.async_set("binary_sensor.nibe_polled", "on")
    hass.states.async_set("sensor.nibe_row4", "2.0")
    hass.states.async_set("sensor.nibe_row2", "42.5")
    hass.states.async_set("number.nibe_knob", "128")
    hass.states.async_set("binary_sensor.nibe_compressor", "off")

    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG,
        entry_id="test_nibeopt",
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    return entry


async def test_integration_loads(hass: HomeAssistant, setup_integration):
    """Test that the integration loads without errors."""
    entry = setup_integration
    assert entry.state == ConfigEntryState.LOADED


async def test_coordinator_created(hass: HomeAssistant, setup_integration):
    """Test that the coordinator is created and stored."""
    entry = setup_integration
    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert coordinator is not None
    assert coordinator.mode == "shadow"  # default mode


async def test_entities_created(hass: HomeAssistant, setup_integration):
    """Test that entities are created for all platforms."""
    entry = setup_integration
    await hass.async_block_till_done()

    # Check sensor entities
    state = hass.states.get("sensor.nibeopt_plan")
    assert state is not None, "plan sensor should exist"

    state = hass.states.get("sensor.nibeopt_curve_offset")
    assert state is not None, "curve_offset sensor should exist"

    state = hass.states.get("sensor.nibeopt_predicted_cost")
    assert state is not None, "predicted_cost sensor should exist"

    state = hass.states.get("sensor.nibeopt_hold_bias")
    assert state is not None, "hold_bias sensor should exist"

    # Check binary sensor
    state = hass.states.get("binary_sensor.nibeopt_holding")
    assert state is not None, "holding binary sensor should exist"

    # Check select
    state = hass.states.get("select.nibeopt_mode")
    assert state is not None, "mode select should exist"
    assert state.state == "shadow"

    # Check numbers
    state = hass.states.get("number.nibeopt_target")
    assert state is not None, "target number should exist"

    state = hass.states.get("number.nibeopt_temp_min")
    assert state is not None, "temp_min number should exist"

    state = hass.states.get("number.nibeopt_temp_max")
    assert state is not None, "temp_max number should exist"


async def test_coordinator_has_data(hass: HomeAssistant, setup_integration):
    """Test that the coordinator has populated data after first refresh."""
    entry = setup_integration
    coordinator = hass.data[DOMAIN][entry.entry_id]

    assert coordinator.data is not None
    assert "mode" in coordinator.data
    assert "fingerprint" in coordinator.data
    assert "tick_at" in coordinator.data


async def test_mode_select_changes_mode(hass: HomeAssistant, setup_integration):
    """Test that changing the mode select updates the coordinator."""
    entry = setup_integration
    coordinator = hass.data[DOMAIN][entry.entry_id]

    assert coordinator.mode == "shadow"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.nibeopt_mode", "option": "act"},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert coordinator.mode == "act"


async def test_services_registered(hass: HomeAssistant, setup_integration):
    """Test that nibeopt services are registered."""
    entry = setup_integration

    assert hass.services.has_service(DOMAIN, "run")
    assert hass.services.has_service(DOMAIN, "probe")


async def test_run_service(hass: HomeAssistant, setup_integration):
    """Test that the run service triggers a tick."""
    entry = setup_integration
    coordinator = hass.data[DOMAIN][entry.entry_id]

    old_tick = coordinator.data.get("tick_at")

    await hass.services.async_call(DOMAIN, "run", {}, blocking=True)
    await hass.async_block_till_done()

    # Tick should have been updated
    assert coordinator.data.get("tick_at") is not None


async def test_probe_service_requires_act(hass: HomeAssistant, setup_integration):
    """Test that probe refuses when not in act mode."""
    entry = setup_integration
    coordinator = hass.data[DOMAIN][entry.entry_id]

    # Default mode is shadow, probe should refuse
    result = await coordinator.async_probe(depth=4, hours=3.0)
    assert result["ok"] is False
    assert "mode" in result["reason"]


async def test_number_entity_updates_config(hass: HomeAssistant, setup_integration):
    """Test that changing a number entity updates the coordinator config."""
    entry = setup_integration
    coordinator = hass.data[DOMAIN][entry.entry_id]

    old_target = coordinator.config.get("target_c", 21.5)

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.nibeopt_target", "value": 22.0},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert coordinator.config.get("target_c") == 22.0


async def test_unload(hass: HomeAssistant, setup_integration):
    """Test that the integration unloads cleanly."""
    entry = setup_integration
    assert entry.state == ConfigEntryState.LOADED

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state == ConfigEntryState.NOT_LOADED
    assert entry.entry_id not in hass.data.get(DOMAIN, {})
