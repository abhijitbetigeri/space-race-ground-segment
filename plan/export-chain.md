# Lunar supply and orbital exports

*Recomputed 2026-12-23 with the corrected physics: the ranking and the hold are unchanged. The return leg to Freeflyer costs 4.57 km/s at 120 h whenever it leaves, with a 1% margin in place of 20%, so campaigns are shorter and cheaper.*

[Campaign search](../tools/export_chain.py) · [Settlement checker](../tools/export_settlement.py) · [Full schedule](export-chain.json) · [Sensitivity results](export-sensitivity.json) · [Survey evidence](lunar-survey.json)

## Decision for the next agent

Keep this offline. Hold the current five-tonne return plan. The strongest scenario to validate is three synchronized ZBLAN optical fiber lines. It uses lunar refined rare material and Earth silicon. It avoids shipping water, which changes the ranking from the earlier orbital-only price screen. No production order, dispatch, purchase, configuration change or service hook is part of this tool.

| Single campaign scenario | Lines | Duration in ticks | Expected cash change |
|---|---:|---:|---:|
| Five-tonne return limit, smallest loss | 4 | 94 | −$970,902 |
| Nearby survey, 25 t per return allowed | 3 | 206 | +$4,715,409 |
| Lower grades of 0.02 rare and 0.05 ice | 2 | 465 | +$2,074,083 |
| Slower production and weaker sales, smallest loss | 1 | 110 | −$955,385 |
| $5M setup charged once, smallest loss | 3 | 206 | −$284,591 |

The positive case assumes an already equipped mine and vehicles available for the quoted costs. The best modeled $22,890 per tick is a single campaign average. It excludes gaps between campaigns and any impact on existing revenue. No increase in leaderboard score has been measured.

## What one campaign requires

1. At Malapert Ridge, mine 180.8 t of rare earths. Run 113 refinery batches. Keep 33.9 t of coproduct metals and 0.24 t of refined surplus on the surface.
2. Fire 54 t of refined material into lunar orbit over five firing ticks with two assumed drivers. The model charges about 35.1 MWh of shot energy. The catch at llo_depot must work.
3. Load one 54 t shipment at the depot. The selected flight departs at 121030, as soon as the shipment is there, and reaches leo_freeflyer at 121044. The model calls for 151.53 t of hydrolox. The quoted delivered fuel price is $8,000/t. The campaign breaks even around $39,118/t with the other assumptions fixed.
4. Use three independent Earth vehicles. Each supplies 28 t silicon, pairs it with 18 t refined rare material and returns 24 t of fiber from 40 batches. All three lines share a quiet interval without modeled arrival or departure maneuvers. The waits use the full 40-tick allowance. A delay can invalidate the schedule.
5. Require traced Earth returns and sale receipts for each vehicle. The model quotes $4.253M of costs against $8.969M of probability-weighted proceeds. It charges the shared shipment once and the three Earth vehicles individually.

## Observed data and assumptions

The read-only archive with 435 survey cells had a latest order tick of 120896. The nearest available cell was at −75°, 0°, about 11° from Malapert Ridge. Its rare-earth and ice readings were 0.23 and 0.18, with noise sigma 0.14. These are survey proxies. The site yield and remaining reserves are unknown. Market inputs use tick 120738, with fleet data one tick earlier. These historical inputs must be refreshed for a current decision.

The planner assumes 12 extractors, two processors, 65% effective surface duty and two driver rigs with six arrays and four battery banks each. Extraction and refining are sequential. The driver model uses the saved lunar lighting curve, battery capacity and per-module shot limits. Catch is assumed one tick later. Sustained mining power, heat, storage, construction costs, staging vehicles, docking, isolation and reserve tonnage need independent confirmation. Depot fuel is costed as delivered supply. No depot fuel factory or delivery mission is simulated.

The search tests a grid of lot sizes and combinations over one to four lines, a 150-tick departure window and 60–132 hour transfer times at 12-hour intervals. It checks payload, propellant, aggregate spending, existing reservations, cash floor, repair reserves and scheduling. It ranks profitable candidates by expected net cash per elapsed tick and loss cases by smallest total loss. It does not optimize over every possible lot, parallel tug fleet or overlapping campaigns. The three-to-twelve build capacity observed earlier measures construction only. Concurrent export lines remain hypothetical.

Base probabilities are 90% for the shared transfer and 90% for each return, with a 10% price haircut and full costs charged on failure. The stress case uses half the manufacturing rate, 60% return success and a 25% haircut. The startup case allows a $12M campaign budget and $15M assumed cash to measure the impact of $5M startup costs. These are scenario values only.

## Reproduce

Use the existing local docs-v2/catalog.json consumed by tools/mine.py and the local Bend rule engine. The catalog is ignored by Git. The commands below read files and print JSON.

```sh
.venv/bin/python -m tools.export_chain --start-tick 120896 --survey plan/lunar-survey.json --return-t 25
.venv/bin/python -m tools.export_chain --start-tick 120896 --survey plan/lunar-survey.json --return-t 5
.venv/bin/python -m tools.export_chain --start-tick 120896 --return-t 25 --rare-grade .02 --ice-grade .05
.venv/bin/python -m tools.export_chain --start-tick 120896 --survey plan/lunar-survey.json --return-t 25 --production-rate .5 --return-success .6 --haircut .25
.venv/bin/python -m tools.export_chain --start-tick 120896 --survey plan/lunar-survey.json --return-t 25 --setup-usd 5000000 --budget 12000000 --cash 15000000
.venv/bin/python -m pytest -q tests/test_export_chain.py
```

Pass --market with a minimized orbital-market snapshot to replace the frozen price input. A survey file overrides grade flags. The campaign dates above are replay examples.

## Receipt reconciliation

Run `python -m tools.export_settlement plan/export-chain.json receipts.json --lines 3` on a normalized JSON array of events from one campaign. This does not parse raw game packets. Supply verified receipt identifiers and actual money received. Each row needs receipt, tick, confirmed and kind. Production, return and sale rows also need line, flight, product and tonnes. Sales and expenses need usd. Accepted kinds are produced, returned, sold and expense. Split multi-part receipts using distinct stable identifiers. The checker skips identical duplicates and unconfirmed events, rejects conflicting records and limits credits by flight, product and traced mass. The recorded cash delta is incomplete until every expense is represented.

Before considering any live action, confirm the site assay, available mining and driver hardware, catch and fuel supply, isolated production rate, fuel for loaded reentry, provenance-backed sales and the cost of equipping the route. A simulated schedule is not proof of any of these conditions.
