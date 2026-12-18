"""Config flow tests for nibeopt."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from custom_components.nibeopt.const import DOMAIN


async def test_config_flow_user_step(hass: HomeAssistant, enable_custom_integrations):
    """Test the first step of the config flow shows the entity form."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    assert "price_entity" in result["data_schema"].schema
    assert "room_entity" in result["data_schema"].schema


async def test_config_flow_full(hass: HomeAssistant, enable_custom_integrations):
    """Test the complete config flow from start to entry creation."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"

    # Step 1: entity mapping
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "nibeopt",
            "price_entity": "sensor.nordpool",
            "room_entity": "sensor.room_temp",
            "outdoor_entity": "sensor.outdoor_temp",
            "emulation_switch": "switch.nibe_emulation",
            "polled_entity": "binary_sensor.nibe_polled",
            "screen_row_entity": "sensor.nibe_row4",
            "knob_entity": "number.nibe_knob",
            "compressor_entity": "binary_sensor.nibe_compressor",
            "write_script": "script.vvm300_set_heat_curve_displace",
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "parameters"

    # Step 2: parameters
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "electric_kw": 1.8,
            "target_c": 21.5,
            "temp_min_c": 19.5,
            "temp_max_c": 22.5,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "nibeopt"
    assert result["data"]["price_entity"] == "sensor.nordpool"
    assert result["data"]["target_c"] == 21.5


async def test_config_flow_single_instance(hass: HomeAssistant, enable_custom_integrations):
    """Test that only one instance can be configured."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, data={"name": "nibeopt"}, unique_id=DOMAIN)
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "nibeopt",
            "price_entity": "sensor.nordpool",
            "room_entity": "sensor.room_temp",
            "outdoor_entity": "sensor.outdoor_temp",
            "emulation_switch": "switch.nibe_emulation",
            "polled_entity": "binary_sensor.nibe_polled",
            "screen_row_entity": "sensor.nibe_row4",
            "knob_entity": "number.nibe_knob",
            "compressor_entity": "binary_sensor.nibe_compressor",
            "write_script": "script.vvm300_set_heat_curve_displace",
        },
    )
    # Should abort because already configured
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"
