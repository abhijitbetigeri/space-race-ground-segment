# Malapert recovery and orbital capacity review

*Recomputed 2026-12-23 with the corrected physics: ice delivery is 4–7% cheaper and the hold stands. Every route still costs at least twice the $7,234/t ceiling.*

**Hold spending and builds.** At tick 135903, the free Malapert theater reported one wreck, zero working factory units and no water ice field. The direct assay and measured extraction yield remain unknown. The previous solar study's delivered ice ceiling moves with launch and fuel prices.

[Replay inputs](ice-input.json) · [Results](ice-results.json) · [Model](../tools/ice_review.py) · [Tests](../tests/test_ice_review.py)

## P0 · Restore a viable factory

The departure receipt was stamped 135823. The ship appeared at Malapert in the 135841 stream pulse. At 135891 the parts factory had zero health and a thermal fault dating to 135845. Its fault record showed 201.1 K, a 20 kW heater command and zero reported power ratio. The historical ridge light model places the fault in darkness. The fault record alone cannot establish the exact failure sequence.

Observed supplies covered the small factory bill of 11.5 t structural parts and 2.15 t avionics. The planner excludes wrecks and requires a working fabricator for local construction. Spare materials alone cannot restart it. The complete theater page at 135924 showed zero packed kits and the same wreck. Before proposing any new lift, verify whether a zero-health wreck can be repaired under the simulation rules. Do not scrap the unit or submit a repair as a diagnostic.

The monitor screens a replacement against measured flux, the starter's 3.5 kW base plus 20 kW heater, and a conservative 20 ticks of remaining daylight. Missing light data fails the screen. This is an independent research threshold. Live settings may differ. The 850 kWh battery alone covers about 4.19 ticks at full heater draw before cold derating. Validate a full light and dark cycle, including heater duty and cell temperature above 218 K, before proposing another shipment. No controller changes are included.

## P1 · Ice delivery economics

The closest available survey cell moved to −85°, 0°, about 1.025° from the site. Its raw ice reading is 2.19 with reported noise sigma 0.14. No conversion to a mass fraction is established. The monitor retains direct Malapert ice assays seen in the sampled stream and compares explicit inventory readings from consecutive complete theater pages. Missing ice stays unknown. Gaps in the sampled stream can miss events. Require an isolated operating interval with known duty, extractor count and receipts for consumption and transfers to measure gross yield.

The ten-batch Freeflyer ceiling was **$7,234/t** at tick 135903. These are modeled costs for 27 t loaded, assuming 12 extractors at 65% duty, two solar mass drivers, $3,000 per surface tick through dispatch to lunar orbit, an available $420,000 tug and $8,000/t lunar propellant. The planner searches 150 departure ticks with the export model's boil-off allowance. The flight costs 4.57 km/s at any departure tick. The lit launch windows can dominate the extraction duration.

| Assumed yield factor | Dig ticks | Dedicated cost per delivered tonne | Spare payload cost per delivered tonne |
|---|---:|---:|---:|
| 0.05 | 29 | $50,920 | $18,867 |
| 0.18 | 9 | $50,920 | $18,867 |
| 1.00 | 2 | $46,920 | $14,867 |
| 0.18 with 10% cargo loss | 9 | $56,578 | $20,963 |

Spare payload assumes the same trip already covers the tug and base burn. Only incremental propellant and surface operations are charged. At 0.18 the shared trip needs fuel at or below $1,447/t. There is no verified carrier, spare capacity, mine, launcher or lunar fuel reserve. Capital for those assets, standby costs and failure risk would raise the estimate. Defer Earth-orbit ice delivery. Evaluate local lunar consumption first if reliable production becomes available.

## P1 · Grow inside existing assemblies

At half of assumed appraisal credit, the existing Freeflyer bank could add 27 units in batches of 12, 12 and 3 without opening a station. This consumes 224.1 t of parts and 45.09 t avionics and protects 226.8 t of additional maintenance stock. After 40 ticks of modeled upkeep the one-time NEV sensitivity is +$197,127 at half credit, +$2,394,927 at full credit and −$2,000,673 at zero credit. Return selects no expansion at half credit. No power revenue is assigned to these banks.

Verify that policy permits expanding a stack while the hub exceeds its new-station limit. Match a single existing expansion receipt to a clean before-and-after valuation before considering any paid experiment. The minimum assumed appraisal fraction is 45.52% of 1.10 times list price, or 0.50 of list. Units built in orbit scored 0.793 and 0.798 of list (receipts at ticks 121408 and 121426). At 0.79 the same 27 units would add about $1.16M by interpolation. The half-credit row stays as the cautious case. Protect existing commitments and verify current inventory again.

## Replay

Run with the project environment active. Capture uses the local checkout's mission configuration, ledger backup and monitor files. The saved capture uses moon-mine-3. A checkout targeting an earlier mission will omit unmatched surface evidence. The dashboard refreshes independently of the saved replay.

```sh
python -m tools.ice_review
python -m pytest -q tests/test_ice_review.py
python -m tools.ice_review --capture data/industry > /tmp/ice-input.json
python -m tools.ice_review --input /tmp/ice-input.json
```
