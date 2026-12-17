"""Sensor platform for nibeopt."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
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
            NibeoptHoldBiasSensor(coordinator, entry),
        ]
    )


class NibeoptBaseSensor(CoordinatorEntity, SensorEntity):
    """Base class for nibeopt sensors."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: NibeoptCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "nibeopt",
            "manufacturer": "fllmn",
            "model": "VVM300 curve optimizer",
        }


class NibeoptPlanSensor(NibeoptBaseSensor):
    """The offset the plan wants now, with the full plan as attributes."""

    _attr_name = "plan"
    _attr_icon = "mdi:chart-timeline-variant"

    @property
    def native_value(self):
        plan = self.coordinator.data.get("plan")
        if plan is None:
            return None
        step = plan.get("first_step")
        return f"+{step}" if step is not None and step > 0 else str(step)

    @property
    def extra_state_attributes(self):
        plan = self.coordinator.data.get("plan")
        if plan is None:
            return {
                "mode": self.coordinator.data.get("mode"),
                "fingerprint": self.coordinator.data.get("fingerprint"),
            }
        return {
            "mode": self.coordinator.data.get("mode"),
            "cost": plan.get("cost"),
            "hold_cost": plan.get("hold_cost"),
            "feasible": plan.get("feasible"),
            "min_room": plan.get("min_room"),
            "hold_step": plan.get("hold_step"),
            "notes": "; ".join(plan.get("notes", [])),
            "room_c": self.coordinator.data.get("room_c"),
            "outdoor_c": self.coordinator.data.get("outdoor_c"),
            "hold_bias": self.coordinator.data.get("hold_bias"),
            "fingerprint": self.coordinator.data.get("fingerprint"),
            "tick_at": self.coordinator.data.get("tick_at"),
        }


class NibeoptCurveOffsetSensor(NibeoptBaseSensor):
    """The offset actually commanded (the durable record)."""

    _attr_name = "curve_offset"
    _attr_icon = "mdi:tune-vertical"
    _attr_native_unit_of_measurement = "step"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        return self.coordinator.data.get("last_step")


class NibeoptPredictedCostSensor(NibeoptBaseSensor):
    """Plan cost in SEK over the horizon."""

    _attr_name = "predicted_cost"
    _attr_icon = "mdi:cash-clock"
    _attr_native_unit_of_measurement = "SEK"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        plan = self.coordinator.data.get("plan")
        if plan is None:
            return None
        cost = plan.get("cost")
        return round(cost, 2) if cost is not None else None


class NibeoptHoldBiasSensor(NibeoptBaseSensor):
    """The slow correction to the hold, in steps."""

    _attr_name = "hold_bias"
    _attr_icon = "mdi:trending-up"
    _attr_native_unit_of_measurement = "step"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        bias = self.coordinator.data.get("hold_bias")
        return round(bias, 3) if bias is not None else None
