# Orbital upkeep and lunar replacement review

**Changed conclusion. The 24.9 t load is no longer recommended: it cannot start a mine.** Its 3.8 t of avionics is less than the 4.38 t that the three-battery miner and refinery need, so it completes no set in any of its 328 simulated cases (previously 82 of 82 starts succeeded at every salvage fraction). The 23.7 t load fails the same way. Only the load with 6 t parts, 4 t silicon and 5.1 t avionics grows, in 48 of 82 arrival phases, and only to 2 sets. The old 4.1 and 4.15 km/s limits allow no departure: the cheapest flight costs 4.57 km/s at 120 h. Staging is no longer the obstacle: at 4.6 km/s all three loads fit three oxygen lifts, where the 30.8 t load did not before.

The active working configuration at tick 124025 listed moon-mine-1 as abandoned and moon-mine-2 on hold. This describes configuration, not a confirmed scrap receipt. The review branch preserves its existing controller settings. No dispatch, policy change, deployment, resource transfer or expenditure is part of this monitor.

## Recommendation

Keep the hold. Drop the 24.9 t and 23.7 t candidates. Any replacement needs at least 4.38 t avionics for the first two machines, daylight at landing and a limit of at least 4.57 km/s. The payloads below are with the old 15.7 t one-battery kit. The production trials use the 19.7 t three-battery factory, which adds 4 t. Check actual depot inventories above protected levels, stage condition, ascent and descent qualification at this mass, and an updated transfer before any new decision. Preserve station maintenance first. The empty-depot cases require new supplies and cannot proceed under the no-spend instruction.

| Payload | Silicon | Oxygen target | Nominal margin across three lifts | Final hydrogen estimate | Matching dry stock for one final lift |
|---|---:|---:|---:|---:|---:|
| 30.8 t | 4 t | 159.680 t | 2.320 t | 39.394 t | 13.494 t |
| 24.9 t | 2 t | 141.655 t | 20.345 t | 35.935 t | 4.135 t |
| 23.7 t | 0.8 t | 137.989 t | 24.011 t | 35.232 t | 2.232 t |

Use the [staging calculation](../tools/priority_watch.py) for a 4.6 km/s maximum, 30 t arriving oxygen, 4% reserve and three 54 t prepositioning flights. A 1 t completion tolerance leaves 3.320 t of slack on the original manifest. The final supply estimate assumes zero arriving hydrogen, 17 ticks of waiting losses, 15% margin plus 3 t, and retaining 8 t silicon and 5 t avionics. Existing stock only offsets matching requirements. Actual depot leaks, pad conflicts and cargo distribution can require more flights. No unverified inventory is credited. The ship-only gap in the dashboard uses the minimum modeled burn across the full 150-tick scan and ignores mixture and losses. A positive gap rules out that ship flying alone in that interval. A zero gap cannot clear departure.

## Production evidence

Reproduce the [984 scenarios](lunar-stress.json) with `.venv/bin/python -m tools.lunar_stress`. The 410-tick trials cover all 82 arrival phases, four salvage fractions and three manifests at assumed 2% rare grade using the standard miner. Each fraction scales both metals and parts. The 24.9 t and 23.7 t candidates built no set in any of their 656 cases. The heaviest load built up to 2 sets in 48 of 82 phases at every salvage fraction and none in the other 34. Before the correction the 24.9 t candidate passed 82 of 82 phases with 7–9 sets, and the heaviest load passed every phase. Results assume storage, working salvage, sustained deposits and correctly operating equipment. No actual lunar grade or profitability has been established. See the [measured interval requirements](lunar-production.md).

## Local monitoring

Run one writer with `.venv/bin/python -m tools.industry_watch --refresh --watch 120 --stream`. The optional stream mode uses two free GET requests per refresh through the existing client. It stores a filtered summary under ignored data/industry. It never requests billed company state, standalone telemetry, actions or test-stand runs. It selects the active lunar mine or a held replacement by name, excluding abandoned plans. Check the board and ledger ticks. A stale or mismatched pulse cannot supply ship fuel. A pulse reports combined fuel only.

Income rates use the change in cumulative gross revenue over the displayed pulse span. Fault counts cover reported compute and power stations only. The parts forecast reserves 1.1 t per station below the configured repair threshold and flags 0.32 t avionics demand below 66% health. It then projects 0.04 t per active station per tick against the 170-tick target. This conservative stress check can double count some routine maintenance. It excludes future fabrication and deliveries. Negative margin is an alert, not evidence of a stockout. No repairs are ordered.

Use `.venv/bin/python -m pytest -q tests/test_priority_watch.py tests/test_industry_watch.py tests/test_lunar_production.py tests/test_race_intel.py` for focused regression checks.
