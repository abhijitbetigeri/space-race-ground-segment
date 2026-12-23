# Malapert production and replication

**Changed conclusion. The factory must land in daylight, and growth is about a quarter of what was forecast.** With real night cooling, 71% drill duty and the three-battery machines, a landing at nightfall (phase 54) loses the factory in all six cases tested. From a day start at 2% rare grade the load finishes 2 sets in 410 ticks, not 8, worth $0.60M at materials credit, not $2.76M. All of this is simulated. The model lands `mn_factory_s_v3` (19.7 t), so the ship carries 34.8 t. The held mission now names `mn_seed_v3` (15.35 t), which this study does not model.

The [production model](../tools/lunar_production.py) runs offline inside the [industrial watch](industrial-watch.md). It places no orders and has no deployment path. The review branch’s controller configuration is unchanged. For the later manifest observed locally (30.8 t with the old one-battery kit), reproduce the [saved results](malapert-results.json) with the explicit cargo fixture.

```sh
.venv/bin/python -m tools.lunar_production --manifest plan/malapert-cargo.json
.venv/bin/python -m pytest -q tests/test_lunar_production.py tests/test_industry_watch.py
```

Without the flag the CLI and dashboard use the checkout’s moon-mine-1 configuration. The saved fixture assumes the 19.7 t three-battery factory kit, 6 t structural parts, 4 t silicon and 5.1 t avionics. Verify the actual payload before interpreting results.

## Gates in operating order

1. Check matched departure and arrival receipts. At standings tick 123931 the ledger showed no lunar site, 15 of 15 tankers used and no inferred stock-covered departure among five tank-compatible options. No expansion was authorized. Check fresh stock and preserve orbital repair reserves. Do not reset tanker counters.
2. Verify deployment, storage, recovered material and a local assay. A small miner and refinery together consume 33.1 t parts and 4.38 t avionics. The manifest lacks 27.1 t parts before salvage. Assuming a landed stage yields the same 24.2 t parts and 36.3 t metals as the orbital model, 2.9 t parts are still missing and must be made before the refinery can be built. Without salvage this manifest cannot bootstrap in the model.
3. Confirm extraction, smelting, parts and avionics output before expansion. A further miner, refinery and factory require 47.4 t parts and 6.89 t avionics. One complete set means three functional roles in the model. Matched ledger counts represent construction only. They cannot prove continuing operation or material origin.
4. Measure the incremental value of replication against a matched interval without growth. Keep actual cash settlement separate. Preserve the no-spend instruction and treat any transfer, paid flight or controller change as out of scope.

## Interpretation

Each paired run covers 410 ticks after assumed deployment. Both sides start with the same seed and cargo. Salvage, when modeled, becomes available at tick 16, subject to storage. The reference keeps the starter operating. The experimental policy adds at most one unit per tick and begins a set only with enough free inventory and cumulative local fabrication net of repairs to cover the set count. This is a proposed policy in the simulator, independent of live dispatch. The alternate miner role switches to rare extraction with a 15 t regolith buffer, then back at 4 t regolith or 6 t rare ore. It assumes free policy switching.

The simulator uses the existing VM programs, battery, thermal, storage and repair model, a drill at 71% of its clean rate, linear yields, sustained deposits, 91% regolith and two starting light phases. Rare grade is an assumption. Only one no-salvage control was run. At 2% rare with salvage, the standard day-start run finished its first set at +209 and two by +410. The modeled difference was $22K with no unit credit, $0.60M with materials credit and $0.92M with import credit. At 8% it finished eleven. Inventory retains the simulator’s ground valuation even in the zero unit credit case. At 0.4% neither start completed a set by +410. The comparison excludes shared mission costs and never represents total mission profit. The current pace comparison uses the selected leaderboard window. It does not extrapolate beyond the trial or guarantee a tie.

## Measured interval

The monitor reads successful local builds on the matching mine and expansions linked to known assembly IDs from a read-only company backup. See the builds function for local receipt identifiers, formatted as order key followed by slash and zero-based action index. Missing or unmatched records suppress credit. Raw receipts remain local.

An optional private file at data/industry/lunar-appraisal.json supplies evidence missing from the backup. Provide site, integer start and end ticks, units_added and the exact receipts list for the interval excluding start and including end. Set isolated and complete to true only after verifying comparable site activity and full cost coverage. Each of before, after, control_before and control_after needs numeric USD assets, inventory, cumulative sales and cumulative expenses. The control is a matched non-expanding operation over the same ticks. Exclude internal transfers already reflected in inventory. Include all incremental external costs once. Do not use whole-company score changes or catalog prices as isolated measurements.

The measured result is the change in assets plus inventory plus sales less expenses, minus the same change for the control. The monitor checks receipt coverage and units against the ledger but cannot independently certify external appraisals or the quality of a control. Without evidence, measured incremental NEV remains pending.
