"""Sensor platform for nibeopt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorStateClass,
)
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
    """Set up nibeopt sensors."""
    coordinator: NibeoptCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            NibeoptPlanSensor(coordinator, entry),
            NibeoptCurveOffsetSensor(coordinator, entry),
            NibeoptPredictedCostSensor(coordinator, entry),
            NibeoptAdvisoriesSensor(coordinator, entry),
            NibeoptCalibrationSensor(coordinator, entry),
            NibeoptTankSensor(coordinator, entry),
            NibeoptDhwEtaSensor(coordinator, entry),
            NibeoptArbitrageSensor(coordinator, entry),
            NibeoptArbitrage24hSensor(coordinator, entry),
            NibeoptArbRowsSensor(coordinator, entry),
            NibeoptRuntimeHSensor(coordinator, entry),
            NibeoptHoldBiasSensor(coordinator, entry),
            NibeoptStretchSensor(coordinator, entry),
            NibeoptStretchLastSensor(coordinator, entry),
        ]
    )


class NibeoptBaseSensor(CoordinatorEntity, SensorEntity):
    """Base class for nibeopt sensors."""

    _attr_has_entity_name = False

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

    def _data(self, key: str, default: Any = None) -> Any:
        """Read a key from coordinator data."""
        return self.coordinator.data.get(key, default)


class NibeoptPlanSensor(NibeoptBaseSensor):
    """The offset the plan wants now, with the full plan as attributes."""

    _attr_name = "nibeopt plan"
    _attr_icon = "mdi:chart-timeline-variant"

    @property
    def native_value(self) -> str | None:
        plan = self._data("plan")
        if plan is None:
            return None
        step = plan.get("first_step")
        if step is None:
            return None
        return f"+{step}" if step > 0 else str(step)

    @property
    def extra_state_attributes(self) -> dict:
        plan = self._data("plan")
        decision = self._data("decision") or {}
        comfort = self._data("comfort") or {}
        attrs = {
            "mode": self._data("mode"),
            "reason": decision.get("reason"),
            "fingerprint": self._data("fingerprint"),
            "tick_at": self._data("tick_at"),
            "room_c": self._data("room_c"),
            "outdoor_c": self._data("outdoor_c"),
            "price_coverage_h": self._data("price_coverage_h"),
            "weather_forecast": self._data("weather_forecast_ok"),
            "hold_bias": self._data("hold_bias"),
            "target_c": comfort.get("target_c"),
            "band_low": comfort.get("band_low"),
            "band_high": comfort.get("band_high"),
            "floor": comfort.get("floor"),
        }
        if plan:
            attrs.update({
                "series": plan.get("series"),
                "series_fields": plan.get("series_fields"),
                "predicted_cost": plan.get("cost"),
                "hold_cost": plan.get("hold_cost"),
                "move_gain": plan.get("move_gain"),
                "feasible": plan.get("feasible"),
                "min_room": plan.get("min_room"),
                "hold_step": plan.get("hold_step"),
                "hold_equilibrium": plan.get("hold_equilibrium"),
                "coast_depth": plan.get("coast_depth"),
                "notes": "; ".join(plan.get("notes", [])),
                "candidates": "; ".join(plan.get("candidates", [])),
                "origin_step": plan.get("origin_step"),
            })
        return attrs


class NibeoptCurveOffsetSensor(NibeoptBaseSensor):
    """The offset actually commanded (the durable record)."""

    _attr_name = "nibeopt curve_offset"
    _attr_icon = "mdi:tune-vertical"
    _attr_native_unit_of_measurement = "step"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        return self._data("curve_offset")


class NibeoptPredictedCostSensor(NibeoptBaseSensor):
    """Plan cost in SEK over the horizon."""

    _attr_name = "nibeopt predicted_cost"
    _attr_icon = "mdi:cash-clock"
    _attr_native_unit_of_measurement = "SEK"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float | None:
        return self._data("predicted_cost")


class NibeoptAdvisoriesSensor(NibeoptBaseSensor):
    """Count of advisories, with messages as an attribute."""

    _attr_name = "nibeopt advisories"
    _attr_icon = "mdi:alert-circle-outline"

    @property
    def native_value(self) -> int:
        return len(self._data("advisories", []))

    @property
    def extra_state_attributes(self) -> dict:
        return {"messages": " | ".join(self._data("advisories", []))}


class NibeoptCalibrationSensor(NibeoptBaseSensor):
    """The knob calibration: base and readings per step."""

    _attr_name = "nibeopt calibration"
    _attr_icon = "mdi:tune"

    @property
    def native_value(self) -> str | None:
        cal = self._data("calibration")
        if cal is None:
            return None
        return f"{cal.get('base')},{cal.get('readings_per_step')}"

    @property
    def extra_state_attributes(self) -> dict:
        cal = self._data("calibration") or {}
        return {
            "base": cal.get("base"),
            "readings_per_step": cal.get("readings_per_step"),
        }


class NibeoptTankSensor(NibeoptBaseSensor):
    """Hot water temperature from the panel."""

    _attr_name = "nibeopt tank_c"
    _attr_icon = "mdi:water-thermometer"
    _attr_native_unit_of_measurement = "°C"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float | None:
        return self._data("tank_c")

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "menu": self._data("tank_menu"),
            "note": self._data("tank_note"),
            "state": self._data("tank_state"),
        }


class NibeoptDhwEtaSensor(NibeoptBaseSensor):
    """Hot water charge forecast."""

    _attr_name = "nibeopt dhw_eta"
    _attr_icon = "mdi:water-boiler"

    @property
    def native_value(self) -> str:
        return self._data("dhw_eta", "unknown")

    @property
    def extra_state_attributes(self) -> dict:
        return self._data("dhw_attrs", {})


class NibeoptArbitrageSensor(NibeoptBaseSensor):
    """The day's achieved arbitrage in SEK/kWh."""

    _attr_name = "nibeopt arbitrage"
    _attr_icon = "mdi:scale-balance"
    _attr_native_unit_of_measurement = "SEK/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float | None:
        return self._data("arbitrage")

    @property
    def extra_state_attributes(self) -> dict:
        return self._data("arbitrage_attrs", {})


