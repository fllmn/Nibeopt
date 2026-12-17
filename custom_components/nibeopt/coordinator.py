"""Data update coordinator for nibeopt.

Runs the planner on a quarter-hour tick, reads the configured entities,
and stores everything the entity platforms need in ``coordinator.data``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CONF_COMPRESSOR_ENTITY,
    CONF_EMULATION_SWITCH,
    CONF_KNOB_ENTITY,
    CONF_OUTDOOR_ENTITY,
    CONF_POLLED_ENTITY,
    CONF_PRICE_ENTITY,
    CONF_ROOM_ENTITY,
    CONF_SCREEN_ROW_ENTITY,
    CONF_WEATHER_ENTITY,
    CONF_WRITE_SCRIPT,
    DEFAULT_ELECTRIC_KW,
    DEFAULT_HORIZON_H,
    DEFAULT_INTERVAL_H,
    DEFAULT_INTERVAL_MIN,
    DEFAULT_TARGET_C,
    DEFAULT_TEMP_MAX_C,
    DEFAULT_TEMP_MIN_C,
    DOMAIN,
    MODE_SHADOW,
    MODES,
)
from . import core

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(minutes=DEFAULT_INTERVAL_MIN)


class NibeoptCoordinator(DataUpdateCoordinator):
    """Coordinate nibeopt planning and entity state."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.entry = entry
        self.config = {**entry.data, **entry.options}

        # Mode state (replaces input_select.nibeopt_mode)
        self.mode: str = MODE_SHADOW

        # Last commanded offset and write timestamp
        self.last_step: int | None = None
        self.written_at: float | None = None

        # Hold bias (slow correction to the hold, in steps)
        self.hold_bias: float = 0.0

        # In-memory clocks and caches
        self._write_clock: float | None = None
        self._forecast_cache: dict = {"at": None, "points": []}
        self._tick_clock: datetime | None = None

        # Results published by the last tick
        self.data: dict = {}

    def _get_state(self, entity_id: str | None) -> str | None:
        """Read a state, returning None for missing/unknown entities."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        if state.state in ("unknown", "unavailable", "none", ""):
            return None
        return state.state

    def _get_float(self, entity_id: str | None, default: float | None = None) -> float | None:
        """Read a numeric state."""
        raw = self._get_state(entity_id)
        if raw is None:
            return default
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default

    def _get_attributes(self, entity_id: str | None) -> dict:
        """Read entity attributes."""
        if not entity_id:
            return {}
        state = self.hass.states.get(entity_id)
        if state is None:
            return {}
        return dict(state.attributes)

    async def _async_update_data(self) -> dict:
        """Run one planning tick. Called by the coordinator on each interval."""
        return await self.hass.async_add_executor_job(self._tick)

    def _tick(self) -> dict:
        """The planning tick, runs in the executor (pure Python, no HA calls
        that need the event loop). Entity reads happen before dispatch."""
        now = datetime.now(timezone.utc)
        self._tick_clock = now

        # Read all inputs from HA state (done in the executor thread;
        # hass.states.get is thread-safe for reads)
        room = self._get_float(self.config.get(CONF_ROOM_ENTITY))
        outdoor = self._get_float(self.config.get(CONF_OUTDOOR_ENTITY), 5.0)
        price_entity = self.config.get(CONF_PRICE_ENTITY)
        price_now = self._get_float(price_entity)

        # Build the actuator from calibration or defaults
        actuator = core.Actuator(
            base=float(self.config.get("base", core.DEFAULT_BASE)),
            readings_per_step=float(self.config.get("readings_per_step", core.READINGS_PER_STEP)),
            step_k=float(self.config.get("step_k", core.STEP_K)),
        )

        # Build the model
        comfort = core.comfort_from_limits(
            float(self.config.get("target_c", DEFAULT_TARGET_C)),
            float(self.config.get("temp_min_c", DEFAULT_TEMP_MIN_C)),
            float(self.config.get("temp_max_c", DEFAULT_TEMP_MAX_C)),
        )
        curve = core.Curve()
        plant = core.Plant(
            room_capacity_kwh_per_k=float(self.config.get("room_capacity_kwh_per_k", 10.0)),
            envelope_kw_per_k=float(self.config.get("envelope_kw_per_k", 0.23)),
            radiator_kw_per_k=float(self.config.get("radiator_kw_per_k", 0.109)),
            radiator_exponent=float(self.config.get("radiator_exponent", 1.3)),
            cop_carnot_fraction=float(self.config.get("cop_carnot_fraction", 0.42)),
        )
        plan_config = core.PlanConfig(
            interval_h=DEFAULT_INTERVAL_H,
            horizon_h=DEFAULT_HORIZON_H,
        )

        result: dict = {
            "mode": self.mode,
            "room_c": room,
            "outdoor_c": outdoor,
            "price_now": price_now,
            "hold_bias": self.hold_bias,
            "last_step": self.last_step,
            "fingerprint": core.fingerprint(),
            "tick_at": now.isoformat(),
        }

        # If we have room data and prices, run the planner
        if room is not None:
            intervals = int(round(DEFAULT_HORIZON_H / DEFAULT_INTERVAL_H))
            # For the skeleton: use a flat price series if no price entity data
            prices = self._read_price_series(now, intervals)
            if prices:
                outdoor_series = [float(outdoor or 5.0)] * len(prices)
                origin = core.origin_step(
                    actuator,
                    self.last_step,
                    self._get_float(self.config.get(CONF_KNOB_ENTITY)),
                )
                plan = core.make_plan(
                    room_c=room,
                    prices=prices,
                    outdoor=outdoor_series,
                    current_step=origin,
                    actuator=actuator,
                    hold_bias_steps=self.hold_bias,
                    curve=curve,
                    plant=plant,
                    comfort=comfort,
                    config=plan_config,
                )
                result["plan"] = {
                    "first_step": plan.first_step,
                    "cost": plan.cost,
                    "hold_cost": plan.hold_cost,
                    "feasible": plan.feasible,
                    "min_room": plan.min_room,
                    "hold_step": plan.hold_step,
                    "notes": list(plan.notes),
                }

        self.data = result
        return result

    def _read_price_series(self, now: datetime, intervals: int) -> list[float]:
        """Read prices from the price entity's raw_today/raw_tomorrow attributes."""
        price_entity = self.config.get(CONF_PRICE_ENTITY)
        attrs = self._get_attributes(price_entity)
        points: dict[datetime, float] = {}
        for key in ("raw_today", "raw_tomorrow", "raw"):
            entries = attrs.get(key) or []
            for entry in entries:
                try:
                    start = datetime.fromisoformat(
                        str(entry.get("start")).replace("Z", "+00:00")
                    )
                    if start.tzinfo is None:
                        start = start.replace(tzinfo=timezone.utc)
                    start = start.astimezone(timezone.utc)
                    points[start] = float(entry.get("value"))
                except (TypeError, ValueError, AttributeError):
                    continue

        # Floor to the quarter hour
        start = now.replace(
            minute=(now.minute // DEFAULT_INTERVAL_MIN) * DEFAULT_INTERVAL_MIN,
            second=0,
            microsecond=0,
        )
        series: list[float] = []
        gaps = 0
        for k in range(intervals):
            stamp = start + timedelta(minutes=DEFAULT_INTERVAL_MIN * k)
            value = points.get(stamp)
            if value is None:
                gaps += 1
                if gaps > 1 or not series:
                    break
                value = series[-1]
            else:
                gaps = 0
            series.append(value)
        return series

    async def async_set_mode(self, mode: str) -> None:
        """Set the operating mode (called by the select entity)."""
        if mode in MODES:
            self.mode = mode
            self.async_set_updated_data(self.data)

    async def async_run_tick(self) -> dict:
        """Manually trigger a tick (the nibeopt_run service)."""
        await self.async_request_refresh()
        return self.data
