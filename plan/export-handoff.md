# Second-place export and production handoff

**Changed conclusion. Lunar replication no longer helps the race.** The $455M credit used below came from a load that, with real nights, 71% drill duty and three-battery machines, completes no set in 4,000 ticks. The required $319,693 per tick is therefore still to be found in full. Biopharma, not fiber, is now the best repeated export at the nearby grades ($11.38M against $10.99M). The hold stands.

**Keep the 5 t return policy unchanged. Protect repair stock and resolve the lunar ship fault first.** The best repeated export sequence in this sample earns about $11.38M under favorable assumptions. It cannot close a $950M gap. No purchase, mission change or deployment was made by this study. The separate controller can still act. Check current authorization and ledger before considering any live step.

[Offline optimizer](../tools/export_frontier.py) · [Replay inputs](export-screen-input.json) · [Results](export-screen.json) · [Growth limits](growth-review.md) · [Receipt format](export-chain.md)

## Race and evidence

At standings tick 126375, rank 3 trailed second by $950.12M with 4,665 ticks to the epoch boundary. This boundary is a planning horizon. Over 976 ticks we earned $103,475 NEV per tick against $219,499. Keeping those rates requires an additional $319,693 per tick to pass. The 4,000-tick replication scenario credits nothing at 0.4% or 2% grade with 500,000 t available and 75% recovery, so the whole increment remains.

The public order book at 126384 had zero resting orders and zero recent trades. Credit no orbital revenue without a matched counterparty, custody and settlement. The local simulation reference in docs-v2/actions.md requires physical Earth return and provenance for export spot sales. The sector index of $105,000/t applies to PGMs. Refined rare material quotes $58,500/t. The catalog's carbonyl recipe requires a PGM deposit. No qualifying assay has been confirmed here. A sector with zero supply does not establish sale throughput.

## Reproduce

Run from the repository root on branch industry/growth-review. The frozen replay needs no credentials. The committed fixture supplies physics when the local docs-v2 catalog is absent.

```sh
.venv/bin/python -m tools.export_frontier > /tmp/export-screen.json
.venv/bin/python -m pytest -q tests/test_export_frontier.py tests/test_export_chain.py
```

For a fresh study, use the existing read-only industry watcher. Wait for a complete cycle, then obtain the free public order book alongside the local board, catalog and ranks. Capture rejects a spread above 32 ticks. Use a new local directory for each run. Never commit the raw snapshots, ledger or tokens.

```sh
study=$(mktemp -d)
cp data/industry/{board,catalog,ranks}.json "$study/"
curl -fsS --max-time 15 https://space-race.durableintel.com/v1/market/orderbook -o "$study/book.json"
.venv/bin/python -m tools.export_frontier --capture "$study" > "$study/input.json" &&
.venv/bin/python -m tools.export_frontier --input "$study/input.json" > "$study/results.json"
```

The history source defaults to data/industry/decisions.db opened read-only. Missing matched observations suppress the operations comparison or pace calculation. Treat an empty operations section as unknown. The CLI uses cached physics and orbital elements for transfer planning. Revalidate trajectories against a current catalog before relying on them.

## What the optimizer found

All amounts are simulation dollars. Expected cash excludes displacement of existing revenue and appraisal changes. Actual incremental NEV requires a matched baseline and observed score.

| Product | Best 5 t campaign net | Best 25 t campaign net at 2% | Repeated net at 2% | Repeated net at nearby survey grade |
|---|---:|---:|---:|---:|
| Refined rare | −$1.74M | −$1.74M | $0 | $0 |
| Thorium isotopes | −$1.73M | −$1.73M | $0 | $0 |
| ZBLAN fiber | −$1.34M | +$1.76M | $7.07M | $10.99M |
| Biopharma | −$1.13M | +$0.43M | $6.22M | $11.38M |
| Semiconductors | −$1.39M | +$0.34M | $1.69M | $6.02M |

Limits apply per return. Zero repeated net means skipping a losing strategy. The single campaign chooses the highest positive cash rate or smallest loss. Repeated campaigns optimize cumulative cash across fixed lot sizes, replan transfer windows, deplete deposits and carry expected cash forward. No overlapping runs or mixed-product lines. The 223 feasible campaign candidates use the existing warmup, driver, tug, return and price models. They assume 12 extractors, two processors, two drivers, installed lines, 65% surface duty, a 200-tick setup allowance, 500 t ore and 500 t ice, 90% success on each leg and 10% price haircut. Assumed processing excludes unmeasured heat and power interruptions. Equipment availability, loaded return qualification and settlement remain unverified.

The nearby 23% rare and 18% ice cell is a proxy. At those grades, two 24.6 t fiber returns per campaign repeated four times outperformed the fastest three-line campaign over the full reserve. The first two-line campaign needs 123.2 t ore, 36.9 t refined material, 121.2 t tug fuel and $3.52M up front. The cheapest positive fiber lot tested at 2% costs $2.65M before setup. Under 0.4% rare grade, half production, 60% return success and 25% haircut, every tested product lost money. Adding $5M setup at 2% requires $9.50M for the first winning-sequence campaign and breaks even on campaign three. No spending case passes stress.

## Next agent assignments

1. **Flight and mining** — Check the latest ledger, fuel mix, fault, remaining tanker slots and confirmed landing. At pulse 126427 the ship was still at Freeflyer with a fault and 77% health. Seven tanker slots were recorded including three advance flights. Recompute the window and assess actual grades, reserves and isolated appraisal before using the replication cases.
2. **Belt logistics** — Test lighter seeds or staged delivery. The 24 t solar package exceeded sampled outbound capacity at Vesta (18.55 t), Ceres (15.52 t), Psyche (15.48 t) and Pallas (1.27 t). The grid samples departures every 50 ticks and 4,500–21,000 flight hours every 750 hours with the reference hydrogen nuclear stage. Even a feasible outbound leg needs a measured deposit, operating power, financed return stage and verified Earth delivery. No asteroid revenue is credited.
3. **Manufacturing and settlement** — Validate 24.6 t loaded return and two uninterrupted yards offline. Verify supply, stock, warmup, provenance and all costs. Use tools.export_settlement.reconcile with the chosen best or repeated_first_lot and normalized events. Reject sales without matched production and return. Compare actual NEV change to an equivalent unmodified interval. Stop on unverified revenue, insufficient reserves or negative downside.
4. **Orbital operations** — At the frozen pulse Return had 162 ticks of stock after repairs against a 170-tick target. Keep the existing supply mix. Potential savings of $9,644 per tick became losses of $7,636 under stress. A 10% delivered power increase modeled +$2,181 gross per tick, while 10% more compute gave −$1,384 after repricing. Measure delivered output against prices across multiple windows before any duty change. No extra capacity or reduction in compute has been authorized.
