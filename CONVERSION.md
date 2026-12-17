# nibeopt: pyscript → native integration conversion

## Why

HACS has no native "pyscript" category — none of its categories (`integration`,
`plugin`, `appdaemon`, `python_script`, `template`, `theme`) install files to
`config/pyscript/`. The only way to make nibeopt installable via HACS is to
convert it to a proper custom integration.

## What stays the same

- **`nibeopt_core.py`** (2,195 lines, pure Python, zero HA imports) is copied
  unchanged to `custom_components/nibeopt/core.py`. All 136 tests pass against it.
- The planning algorithm, plant model, comfort geometry, arbitrage accounting —
  all of the decision logic — is untouched.

## What changes

The pyscript app (`pyscript/nibeopt.py`, 1,630 lines) is rewritten as a native
integration. Pattern map:

| pyscript | native HA |
|---|---|
| `state.get(entity)` | `hass.states.get(entity_id)` |
| `state.set(entity, val, attrs)` | Entity classes + `async_write_ha_state()` |
| `state.persist(entity, default)` | `homeassistant.helpers.storage.Store` |
| `@time_trigger("cron(...)")` | `DataUpdateCoordinator` update interval |
| `@state_trigger("a or b")` | `async_track_state_change_event` |
| `@service` | `async_register_admin_service` |
| `service.call(d, s, **kw)` | `hass.services.async_call(d, s, kw)` |
| `os.open/read/write` | standard `open()` / `pathlib` |
| in-memory dicts | instance variables on the coordinator |
| `input_select.nibeopt_mode` helper | native `select` entity |
| `input_number.nibeopt_*` helpers | native `number` entities |
| `pyscript.nibeopt_*` entities | native `sensor` / `binary_sensor` entities |

## What disappears (pyscript-specific concerns)

- **Stale-code detection** (ADR-0010): native code loads once at startup.
- **Superseded-instance detection** (ADR-0010): proper `async_unload_entry`.
- **Interpreter limits** (ADR-0005): no genexp/@property/f-string restrictions.
- **255-char state limit** (ADR-0022): native attributes have no such cap.
- **`task.executor` unusable**: `hass.async_add_executor_job` works normally.
- **Inline planning on event loop** (5.2 s measured): moves to the executor.

## Phases

### Phase 1 — Skeleton (done)
- [x] Repo split with history preserved
- [x] `hacs.json`, `manifest.json`
- [x] `const.py` with all defaults
- [x] `config_flow.py` with entity pickers
- [x] `coordinator.py` — minimal tick: read entities, run planner, store results
- [x] `sensor.py` — plan, curve_offset, predicted_cost, hold_bias
- [x] `binary_sensor.py` — holding
- [x] `select.py` — mode (off/shadow/advise/act)
- [x] `number.py` — target, temp_min, temp_max
- [x] `strings.json`
- [x] All files parse; core verified standalone; 136 tests pass

### Phase 2 — Full conversion (done)
- [x] Coordinator: price series parsing, weather forecast, outdoor interpolation
- [x] Coordinator: health checks, echo/override detection, decide() integration
- [x] Coordinator: write path (script call with curve_step)
- [x] Coordinator: arbitrage (day + 24h rolling, compressor transitions)
- [x] Coordinator: tank/DHW reading and forecast
- [x] Coordinator: stretch tracking, hold-bias learning
- [x] Coordinator: probe service
- [x] Coordinator: persistence (Store for state, file for arb ledger)
- [x] All 14 sensor entities with full attributes
- [x] Binary sensor: holding
- [x] Select: mode (off/shadow/advise/act)
- [x] Number: target, temp_min, temp_max, dhw_charge_start
- [x] State-change listeners (compressor, price, panel) + minute tick
- [x] Services: `nibeopt.run`, `nibeopt.probe` + `services.yaml`
- [x] `translations/en.json`
- [x] All core.* call signatures verified against the core module
- [x] All 136 core tests still pass

### Phase 3 — Polish (done)
- [x] Config flow: two-step (entities + parameters), comprehensive options flow
- [x] README rewritten for the native integration
- [x] Removed pyscript-specific files (pyscript/, ha/, root nibeopt_core.py,
      test_pyscript_subset.py)
- [x] Tests updated to import from the integration package (127 tests pass)
- [x] Makefile and pyproject.toml updated
- [x] strings.json and translations/en.json updated for two-step config flow
- [ ] GitHub repo creation + first release (user action required)

## Final structure

```
nibeopt/
├── hacs.json                      # HACS manifest
├── README.md                      # User documentation
├── CONVERSION.md                  # This file
├── LICENSE                        # MIT
├── Makefile                       # make test / make check / make lint
├── pyproject.toml                 # uv/pytest config
├── custom_components/
│   └── nibeopt/
│       ├── __init__.py            # Setup, unload, service registration
│       ├── manifest.json          # Integration manifest
│       ├── const.py               # Constants and defaults
│       ├── config_flow.py         # Two-step config flow + options
│       ├── coordinator.py         # Full tick: plan, decide, write, measure
│       ├── core.py                # Pure Python decision core (unchanged)
│       ├── sensor.py              # 14 sensor entities
│       ├── binary_sensor.py       # Holding binary sensor
│       ├── select.py              # Mode selector
│       ├── number.py              # 4 temperature/charge helpers
│       ├── services.yaml          # Service definitions
│       ├── strings.json           # Config flow strings
│       └── translations/
│           └── en.json            # UI translations
├── tests/                         # 127 core tests
├── docs/adr/                      # 22 architecture decision records
└── GLOSSARY.md                    # Nibe bus vocabulary (reference)
```
