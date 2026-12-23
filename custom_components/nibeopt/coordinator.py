"""Data update coordinator for nibeopt.

Runs the planner on a quarter-hour tick, tracks compressor transitions for
arbitrage accounting, reads the panel for hot-water temperature, learns the
hold bias, and stores everything the entity platforms need in
``coordinator.data``.

The heavy planning computation runs in the executor; entity reads and service
calls stay on the event loop.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    ARB_ROWS_FILENAME,
    CONF_COMPRESSOR_ENTITY,
    CONF_EMULATION_SWITCH,
    CONF_KNOB_ENTITY,
    CONF_MENU_ROW_ENTITY,
    CONF_OUTDOOR_ENTITY,
    CONF_OUTDOOR_FALLBACK_ENTITY,
    CONF_POLLED_ENTITY,
    CONF_PRICE_ENTITY,
    CONF_ROOM_ENTITY,
    CONF_SCREEN_ROW_ENTITY,
    CONF_TANK_ROW_ENTITY,
    CONF_WEATHER_ENTITY,
    CONF_WRITE_SCRIPT,
    DEFAULT_ARB_WINDOW_H,
    DEFAULT_COAST_LEAD_MIN,
    DEFAULT_COAST_MAX_DROP_K,
    DEFAULT_COP_CARNOT_FRACTION,
    DEFAULT_ELECTRIC_KW,
    DEFAULT_ENVELOPE_KW_PER_K,
    DEFAULT_FLOW_LAG_MIN,
    DEFAULT_FORECAST_CACHE_S,
    DEFAULT_HOLD_BIAS_DEADBAND_C,
    DEFAULT_HOLD_BIAS_GAIN,
    DEFAULT_HOLD_BIAS_LIMIT,
    DEFAULT_HORIZON_H,
    DEFAULT_INTERVAL_H,
    DEFAULT_INTERVAL_MIN,
    DEFAULT_MAX_ROOM_AGE_S,
    DEFAULT_MIN_DWELL_MIN,
    DEFAULT_MIN_MOVE_GAIN_SEK,
    DEFAULT_MIN_PRICE_COVERAGE_H,
    DEFAULT_MOVE_PENALTY,
    DEFAULT_PREHEAT_ALLOWANCE,
    DEFAULT_PRICE_TRIGGER_THROTTLE_S,
    DEFAULT_RADIATOR_EXPONENT,
    DEFAULT_RADIATOR_KW_PER_K,
    DEFAULT_ROOM_CAPACITY,
    DEFAULT_START_PENALTY,
    DEFAULT_TANK_HORIZON_H,
    DEFAULT_TANK_MAX_AGE_S,
    DEFAULT_TANK_SAMPLE_S,
    DEFAULT_TANK_START_C,
    DEFAULT_TARGET_C,
    DEFAULT_TEMP_MAX_C,
    DEFAULT_TEMP_MIN_C,
    DEFAULT_WEIGHT_TARGET,
    DOMAIN,
    MODE_ACT,
    MODE_SHADOW,
    MODES,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from . import core

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(minutes=DEFAULT_INTERVAL_MIN)
MINUTE_INTERVAL = timedelta(minutes=1)

MAIN_SCREEN = re.compile(r"^\s*\d+\.0")

_TANK_WINDOW_S = 4 * 3600.0
_TANK_MAX_POINTS = 400


class NibeoptCoordinator(DataUpdateCoordinator):
    """Coordinate nibeopt planning, measurement and entity state."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.entry = entry
        self.config: dict[str, Any] = {**entry.data, **entry.options}

        # --- Persistent state (Store) ---
        self._store: Store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._persisted: dict[str, Any] = {}

        # --- Mode (replaces input_select.nibeopt_mode) ---
        self.mode: str = MODE_SHADOW

        # --- Calibration ---
        self.calibration: dict[str, float] | None = None

        # --- Last write ---
        self.last_step: int | None = None
        self.written_at: float | None = None
        self._write_clock: float | None = None

        # --- Hold bias learning ---
        self.hold_bias: float = 0.0
        self._predict: dict[str, Any] = {"at": None, "room": None}

        # --- Echo/override detection ---
        self._echo_strikes: int = 0

        # --- Arbitrage ---
        self._arb_clock: dict[str, Any] = {"at": None, "price": None, "running": False}
        self._arb_ledger: list | None = None
        self._arb_day: str | None = None
        self._arb_acc: core.Arbitrage | None = None

        # --- Tank samples ---
        self._tank_samples: list[tuple[float, float]] = []

        # --- Stretch tracking ---
        self._stretch: dict[str, Any] = {"offset": None, "at": None, "room": None}
        self._stretch_last: dict[str, Any] | None = None

        # --- Probe ---
        self._probe: dict[str, Any] = {"until": None, "step": None}

        # --- Caches ---
        self._forecast_cache: dict[str, Any] = {"at": None, "points": []}
        self._tick_clock: datetime | None = None

        # --- Listeners (registered in async_setup) ---
        self._state_listener_unsubs: list = []

        # --- Results ---
        self.data: dict[str, Any] = self._empty_data()

    def _empty_data(self) -> dict[str, Any]:
        """Initial data structure before the first tick."""
        return {
            "mode": self.mode,
            "room_c": None,
            "outdoor_c": None,
            "price_now": None,
            "plan": None,
            "decision": None,
            "holding": True,
            "hold_reason": "startup",
            "advisories": [],
            "curve_offset": None,
            "predicted_cost": None,
            "hold_bias": 0.0,
            "calibration": None,
            "tank_c": None,
            "tank_state": "unknown",
            "tank_menu": None,
            "tank_note": "no reading yet",
            "dhw_eta": "unknown",
            "dhw_attrs": {},
            "arbitrage": None,
            "arbitrage_attrs": {},
            "arbitrage_24h": None,
            "arbitrage_24h_attrs": {},
            "arb_rows_count": 0,
            "arb_rows_attrs": {},
            "runtime_h": 0.0,
            "runtime_attrs": {},
            "stretch": None,
            "stretch_last": None,
            "fingerprint": core.fingerprint(),
            "tick_at": None,
            "price_coverage_h": 0.0,
            "weather_forecast_ok": False,
            "comfort": {},
        }

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    async def async_setup(self) -> None:
        """Load persisted state and register listeners. Called from __init__.py."""
        await self._load_persisted()
        await self._load_arb_ledger()
        self._register_listeners()

    async def _load_persisted(self) -> None:
        """Load persisted state from Store."""
        try:
            data = await self._store.async_load()
        except Exception as err:
            _LOGGER.warning("nibeopt: could not load persisted state: %s", err)
            data = None
        if data:
            self._persisted = data
            self.mode = data.get("mode", MODE_SHADOW)
            if self.mode not in MODES:
                self.mode = MODE_SHADOW
            self.last_step = data.get("last_step")
            self.written_at = data.get("written_at")
            self.hold_bias = float(data.get("hold_bias", 0.0))
            self.calibration = data.get("calibration")
            self._arb_day = data.get("arb_day")
            acc_text = data.get("arb_acc")
            if acc_text:
                self._arb_acc = core.unpack_arbitrage(acc_text)
            self._stretch_last = data.get("stretch_last")

    async def _save_persisted(self) -> None:
        """Persist current state to Store."""
        self._persisted = {
            "mode": self.mode,
            "last_step": self.last_step,
            "written_at": self.written_at,
            "hold_bias": round(self.hold_bias, 4),
            "calibration": self.calibration,
            "arb_day": self._arb_day,
            "arb_acc": core.pack_arbitrage(self._arb_acc) if self._arb_acc else None,
            "stretch_last": self._stretch_last,
        }
        try:
            await self._store.async_save(self._persisted)
        except Exception as err:
            _LOGGER.warning("nibeopt: could not save persisted state: %s", err)

    def _register_listeners(self) -> None:
        """Register state-change and time listeners."""
        # Compressor transitions — bank arbitrage stretches
        compressor = self.config.get(CONF_COMPRESSOR_ENTITY)
        if compressor:
            self._state_listener_unsubs.append(
                async_track_state_change_event(
                    self.hass, [compressor], self._handle_compressor_change
                )
            )

        # Price changes — throttled re-tick
        price = self.config.get(CONF_PRICE_ENTITY)
        if price:
            self._state_listener_unsubs.append(
                async_track_state_change_event(
                    self.hass, [price], self._handle_price_change
                )
            )

        # Panel rows — remember tank samples
        panel_entities = [
            e for e in [
                self.config.get(CONF_TANK_ROW_ENTITY),
                self.config.get(CONF_MENU_ROW_ENTITY),
            ] if e
        ]
        if panel_entities:
            self._state_listener_unsubs.append(
                async_track_state_change_event(
                    self.hass, panel_entities, self._handle_panel_change
                )
            )

        # Minute tick — publish tank forecast
        self._state_listener_unsubs.append(
            async_track_time_interval(
                self.hass, self._handle_minute, MINUTE_INTERVAL
            )
        )

    def async_shutdown(self) -> None:
        """Remove all listeners. Called from async_unload_entry."""
        for remove in self._state_listener_unsubs:
            remove()
        self._state_listener_unsubs.clear()

    # ------------------------------------------------------------------
    # Entity reading helpers
    # ------------------------------------------------------------------

    def _get_state(self, entity_id: str | None) -> str | None:
        """Read a state, returning None for missing/unknown/unavailable."""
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

    def _age_seconds(self, entity_id: str | None) -> float:
        """Seconds since the entity was last updated, or 0.0 if unknown."""
        if not entity_id:
            return 0.0
        state = self.hass.states.get(entity_id)
        if state is None:
            return 0.0
        stamp = state.last_updated
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()

    # ------------------------------------------------------------------
    # Price and weather
    # ------------------------------------------------------------------

    def _as_datetime(self, value: Any) -> datetime | None:
        """Parse a datetime from various formats."""
        if isinstance(value, datetime):
            moment = value
        else:
            try:
                moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc)

    def _quarter_floor(self, moment: datetime) -> datetime:
        """Floor to the quarter hour."""
        moment = moment.astimezone(timezone.utc)
        return moment.replace(
            minute=(moment.minute // DEFAULT_INTERVAL_MIN) * DEFAULT_INTERVAL_MIN,
            second=0,
            microsecond=0,
        )

    def _price_points(self) -> dict[datetime, float]:
        """Parse price points from the price entity's attributes."""
        attrs = self._get_attributes(self.config.get(CONF_PRICE_ENTITY))
        points: dict[datetime, float] = {}
        for key in ("raw_today", "raw_tomorrow", "raw"):
            entries = attrs.get(key) or []
            for entry in entries:
                try:
                    start = self._as_datetime(entry.get("start"))
                    value = entry.get("value")
                except (AttributeError, TypeError):
                    continue
                if start is None or value is None:
                    continue
                try:
                    points[start] = float(value)
                except (TypeError, ValueError):
                    continue
        return points

    def _price_series(self, now: datetime, intervals: int) -> tuple[list[float], float]:
        """Prices in SEK/kWh on the interval grid, from the current interval on."""
        points = self._price_points()
        start = self._quarter_floor(now)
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
        coverage_h = len(series) * DEFAULT_INTERVAL_H
        return series, coverage_h

    async def _forecast_points(self) -> list[tuple[datetime, float]]:
        """Weather forecast points, cached."""
        now = datetime.now(timezone.utc)
        cached_at = self._forecast_cache["at"]
        if cached_at is not None and (now - cached_at).total_seconds() < DEFAULT_FORECAST_CACHE_S:
            return self._forecast_cache["points"]

        points: list[tuple[datetime, float]] = []
        weather_entity = self.config.get(CONF_WEATHER_ENTITY)
        if weather_entity:
            try:
                response = await self.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"entity_id": weather_entity, "type": "hourly"},
                    blocking=True,
                    return_response=True,
                )
                payload = (response or {}).get("response", response) or {}
                entries = (payload.get(weather_entity) or {}).get("forecast") or []
                for entry in entries:
                    moment = self._as_datetime(entry.get("datetime"))
                    temperature = entry.get("temperature")
                    if moment is None or temperature is None:
                        continue
                    points.append((moment, float(temperature)))
                points.sort()
            except Exception as err:
                _LOGGER.debug("nibeopt: no weather forecast: %s", err)

        self._forecast_cache["at"] = now
        self._forecast_cache["points"] = points
        return points

    def _outdoor_series(
        self, now: datetime, count: int, forecast: list[tuple[datetime, float]]
    ) -> list[float]:
        """Outdoor temperature on the interval grid, interpolated from forecast."""
        fallback = self._get_float(self.config.get(CONF_OUTDOOR_ENTITY))
        if fallback is None:
            fallback = self._get_float(
                self.config.get(CONF_OUTDOOR_FALLBACK_ENTITY), 5.0
            )
        start = self._quarter_floor(now)
        series: list[float] = []
        for k in range(count):
            stamp = start + timedelta(minutes=DEFAULT_INTERVAL_MIN * k)
            value = None
            if forecast:
                if stamp <= forecast[0][0]:
                    value = forecast[0][1]
                elif stamp >= forecast[-1][0]:
                    value = forecast[-1][1]
                else:
                    for i in range(len(forecast) - 1):
                        left_at, left = forecast[i]
                        right_at, right = forecast[i + 1]
                        if left_at <= stamp <= right_at:
                            span = (right_at - left_at).total_seconds() or 1.0
                            share = (stamp - left_at).total_seconds() / span
                            value = left + (right - left) * share
                            break
            series.append(float(fallback if value is None else value))
        return series

    # ------------------------------------------------------------------
    # Model construction
    # ------------------------------------------------------------------

    def _actuator(self) -> core.Actuator:
        """Build the actuator from calibration or defaults."""
        if self.calibration:
            base = self.calibration.get("base", core.DEFAULT_BASE)
            readings = self.calibration.get("readings_per_step", core.READINGS_PER_STEP)
        else:
            base = float(self.config.get("base", core.DEFAULT_BASE))
            readings = float(self.config.get("readings_per_step", core.READINGS_PER_STEP))
        return core.Actuator(
            base=base,
            readings_per_step=readings,
            step_k=float(self.config.get("step_k", core.STEP_K)),
        )

    def _comfort(self) -> core.Comfort:
        """Build the comfort geometry from configured temperatures."""
        target = float(self.config.get("target_c", DEFAULT_TARGET_C))
        lowest = float(self.config.get("temp_min_c", DEFAULT_TEMP_MIN_C))
        highest = float(self.config.get("temp_max_c", DEFAULT_TEMP_MAX_C))
        return core.comfort_from_limits(
            target_c=target,
            min_c=lowest,
            max_c=highest,
            base=core.Comfort(
                preheat_allowance=float(self.config.get("preheat_allowance", DEFAULT_PREHEAT_ALLOWANCE)),
                weight_target=float(self.config.get("weight_target", DEFAULT_WEIGHT_TARGET)),
            ),
        )

    def _model(self) -> dict[str, Any]:
        """Build the plant, curve and plan config."""
        curve_points = self.config.get("curve_points")
        curve = core.Curve(points=curve_points) if curve_points else core.Curve()
        return {
            "curve": curve,
            "plant": core.Plant(
                room_capacity_kwh_per_k=float(self.config.get("room_capacity_kwh_per_k", DEFAULT_ROOM_CAPACITY)),
                envelope_kw_per_k=float(self.config.get("envelope_kw_per_k", DEFAULT_ENVELOPE_KW_PER_K)),
                radiator_kw_per_k=float(self.config.get("radiator_kw_per_k", DEFAULT_RADIATOR_KW_PER_K)),
                radiator_exponent=float(self.config.get("radiator_exponent", DEFAULT_RADIATOR_EXPONENT)),
                cop_carnot_fraction=float(self.config.get("cop_carnot_fraction", DEFAULT_COP_CARNOT_FRACTION)),
            ),
            "comfort": self._comfort(),
            "config": core.PlanConfig(
                interval_h=DEFAULT_INTERVAL_H,
                horizon_h=DEFAULT_HORIZON_H,
                move_penalty=float(self.config.get("move_penalty", DEFAULT_MOVE_PENALTY)),
                start_penalty=float(self.config.get("start_penalty", DEFAULT_START_PENALTY)),
                flow_lag_min=float(self.config.get("flow_lag_min", DEFAULT_FLOW_LAG_MIN)),
                coast_lead_min=float(self.config.get("coast_lead_min", DEFAULT_COAST_LEAD_MIN)),
                coast_max_drop_k=float(self.config.get("coast_max_drop_k", DEFAULT_COAST_MAX_DROP_K)),
            ),
        }

    # ------------------------------------------------------------------
    # Arbitrage
    # ------------------------------------------------------------------

    def _arb_rows_path(self) -> str:
        """Path to the arbitrage ledger file.

        Uses the pyscript directory for compatibility with the original
        pyscript app's data file, so existing measurement history is
        preserved across the migration.
        """
        return self.hass.config.path("pyscript", ARB_ROWS_FILENAME)

    async def _load_arb_ledger(self) -> None:
        """Load the arbitrage ledger from disk. Called from async_setup."""
        def _read() -> list:
            try:
                with open(self._arb_rows_path(), "r") as f:
                    return json.loads(f.read())
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                return []
        
        rows = await self.hass.async_add_executor_job(_read)
        self._arb_ledger = rows if isinstance(rows, list) else []

    def _arb_rows(self) -> list:
        """Read the arbitrage ledger from memory cache.

        The file is loaded once in async_setup via the executor; this method
        only reads the in-memory cache, so it never blocks the event loop.
        """
        if self._arb_ledger is None:
            self._arb_ledger = []
        return list(self._arb_ledger)

    def _arb_rows_save(self, rows: list, now_s: float) -> list:
        """Save the arbitrage ledger. File write is scheduled in the executor."""
        kept = core.prune_stretches(rows, now_s, DEFAULT_ARB_WINDOW_H + 2.0)
        self._arb_ledger = kept
        path = self._arb_rows_path()
        
        def _write() -> None:
            tmp = path + ".tmp"
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(tmp, "w") as f:
                    f.write(json.dumps(kept))
                os.replace(tmp, path)
            except OSError as err:
                _LOGGER.warning("nibeopt: could not write arb ledger: %s", err)
        
        self.hass.async_add_executor_job(_write)
        return kept

    def _arb_accumulator(self) -> tuple[str, core.Arbitrage]:
        """The day's accumulator, reset on a new day."""
        day = datetime.now().date().isoformat()
        if self._arb_day != day:
            return day, core.Arbitrage()
        return day, self._arb_acc or core.Arbitrage()

    def _arb_seed(self) -> None:
        """Start the arbitrage stopwatch from now."""
        if self._arb_clock["at"] is None:
            self._arb_clock["at"] = datetime.now(timezone.utc).timestamp()
            self._arb_clock["price"] = self._get_float(self.config.get(CONF_PRICE_ENTITY))
            self._arb_clock["running"] = (
                self._get_state(self.config.get(CONF_COMPRESSOR_ENTITY)) == "on"
            )

    def _arb_bank(self, now_s: float) -> float:
        """Bank the stretch since the last bank. Returns minutes banked."""
        if self._arb_clock["at"] is None:
            return 0.0
        minutes = (now_s - self._arb_clock["at"]) / 60.0
        if minutes <= 0.0:
            return 0.0

        day, accumulator = self._arb_accumulator()
        accumulator = core.attribute(
            accumulator,
            price=self._arb_clock["price"],
            minutes=minutes,
            running=self._arb_clock["running"],
        )
        self._arb_day = day
        self._arb_acc = accumulator

        rows = core.append_stretch(
            self._arb_rows(),
            now_s,
            self._arb_clock["price"],
            minutes,
            self._arb_clock["running"],
            DEFAULT_ARB_WINDOW_H + 2.0,
        )
        self._arb_rows_save(rows, now_s)
        self._arb_clock["at"] = now_s
        return minutes

    def _arb_data(self) -> dict[str, Any]:
        """Compute all arbitrage data for publishing."""
        now_s = datetime.now(timezone.utc).timestamp()
        electric_kw = float(self.config.get("electric_kw", DEFAULT_ELECTRIC_KW))

        # Day arbitrage
        day, accumulator = self._arb_accumulator()
        day_report = core.summarise(accumulator, electric_kw=electric_kw)

        # Rolling 24h arbitrage
        rows = self._arb_rows()
        rolling = core.rolling_arbitrage(
            rows,
            now_s,
            hours=DEFAULT_ARB_WINDOW_H,
            interval_min=DEFAULT_INTERVAL_MIN,
            electric_kw=electric_kw,
        )

        # Series rows for the dashboard
        series_rows = []
        for slot in rolling.get("series", []):
            try:
                series_rows.append({"t": int(slot[0]), "price": slot[1], "run": slot[2]})
            except (TypeError, ValueError, IndexError):
                continue

        # Ledger info
        span_h = 0.0
        last_end = None
        if rows:
            try:
                first_start = float(rows[0][0]) - float(rows[0][2]) * 60.0
                span_h = round((now_s - first_start) / 3600.0, 2)
                last_end = int(float(rows[-1][0]))
            except (TypeError, ValueError, IndexError):
                pass

        return {
            "arbitrage": day_report.get("arbitrage"),
            "arbitrage_attrs": {
                "day": day,
                "mean_price": day_report.get("mean_price"),
                "runtime_price": day_report.get("runtime_price"),
                "run_h": day_report.get("run_h"),
                "clock_h": day_report.get("clock_h"),
                "saving_sek": day_report.get("saving_sek"),
                "skipped_h": day_report.get("skipped_h"),
                "electric_kw": electric_kw,
                "note": day_report.get("note"),
            },
            "arbitrage_24h": rolling.get("arbitrage"),
            "arbitrage_24h_attrs": {
                "window_h": rolling.get("hours"),
                "clock_h": rolling.get("clock_h"),
                "run_h": rolling.get("run_h"),
                "skipped_h": rolling.get("skipped_h"),
                "mean_price": rolling.get("mean_price"),
                "runtime_price": rolling.get("runtime_price"),
                "kwh": rolling.get("kwh"),
                "saving_sek": rolling.get("saving_sek"),
                "headroom_price": rolling.get("headroom_price"),
                "headroom_sek": rolling.get("headroom_sek"),
                "note": rolling.get("note"),
                "series": json.dumps(series_rows),
                "series_fields": "t,price,run",
            },
            "arb_rows_count": len(rows),
            "arb_rows_attrs": {
                "span_h": span_h,
                "last_end": last_end,
                "path": self._arb_rows_path(),
            },
            "runtime_h": day_report.get("run_h", 0.0),
            "runtime_attrs": {
                "day": day,
                "clock_h": day_report.get("clock_h"),
            },
        }

    # ------------------------------------------------------------------
    # Tank / DHW
    # ------------------------------------------------------------------

    def _tank_reading(self) -> float | None:
        """The hot water temperature from the panel, or None."""
        return core.tank_temperature(
            self._get_state(self.config.get(CONF_TANK_ROW_ENTITY)),
            self._get_state(self.config.get(CONF_MENU_ROW_ENTITY)),
            core.PANEL_MENU_HOT_WATER,
        )

    def _tank_remember(self) -> float | None:
        """Keep a rolling window of tank samples."""
        value = self._tank_reading()
        if value is None:
            return None
        now = datetime.now(timezone.utc).timestamp()
        points = self._tank_samples
        sample_s = float(self.config.get("tank_sample_s", DEFAULT_TANK_SAMPLE_S))
        if not points or now - points[-1][0] >= sample_s:
            points.append((now, value))
        else:
            points[-1] = (points[-1][0], value)
        cutoff = now - _TANK_WINDOW_S
        while points and (points[0][0] < cutoff or len(points) > _TANK_MAX_POINTS):
            points.pop(0)
        return value

    def _tank_start_c(self) -> float:
        """The tank temperature at which a charge starts."""
        value = self._get_float(
            self.config.get("tank_start_entity"),
            float(self.config.get("tank_start_c", DEFAULT_TANK_START_C)),
        )
        if value is None:
            value = float(self.config.get("tank_start_c", DEFAULT_TANK_START_C))
        return max(20.0, min(60.0, value))

    def _tank_data(self) -> dict[str, Any]:
        """Compute tank temperature and DHW forecast data."""
        points = self._tank_samples
        menu = core.panel_menu(self._get_state(self.config.get(CONF_MENU_ROW_ENTITY)))
        max_age = float(self.config.get("tank_max_age_s", DEFAULT_TANK_MAX_AGE_S))
        horizon_h = float(self.config.get("tank_horizon_h", DEFAULT_TANK_HORIZON_H))

        if not points:
            return {
                "tank_c": None,
                "tank_state": "unknown",
                "tank_menu": menu,
                "tank_note": "no reading yet; the panel has to be on menu 1.0",
                "dhw_eta": "unknown",
                "dhw_attrs": {"start_c": self._tank_start_c(), "note": "no reading from the panel"},
            }

        now = datetime.now(timezone.utc).timestamp()
        age = now - points[-1][0]
        temperature = points[-1][1]

        if age > max_age:
            return {
                "tank_c": None,
                "tank_state": "unknown",
                "tank_menu": menu,
                "tank_note": f"panel is elsewhere; last reading {int(age / 60)} min ago",
                "dhw_eta": "unknown",
                "dhw_attrs": {
                    "start_c": self._tank_start_c(),
                    "tank_c": round(temperature, 1),
                    "note": "last reading too old",
                },
            }

        state_name, hours = core.dhw_forecast(
            points, self._tank_start_c(), max_horizon_h=horizon_h
        )

        tank_attrs = {
            "menu": menu,
            "age_min": round(age / 60.0, 1),
            "samples": len(points),
            "window_h": _TANK_WINDOW_S / 3600.0,
            "charging": state_name == "charging",
        }

        if state_name == "charging":
            dhw_eta = "charging"
            dhw_attrs = {
                "start_c": self._tank_start_c(),
                "tank_c": round(temperature, 1),
                "note": "the pump is filling the tank; the house gets nothing meanwhile",
            }
        elif state_name == "due" and hours is not None:
            due = datetime.now(timezone.utc) + timedelta(hours=hours)
            dhw_eta = due.astimezone().strftime("%H:%M")
            dhw_attrs = {
                "hours": round(hours, 2),
                "start_c": self._tank_start_c(),
                "samples": len(points),
                "tank_c": round(temperature, 1),
            }
        else:
            dhw_eta = "unknown"
            dhw_attrs = {
                "start_c": self._tank_start_c(),
                "tank_c": round(temperature, 1),
                "note": f"not due inside {horizon_h} h",
            }

        return {
            "tank_c": round(temperature, 1),
            "tank_state": state_name,
            "tank_menu": menu,
            "tank_note": None,
            "tank_attrs": tank_attrs,
            "dhw_eta": dhw_eta,
            "dhw_attrs": dhw_attrs,
        }

    # ------------------------------------------------------------------
    # Stretch tracking
    # ------------------------------------------------------------------

    def _stretch_update(self, now: datetime, offset: int | None, room: float | None, outdoor_c: float | None) -> None:
        """Record how the house answers a held offset."""
        if offset is None:
            return
        if self._stretch["offset"] != offset:
            self._finish_stretch(now, room, outdoor_c)
            self._stretch = {"offset": offset, "at": now, "room": room}

        at = self._stretch["at"]
        start = self._stretch["room"]
        hours = 0.0
        if at is not None:
            hours = (now - at).total_seconds() / 3600.0
        drop = 0.0
        if start is not None and room is not None:
            drop = start - room

        self.data["stretch"] = {
            "hours": round(hours, 2),
            "offset": offset,
            "room_start": round(start, 2) if start is not None else None,
            "room_now": round(room, 2) if room is not None else None,
            "drop_k": round(drop, 2),
            "budget_k": float(self.config.get("coast_max_drop_k", DEFAULT_COAST_MAX_DROP_K)),
            "outdoor_c": round(outdoor_c, 1) if outdoor_c is not None else None,
        }

    def _finish_stretch(self, now: datetime, room: float | None, outdoor_c: float | None) -> None:
        """Publish the stretch that just ended."""
        at = self._stretch["at"]
        start = self._stretch["room"]
        offset = self._stretch["offset"]
        if at is None or start is None or offset is None or room is None:
            return
        hours = (now - at).total_seconds() / 3600.0
        if hours < 0.25:
            return
        self._stretch_last = {
            "hours": round(hours, 2),
            "offset": offset,
            "room_start": round(start, 2),
            "room_end": round(room, 2),
            "drop_k": round(start - room, 2),
            "budget_k": float(self.config.get("coast_max_drop_k", DEFAULT_COAST_MAX_DROP_K)),
            "outdoor_c": round(outdoor_c, 1) if outdoor_c is not None else None,
            "ended": now.isoformat(),
        }
        self.data["stretch_last"] = self._stretch_last

    # ------------------------------------------------------------------
    # Hold-bias learning
    # ------------------------------------------------------------------

    def _learn(self, now: datetime, room: float | None) -> float:
        """Feed the plan's prediction error into the hold bias."""
        bias = self.hold_bias
        at = self._predict["at"]
        predicted = self._predict["room"]
        if at is None or predicted is None or room is None:
            return bias
        if self.mode != MODE_ACT:
            return bias
        age = (now - at).total_seconds()
        if age < 300.0 or age > 1800.0:
            return bias
        bias = core.hold_bias_update(
            bias_steps=bias,
            error_c=room - predicted,
            hours=age / 3600.0,
            gain_steps_per_k_h=float(self.config.get("hold_bias_gain", DEFAULT_HOLD_BIAS_GAIN)),
            deadband_c=float(self.config.get("hold_bias_deadband_c", DEFAULT_HOLD_BIAS_DEADBAND_C)),
            limit_steps=float(self.config.get("hold_bias_limit", DEFAULT_HOLD_BIAS_LIMIT)),
        )
        self.hold_bias = bias
        return bias

    # ------------------------------------------------------------------
    # Probe
    # ------------------------------------------------------------------

    def _probe_step(self, now: datetime) -> int | None:
        """The offset a running probe has asked for, or None."""
        until = self._probe["until"]
        if until is None:
            return None
        if now.timestamp() > until:
            _LOGGER.warning("nibeopt: probe finished, handing the knob back to the plan")
            self._probe = {"until": None, "step": None}
            return None
        return self._probe["step"]

    async def async_probe(self, depth: int = 4, hours: float = 3.0) -> dict[str, Any]:
        """Hold an offset below the hold for a few hours, to measure a coast."""
        now = datetime.now(timezone.utc)
        if self.mode != MODE_ACT:
            return {"ok": False, "reason": "mode_" + self.mode}

        hours = max(0.25, min(6.0, float(hours)))
        depth = max(1, min(7, int(depth)))

        actuator = self._actuator()
        model = self._model()
        outdoor = self._get_float(self.config.get(CONF_OUTDOOR_ENTITY), 5.0)
        target = self._comfort().target_c
        hold = core.hold_step_estimate(
            target_c=target,
            outdoor_c=outdoor or 5.0,
            bias_steps=self.hold_bias,
            actuator=actuator,
            curve=model["curve"],
            plant=model["plant"],
        )
        step = actuator.clamp(hold - depth)
        self._probe = {"step": step, "until": now.timestamp() + hours * 3600.0}
        _LOGGER.warning(
            "nibeopt: probe holding offset %+d for %.2f h (hold %+d, target %.1f C)",
            step, hours, hold, target,
        )
        return {"ok": True, "step": step, "hold": hold, "depth": depth, "hours": hours}

    # ------------------------------------------------------------------
    # State-change listeners
    # ------------------------------------------------------------------

    @callback
    def _handle_compressor_change(self, event) -> None:
        """Bank the stretch that just ended, then republish arbitrage."""
        self._arb_seed()
        now_s = datetime.now(timezone.utc).timestamp()
        self._arb_bank(now_s)
        self._arb_clock["price"] = self._get_float(self.config.get(CONF_PRICE_ENTITY))
        self._arb_clock["running"] = (
            self._get_state(self.config.get(CONF_COMPRESSOR_ENTITY)) == "on"
        )
        # Update arbitrage data and notify entities
        arb = self._arb_data()
        self.data.update(arb)
        self.async_set_updated_data(self.data)

    @callback
    def _handle_price_change(self, event) -> None:
        """Throttled re-tick on price change."""
        now = datetime.now(timezone.utc)
        last = self._tick_clock
        throttle = float(self.config.get("price_trigger_throttle_s", DEFAULT_PRICE_TRIGGER_THROTTLE_S))
        if last is not None and (now - last).total_seconds() < throttle:
            return
        self.hass.async_create_task(self.async_request_refresh())

    @callback
    def _handle_panel_change(self, event) -> None:
        """Remember a tank sample when the panel redraws."""
        self._tank_remember()

    @callback
    def _handle_minute(self, now: datetime) -> None:
        """Publish tank and DHW forecast every minute."""
        self._tank_remember()
        tank = self._tank_data()
        self.data.update(tank)
        self.async_set_updated_data(self.data)

    # ------------------------------------------------------------------
    # Main tick
    # ------------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        """Run one planning tick."""
        now = datetime.now(timezone.utc)
        self._tick_clock = now

        # Seed and bank arbitrage on every tick
        self._arb_seed()
        self._arb_bank(now.timestamp())
        self._arb_clock["price"] = self._get_float(self.config.get(CONF_PRICE_ENTITY))
        self._arb_clock["running"] = (
            self._get_state(self.config.get(CONF_COMPRESSOR_ENTITY)) == "on"
        )

        # Read inputs
        room = self._get_float(self.config.get(CONF_ROOM_ENTITY))
        outdoor_now = self._get_float(self.config.get(CONF_OUTDOOR_ENTITY))
        price_now = self._get_float(self.config.get(CONF_PRICE_ENTITY))
        knob_reading = self._get_float(self.config.get(CONF_KNOB_ENTITY))

        intervals = int(round(DEFAULT_HORIZON_H / DEFAULT_INTERVAL_H))
        prices, coverage_h = self._price_series(now, intervals)
        forecast = await self._forecast_points()
        outdoor_ok = bool(forecast)

        data = self._empty_data()
        data["mode"] = self.mode
        data["room_c"] = room
        data["outdoor_c"] = outdoor_now
        data["price_now"] = price_now
        data["hold_bias"] = round(self.hold_bias, 3)
        data["calibration"] = self.calibration
        data["fingerprint"] = core.fingerprint()
        data["tick_at"] = now.isoformat()
        data["price_coverage_h"] = round(coverage_h, 2)
        data["weather_forecast_ok"] = outdoor_ok
        data["curve_offset"] = self.last_step

        # Arbitrage data
        data.update(self._arb_data())

        # Tank data
        data.update(self._tank_data())

        # Comfort geometry
        comfort = self._comfort()
        data["comfort"] = {
            "target_c": round(comfort.target_c, 2),
            "band_low": round(comfort.band_low, 2),
            "band_high": round(comfort.band_high, 2),
            "floor": round(comfort.floor, 2),
        }

        # Need room data and prices to plan
        if room is None or not prices:
            reason = "no_room_data" if room is None else "no_prices"
            data["holding"] = True
            data["hold_reason"] = reason
            _LOGGER.warning("nibeopt: holding (%s)", reason)
            self.data = data
            return data

        # Build outdoor series
        outdoor_series = self._outdoor_series(now, len(prices), forecast)

        # Learn the hold bias
        bias = self._learn(now, room)
        data["hold_bias"] = round(bias, 3)

        # Build model and actuator
        actuator = self._actuator()
        model = self._model()

        # Origin step
        origin = core.origin_step(actuator, self.last_step, knob_reading)

        # Run the planner in the executor
        plan = await self.hass.async_add_executor_job(
            lambda: core.make_plan(
                room_c=room,
                prices=prices,
                outdoor=outdoor_series,
                current_step=origin,
                actuator=actuator,
                hold_bias_steps=bias,
                **model,
            )
        )

        # Plan series for the dashboard
        series_rows = []
        for k in range(len(plan.offsets)):
            moment = now + timedelta(minutes=DEFAULT_INTERVAL_MIN * k)
            room_k = plan.room[k] if k < len(plan.room) else plan.room[-1]
            series_rows.append({
                "t": int(moment.timestamp() * 1000),
                "offset": int(plan.offsets[k]),
                "room": round(float(room_k), 2),
                "price": round(float(prices[k]), 3) if k < len(prices) else None,
                "outdoor": round(float(outdoor_series[k]), 1) if k < len(outdoor_series) else None,
            })

        data["plan"] = {
            "first_step": plan.first_step,
            "cost": round(plan.cost, 2),
            "hold_cost": round(plan.hold_cost, 2) if plan.hold_cost is not None else None,
            "move_gain": round(plan.hold_cost - plan.cost, 2) if plan.hold_cost is not None else None,
            "feasible": plan.feasible,
            "min_room": round(plan.min_room, 2),
            "hold_step": plan.hold_step,
            "hold_equilibrium": round(plan.hold_equilibrium, 2) if plan.hold_equilibrium is not None else None,
            "coast_depth": plan.coast_depth,
            "notes": list(plan.notes),
            "candidates": [f"{s:+d} at {c}" for s, c in plan.candidates],
            "origin_step": origin,
            "series": json.dumps(series_rows),
            "series_fields": "t,offset,room,price,outdoor",
        }
        data["predicted_cost"] = round(plan.cost, 2)

        # Record what the plan predicts for the next tick's learning
        self._predict["at"] = now
        self._predict["room"] = plan.room[1] if len(plan.room) > 1 else None

        # Health check
        emulation_on = self._get_state(self.config.get(CONF_EMULATION_SWITCH)) == "on"
        polled = self._get_state(self.config.get(CONF_POLLED_ENTITY)) == "on"
        screen_row = self._get_state(self.config.get(CONF_SCREEN_ROW_ENTITY)) or ""
        main_screen = bool(MAIN_SCREEN.match(screen_row))
        room_age_s = self._age_seconds(self.config.get(CONF_ROOM_ENTITY))

        since_write_s = core.write_age_s(
            now.timestamp(),
            self._write_clock,
            self.written_at,
        )

        policy_config = core.PolicyConfig(
            max_room_age_s=float(self.config.get("max_room_age_s", DEFAULT_MAX_ROOM_AGE_S)),
            min_price_coverage_h=float(self.config.get("min_price_coverage_h", DEFAULT_MIN_PRICE_COVERAGE_H)),
            min_dwell_s=float(self.config.get("min_dwell_min", DEFAULT_MIN_DWELL_MIN)) * 60.0,
            min_move_gain_sek=float(self.config.get("min_move_gain_sek", DEFAULT_MIN_MOVE_GAIN_SEK)),
        )

        health = core.Health(
            mode=self.mode,
            emulating=emulation_on,
            display_polled=polled,
            main_screen=main_screen,
            room_age_s=room_age_s,
            price_coverage_h=coverage_h,
            observed_reading=knob_reading,
            last_step=self.last_step,
            since_write_s=since_write_s,
        )

        # Echo/override detection
        disagrees = core.echo_disagrees(
            actuator,
            self.last_step,
            knob_reading,
            since_write_s,
            policy_config.echo_grace_s,
        )
        self._echo_strikes = self._echo_strikes + 1 if disagrees else 0
        health = core.Health(
            mode=health.mode,
            emulating=health.emulating,
            display_polled=health.display_polled,
            main_screen=health.main_screen,
            room_age_s=health.room_age_s,
            price_coverage_h=health.price_coverage_h,
            observed_reading=health.observed_reading,
            last_step=health.last_step,
            since_write_s=health.since_write_s,
            override_strikes=self._echo_strikes,
        )

        # Decide
        decision = core.decide(
            plan=plan,
            health=health,
            actuator=actuator,
            config=policy_config,
        )

        advisories = list(decision.advisories)
        if not outdoor_ok:
            advisories.append("no weather forecast: using the current outdoor temperature")

        # Probe outranks the plan
        probe_step = self._probe_step(now)
        probe = core.probe_decision(probe_step, self.mode, self.last_step)
        if probe_step is not None and probe is None:
            _LOGGER.warning(
                "nibeopt: probe holding %+d dropped, mode is %s", probe_step, self.mode
            )
            self._probe = {"until": None, "step": None}
        if probe is not None:
            advisories.append(f"probe: holding offset {probe_step:+d} for the measurement")
            decision = core.probe_decision(probe_step, self.mode, self.last_step, advisories)

        data["decision"] = {
            "write": decision.write,
            "step": decision.step,
            "reason": decision.reason,
            "advisories": advisories,
            "demote": decision.demote,
        }
        data["advisories"] = advisories
        data["holding"] = not decision.write
        data["hold_reason"] = decision.reason

        # Write if the decision says so
        wrote = None
        if decision.write:
            write_script = self.config.get(CONF_WRITE_SCRIPT)
            if write_script:
                try:
                    _, script_service = write_script.split(".", 1)
                    await self.hass.services.async_call(
                        "script",
                        script_service,
                        {"curve_step": decision.step},
                        blocking=True,
                    )
                    written_now = datetime.now(timezone.utc).timestamp()
                    self._write_clock = written_now
                    self.written_at = written_now
                    self.last_step = decision.step
                    wrote = decision.step
                    data["curve_offset"] = wrote
                    _LOGGER.info(
                        "nibeopt: wrote offset %+d (was %s) cost %.2f SEK min room %.1f C",
                        decision.step, self.last_step, plan.cost, plan.min_room,
                    )
                except Exception as err:
                    _LOGGER.error("nibeopt: write rejected: %s", err)
                    advisories.append(
                        f"write of offset {decision.step:+d} rejected: {err}"
                    )
                    data["advisories"] = advisories
                    data["decision"]["reason"] = "write_rejected"
                    data["decision"]["write"] = False
                    data["holding"] = True
                    data["hold_reason"] = "write_rejected"

        # Stretch tracking
        commanded = wrote if wrote is not None else self.last_step
        self._stretch_update(now, commanded, room, outdoor_now)

        # Demote to shadow if needed
        if decision.demote and self.mode == MODE_ACT:
            self.mode = MODE_SHADOW
            data["mode"] = self.mode
            _LOGGER.warning("nibeopt: demoted to shadow (manual override detected)")

        # Persist state
        await self._save_persisted()

        self.data = data
        return data

    # ------------------------------------------------------------------
    # Public API for entities and services
    # ------------------------------------------------------------------

    async def async_set_mode(self, mode: str) -> None:
        """Set the operating mode."""
        if mode in MODES:
            self.mode = mode
            self.data["mode"] = mode
            await self._save_persisted()
            self.async_set_updated_data(self.data)
            # Immediate re-tick on mode change
            await self.async_request_refresh()

    async def async_run_tick(self) -> dict[str, Any]:
        """Manually trigger a tick."""
        await self.async_request_refresh()
        return self.data

    def update_config_value(self, key: str, value: float) -> None:
        """Update a numeric config value (from number entities)."""
        self.config[key] = value
        self.async_set_updated_data(self.data)
