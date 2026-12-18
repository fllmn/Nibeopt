# nibeopt

Price-aware curve-offset control for a Nibe VVM300 heat pump, as a native
Home Assistant custom integration installable via [HACS](https://hacs.xyz).

nibeopt moves exactly one thing — the VVM300's *Förskjutning värmekurva* knob —
to shift heating into cheap hours. It scores a bounded set of preheat/coast
schedules against the knob's real, quantised range, enforces a comfort floor,
and refuses to write whenever the data, the panel, or another writer makes the
plan unsafe.

```
Nordpool 15-min prices ─┐
weather forecast ───────┼─> nibeopt planner ─> integer curve offset
room temperature ───────┤   (candidate search, 24 h, 15 min)
outdoor temperature ────┘                 │
                                          ▼
                       script.vvm300_set_heat_curve_displace (curve_step)
                                          │
                                          ▼
                            nibemote2 → VVM300 knob → curve → house
```

This is a native integration converted from the original
[pyscript app](https://github.com/fllmn/Nibemote/tree/main/nibeopt). The
decision core (`core.py`) is unchanged — pure Python, zero HA dependencies,
136 tests. The app layer was rewritten from pyscript's interpreted environment
to HA's native entity/coordinator model. See [CONVERSION.md](CONVERSION.md)
for the pattern map.

## Installation

### Via HACS (recommended)

1. Add this repository as a custom repository in HACS:
   - HACS → Integrations → ⋮ → Custom repositories
   - URL: `https://github.com/fllmn/Nibeopt`
   - Category: `Integration`
2. Click **Install** on the nibeopt card.
3. Restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration → nibeopt**.

### Manual

Copy `custom_components/nibeopt/` to your HA config's `custom_components/`
directory and restart.

## Prerequisites

nibeopt reads from and writes to entities provided by other integrations:

| Entity | Purpose |
|---|---|
| Nordpool price sensor | 15-min electricity prices with `raw_today`/`raw_tomorrow` attributes |
| Room temperature sensor | The room the comfort band is judged on |
| Outdoor temperature sensor | Current outdoor temperature |
| Weather entity | Forecast for the planning horizon (optional but recommended) |
| nibemote2 entities | Display emulation switch, polled sensor, screen rows, knob number, compressor running |
| `script.vvm300_set_heat_curve_displace` | The guarded write path (see below) |

The write script must accept a `curve_step` field (integer, −10…+10). The
original script definition is in
[Nibemote](https://github.com/fllmn/Nibemote/blob/main/nibeopt/ha/vvm300_set_heat_curve_displace.yaml).
It quantises the step to an encoder reading (base 128, 12.75 readings/step,
1.9 K/step), checks the display is on a main screen, writes the knob, and waits
for the echo.

## Configuration

The config flow has two steps:

1. **Entity mapping** — pick the sensors and switches nibeopt reads and the
   script it writes through.
2. **Parameters** — set the plant model and comfort geometry. All of these can
   be changed later from the integration's **Options**.

### Modes

The `select.nibeopt_mode` entity controls behaviour:

| Mode | Behaviour |
|---|---|
| `off` | No writes, no advisories; the plan is still computed |
| `shadow` | Plan published, nothing written — the default after every restart |
| `advise` | As shadow, with the offset it would have written advertised |
| `act` | The plan's first offset is written to the knob |

**Start in `shadow`.** Watch the plan for a few days before switching to `act`.

### Comfort helpers

Four `number` entities let you tune the comfort geometry without editing code:

| Entity | Meaning | Default |
|---|---|---|
| `number.nibeopt_target` | Temperature to hold | 21.5 °C |
| `number.nibeopt_temp_min` | Coldest a coast may reach (hard floor) | 19.5 °C |
| `number.nibeopt_temp_max` | Warmest before the preheat allowance | 22.5 °C |
| `number.nibeopt_dhw_charge_start` | Tank temperature that triggers a charge forecast | 40 °C |

The band's lower edge is derived as the midpoint of floor and target, so moving
the target moves the whole shape.

## Entities

### Sensors

| Entity | Contents |
|---|---|
| `sensor.nibeopt_plan` | The offset the plan wants now. Attributes carry the full 24 h `series` (JSON), costs, feasibility, candidates, comfort geometry, and the core fingerprint |
| `sensor.nibeopt_curve_offset` | The offset actually commanded — the durable record |
| `sensor.nibeopt_predicted_cost` | Plan cost in SEK over the horizon |
| `sensor.nibeopt_advisories` | Count, with messages as an attribute |
| `sensor.nibeopt_calibration` | Knob calibration: `base,readings_per_step` |
| `sensor.nibeopt_tank_c` | Hot water temperature from the panel (menu 1.0) |
| `sensor.nibeopt_dhw_eta` | `charging`, a clock time, or `unknown` |
| `sensor.nibeopt_arbitrage` | The day's achieved arbitrage in SEK/kWh |
| `sensor.nibeopt_arbitrage_24h` | Rolling 24 h arbitrage with the plottable `series` |
| `sensor.nibeopt_arb_rows` | Ledger count, with `span_h` and `last_end` |
| `sensor.nibeopt_runtime_h` | Compressor hours so far today |
| `sensor.nibeopt_hold_bias` | The slow correction to the hold, in steps |
| `sensor.nibeopt_stretch` | The offset currently held and what the room has done |
| `sensor.nibeopt_stretch_last` | The last held offset that finished |

### Other entities

| Entity | Type | Purpose |
|---|---|---|
| `binary_sensor.nibeopt_holding` | binary_sensor | `on` when deliberately not writing, with `reason` |
| `select.nibeopt_mode` | select | off / shadow / advise / act |
| `number.nibeopt_target` | number | Target temperature slider |
| `number.nibeopt_temp_min` | number | Coldest allowed slider |
| `number.nibeopt_temp_max` | number | Warmest allowed slider |
| `number.nibeopt_dhw_charge_start` | number | DHW charge threshold |

## Services

| Service | Description |
|---|---|
| `nibeopt.run` | Manually trigger a planning tick |
| `nibeopt.probe` | Hold an offset below the hold for 0.25–6 h to measure a coast. Fields: `depth` (1–7 steps), `hours` |

## How it decides

The planner (`core.py`) enumerates candidate schedules drawn around the hold —
the offset whose equilibrium holds the target — simulates each against a 1R1C
house model with a radiator law and Carnot-style COP, and prefers the cheapest
that leaves the house able to hold the comfort band.

Key mechanics, each documented in `docs/adr/`:

- **One step = 1.9 K** of flow setpoint. The knob is an absolute encoder
  (0–255, base 128, 12.75 readings/step). The planner works in the actuator's
  own integer units (ADR-0001).
- **Candidate search, not DP.** ~31 distinct candidates over 96 intervals
  (ADR-0004).
- **The hold is the anchor.** Every candidate is drawn around the offset that
  holds the target, not around offset 0 (ADR-0017).
- **A write has to be worth making.** Inside a one-hour dwell, a change must
  beat holding by 1 SEK. A step change costs 1.0 SEK, a reversal another 0.5
  (ADR-0015, ADR-0019).
- **The coast is graded.** Deep (−2 to −4), mild (0), and preheat (+2, +4)
  tiers read off a 3 h moving average of prices (ADR-0008).
- **The hold bias learns.** A slow integral of the plan's own prediction error
  corrects the model without a refit (ADR-0017).
- **Echo/override detection.** A foreign write is detected when the knob echo
  disagrees on two consecutive ticks, past a 90 s grace window (ADR-0011,
  ADR-0012).

## Development

```bash
make test    # run the 136 core tests
make check   # same as test
```

The core (`custom_components/nibeopt/core.py`) is pure Python and tested in a
plain interpreter. The integration layer (coordinator, entities, config flow)
requires Home Assistant to test.

## Relationship to Nibemote

nibeopt was split from [Nibemote](https://github.com/fllmn/Nibemote), which
provides the ESPHome firmware that impersonates the VVM300 panel on the Nibe
bus. nibeopt depends on nibemote2's entities but not on its code. The original
pyscript version remains in Nibemote's `nibeopt/` directory for reference.

## License

MIT. See [LICENSE](LICENSE).
