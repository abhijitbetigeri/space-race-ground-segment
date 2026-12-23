# Orbital manufacturing and market intelligence

**Offline analysis only.** No orders or deployment. Use [the input snapshot](orbital-input.json), [base results](orbital-results.json) and [stress results](orbital-stress.json) together. Snapshots cover market tick 120738 and fleet tick 120737. The comparison market tick is 119722.

## Operating decision

Prioritize finding a verified source of refined rare material and water ice for Freeflyer. At current modeled prices, the five-tonne return limit leaves little room for error. Investigate larger returns only if input availability, load, fuel, undisturbed production, provenance and settlement can all be verified. The configured product is metals. The routes below are hypothetical alternatives and do not change the configuration.

### Freeflyer estimates

| Product | Return limit | Batches | Sale cargo | Expected net per flight | Expected net per tick |
|---|---:|---:|---:|---:|---:|
| Biopharma | 5 t | 11 | 4.95 t | $77,234 | $2,758 |
| Optical fiber | 5 t | 8 | 4.80 t | −$270,130 | −$10,390 |
| Semiconductors | 5 t | 9 | 4.95 t | −$370,084 | −$14,234 |
| Biopharma | 50 t | 39 | 17.55 t | $1,983,247 | $37,420 |
| Optical fiber | 50 t | 42 | 25.20 t | $1,400,237 | $25,004 |
| Semiconductors | 50 t | 39 | 21.45 t | $621,622 | $11,729 |

The 39-batch biopharma case requires 9.77 t of refined rare material, 31.22 t of water ice and 7.82 t of silicon including loading buffers. The combined cost of the first two inputs must stay below $2,664,902 to break even under base assumptions, keeping the modeled rocket, fuel and silicon costs unchanged. Count all incremental sourcing and delivery costs exactly once. Without water, fiber is worth examining if 18.92 t of refined rare material can be sourced for less than $2,744,312 total. These thresholds leave no safety margin at equality.

At 60% success, a 25% sale haircut, half a batch per tick before mastery and 32 other ticks per cycle, every modeled option loses money. The best large biopharma case at Freeflyer loses $605 per tick. Check observed receipts before relying on any expected profit. At $37,420 per tick a single base-case line would cover only about 9% of the earlier $419,000 per tick growth gap to second. A cash margin is not a direct measurement of score growth.

## Capacity and maintenance

Existing Freeflyer receipts established a construction ceiling of three builds per tick at one yard unit, six at two and twelve at four. The two-to-four expansion recorded $322,000 in additional basis. This validates construction scaling over these observations only. Recipe throughput remains unknown.

Holding 170 ticks of parts at 0.04 t per station per tick and 20 t of avionics leaves 352.4 t of parts and 18.04 t of avionics at Freeflyer. Seven alternative mixes fit, charging a further 6.8 t of parts in reserve per added unit. One yard plus nine solar banks would consume 85.7 t of parts and 17.7 t of avionics. Their list basis is $1.493M. Replacing the inputs on Earth costs an estimated $1.104M before transport. Basis is not realized profit. Additional yard capacity would be idle for this one batch since even ten units fit the observed twelve-build ceiling.

LEO Return falls short by 384.1 t of parts and 13.96 t of avionics under these assumptions. Hold expansion there in this model. The public board reports station rows rather than aggregate unit counts. The estimate excludes unreported on-site metals, silicon, commitments and repair needs per stacked unit. Reconcile real inventories and maintenance demand before making decisions.

## Market evidence

Zero-gravity manufacturing supply rose from 1.12 to 28.29 t between the two snapshots while the index price fell 0.26%. The energy index fell 13.19% and compute rose 5.44%. Two observations cannot establish a sustained trend or identify sellers. The order book reported zero open orders and zero recent trades over its 32-tick window. The model gives no credit for peer liquidity.

The public price list does not establish buyability. The repository's fake world includes a refusal path for refined rare material and water ice. Preserve a hold until supply is confirmed. For existing flight records, match input custody, recipe output, returned tonnes, inventory changes at Earth and actual sale receipts to the same flight. Exclude prior inventory and fallback cargo. Do not infer a complete trade from stand success.

## Reproduction and assumptions

Run from the project root. The saved input fixture contains the selected public fields and local assumptions, so offline reruns need no credentials.

```sh
.venv/bin/python -m tools.orbital_market
.venv/bin/python -m tools.orbital_market --rate .5 --transit 32 --success .6 --haircut .25
.venv/bin/python -m pytest -q tests/test_orbital_market.py
```

For an updated offline analysis, supply a directory with catalog.json, book.json and board.json from the [catalog](https://space-race.durableintel.com/v1/catalog), [order book](https://space-race.durableintel.com/v1/market/orderbook) and [public board](https://huggingface.co/datasets/abhijitbetigeri/space-race-ground-segment-live/resolve/main/status.json). Use --directory data/market and optionally --previous PATH to an older catalog. Add --snapshot to print only the minimized input. The tool rejects inputs over 32 ticks apart and never fetches data.

The search ranks integer batches within the configured $5M trial budget, 40 production ticks and vehicle mass limits. The base model assumes one batch per tick before catalog mastery, 16 additional ticks, a $420,000 rocket estimate times the port multiplier, 90% successful settlement and a 10% sale haircut. It integrates the exponential ask curve over each purchase using port prices, half-spread and an 8% procurement allowance. The current export price is adjusted for incremental supply using the sector demand curve. Failed flights lose their full modeled cost. Costs exclude extra refueling, downtime beyond the assumed cycle, maintenance displacement, opportunity costs and any additional mission-specific charges. Volume, input access, price persistence, and successful export are assumptions. A research candidate is never an execution signal.
