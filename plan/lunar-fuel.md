# Lunar fuel optimizer handoff

The local expedition and growth planners use [the fuel model](../company/fuel.py). No service was started or deployed for this work. The replay is offline. Existing tanker counts, qualification requirements, dispatch checks and retry ceilings remain in force.

## Why the mine missed departure 120990

In the saved ledger through tick 121053, the first six failed refueling receipts reported total propellant above 240 t. The next six reported hydrogen above the dedicated 34.32 t limit. The last refusal projected 40.13 t of hydrogen. The old code added a 5% cushion after compensating for the entire wait and checked neither final compartment. Clamping the initial burn estimate at 240 t also obscured trajectories requiring a larger stage.

The same ledger records six tankers against the six allowed for moon-mine-1. The last five carried 3.05 to 10.33 t of hydrogen apiece. At tick 121053 the controller reported a 34.319 t LH2 deficit for a later window. This historical deficit came from the old calculation. Re-evaluate with fresh ship and depot inventories. A timing fix cannot create missing fuel, and the local code does not reset the count.

## Local behavior

- Evaluate the uncapped transfer, landing reserve and departure margin for the actual payload. Compare windows using remaining tanker allowance, estimated delivery time, number of flights, shortfall and boil-off adjusted mass.
- Compute oxygen and hydrogen requirements independently. The active heavy stage holds 205.68 t oxygen and 34.32 t hydrogen. Quantize loads down to kilograms, leaving one kg of compartment headroom. An existing load meeting the projected need requires no refuel.
- Recompute depot allocations each observation, prioritizing earlier departures. Hold fuel at the depot until the projected load fits and at most 16 ticks remain. Allow at least three ticks for the command and observation. A fresh onboard reading must establish readiness.
- The tanker planner uses only a current-tick shortage. It schedules around a 14-tick estimated delivery cadence, prioritizes oxygen for bulk deliveries, and limits each load to 54 t. This cadence is an estimate. The actual launch queue, weather, contact, competing use and cryogenic losses can move a departure.
- These rules assume the existing 0.0023 per-tick hydrogen decay model for both ship and depot. The depot is not assumed lossless. Within-cycle allocation covers expeditions, not unrelated consumers. Tanker availability and arrival are not guaranteed.

## Reproduce the missed window

From the repository root, run the following local checks.

```sh
.venv/bin/python -m tools.fuel_replay
.venv/bin/python -m tools.fuel_replay --depot-lh2 0
.venv/bin/python -m pytest -q tests/test_fuel.py
```

The [saved replay](fuel-replay.json) uses the historical departure and 96-hour flight time, the saved node fixture and a 36 t payload. The initial onboard 36.8 t LOX and 5.68 t LH2, depot 220 t LOX and 54 t LH2, one-tick receipt delay and uninterrupted contact are scenario assumptions. No tanker arrives in this replay.

At tick 120878, trying to cover the entire wait onboard would require 40.861 t hydrogen before the optional margin. The modeled load first fits at 120954. The optimizer instead requests one top-up at 120974. At departure the modeled margins are 9.464 t oxygen and 1.563 t hydrogen. Zero depot hydrogen correctly leaves this example unready. This is a fuel check, not evidence of a live departure or landing.