class NibeoptArbitrage24hSensor(NibeoptBaseSensor):
    """Rolling 24h arbitrage with the series the dashboard plots."""

    _attr_name = "nibeopt arbitrage_24h"
    _attr_icon = "mdi:chart-waterfall"
    _attr_native_unit_of_measurement = "SEK/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float | None:
        return self._data("arbitrage_24h")

    @property
    def extra_state_attributes(self) -> dict:
        return self._data("arbitrage_24h_attrs", {})


class NibeoptArbRowsSensor(NibeoptBaseSensor):
    """The arbitrage ledger: count of stretches kept."""

    _attr_name = "nibeopt arb_rows"
    _attr_icon = "mdi:database-clock"
    _attr_native_unit_of_measurement = "stretches"

    @property
    def native_value(self) -> int:
        return self._data("arb_rows_count", 0)

    @property
    def extra_state_attributes(self) -> dict:
        return self._data("arb_rows_attrs", {})


class NibeoptRuntimeHSensor(NibeoptBaseSensor):
    """Compressor hours so far today."""

    _attr_name = "nibeopt runtime_h"
    _attr_icon = "mdi:timer-outline"
    _attr_native_unit_of_measurement = "h"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float:
        return self._data("runtime_h", 0.0)

    @property
    def extra_state_attributes(self) -> dict:
        return self._data("runtime_attrs", {})


class NibeoptHoldBiasSensor(NibeoptBaseSensor):
    """The slow correction to the hold, in steps."""

    _attr_name = "nibeopt hold_bias"
    _attr_icon = "mdi:trending-up"
    _attr_native_unit_of_measurement = "step"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> float:
        return self._data("hold_bias", 0.0)


class NibeoptStretchSensor(NibeoptBaseSensor):
    """The offset currently held and what the room has done with it."""

    _attr_name = "nibeopt stretch"
    _attr_icon = "mdi:timer-sand"
    _attr_native_unit_of_measurement = "h"

    @property
    def native_value(self) -> float | None:
        stretch = self._data("stretch")
        return stretch.get("hours") if stretch else None

    @property
    def extra_state_attributes(self) -> dict:
        stretch = self._data("stretch")
        if not stretch:
            return {}
        return {k: v for k, v in stretch.items() if k != "hours"}


class NibeoptStretchLastSensor(NibeoptBaseSensor):
    """The last held offset that finished."""

    _attr_name = "nibeopt stretch_last"
    _attr_icon = "mdi:history"
    _attr_native_unit_of_measurement = "h"

    @property
    def native_value(self) -> float | None:
        stretch = self._data("stretch_last")
        return stretch.get("hours") if stretch else None

    @property
    def extra_state_attributes(self) -> dict:
        stretch = self._data("stretch_last")
        if not stretch:
            return {}
        return {k: v for k, v in stretch.items() if k != "hours"}
