# Solar power and lunar fuel handoff

**Changed conclusion. A power farm in medium orbit now fits the transfer, and GEO is much cheaper.** Hops inside the Earth system are priced lower: 5.60 km/s to MEO (was 8.85) and 4.17 to GEO (was 5.34), with a 1% margin in place of 20%. MEO goes from no design to $15.71M nominal and $3.50M stressed gain. GEO goes from $11.79M to $22.52M nominal, with three tanker lifts in place of five. Both stay blocked: neither has a confirmed yard, transfer or depot, and GEO is over the debris limit. SSO still fits no design.

**Keep spending at zero.** Prioritize measuring the cost of lunar ice delivered to Freeflyer. In the saved scenario, a depot recovering setup over ten full batches needs delivered ice below **$7,506/t**. Both LEO hubs exceed their configured station limits. No screened farm qualifies for deployment.

[Simulator](../tools/solar.py) · [Inputs](solar-input.json) · [Results](solar-results.json) · [Tests](../tests/test_solar.py) · [Existing orbital appraisal](orbital-p0.md)

## Replay and monitor

Run from the repository root with the project environment active.

```sh
python -m tools.solar
python -m pytest -q tests/test_solar.py
python -m tools.solar --capture data/industry > /tmp/solar-input.json
python -m tools.solar --input /tmp/solar-input.json
```

The first two commands work offline. The last two consume an existing monitor snapshot. The local industry monitor refreshes the Solar & fuel panel on each successful cycle. Use Nominal and Stress to compare the same designs. The interface cannot place orders. An optional public megastructures feed supplies the construction bill. Missing feeds, a tick spread over 32, a ledger power sample over three ticks from the market, or a price mismatch above one cent can suppress the study. Check feed timestamps separately if all feeds have stopped. The saved study uses market tick 135721 and latest input tick 135730 with 5,390 ticks remaining. Spare stock budgets are rounded down and capped at 1,000 t per resource. No account credentials or individual orders are included.

## P0 · Test lunar fuel economics

One array, one radiator, a processor, a battery, a tank and a local beamer on an orbital frame cost an estimated $903,136 including a dedicated lift. Over 40 ticks, 27 t ice yields 24 t oxygen and 3 t hydrogen. The engine mixture limits usable propellant to **20.98 t**. The balance is uncredited oxygen. Recipe warm-up, tank space, electrical supply and radiator temperature constrain throughput. Under the assumed vent rates, disabling cooling drops usable fuel to 19.18 t. At 60% illumination the cooled case yields 19.28 t.

- Avoided delivery is $303,376 using the proportional cost of a 54 t tanker plus hydrolox. This requires real demand that displaces deliveries. Partially empty tankers can change the result.
- Deduct $10,400 upkeep per batch. Earth ice including lift loses about $94,677 per batch before depot setup. Free delivered ice takes four full batches to recover setup.
- The operating ceiling is $10,851/t. Subtract one tenth of setup per batch to obtain $7,506/t. Ten identical cycles assume immediate unloading and replenishment, stable prices, no downtime and no extra repair cost. Include extraction, power, mining hardware, ascent, transfers, losses and handling in delivered ice cost.
- Twelve extractors alone weigh 30 t, draw 336 kW and generate 264 kW of heat. At hypothetical grades of 5%, 18% and 65%, sourcing 27 t takes at least 19, 6 and 2 whole ticks respectively. These are continuous-power sensitivities. The model has no measured deposit grade, night coverage, mine support hardware or proven delivery route.

**Next evidence** — collect existing prospect and extraction receipts, loaded and delivered mass, tanker utilization and actual vent rates. The vent proxy uses 0.05% oxygen and 0.32% hydrogen per tick, Carnot cooling and 1.15 times electrical draw as bus heat. It omits pressure transients and uses average sunlight. Reprice the delivered tonne before considering a trial. Require separate spend approval.

## P1 · Compare orbital power options

| Single campaign | Setup | Payback ticks | Nominal cash gain | Stress cash gain | Constraint |
|---|---:|---:|---:|---:|---|
| LEO Return | $1.39M | 754 | $8.69M | $1.92M | 103 stations against 100 |
| LEO Freeflyer | $1.67M | 1,010 | $7.35M | $1.14M | 101 against 100 |
| GEO | $4.01M | 862 | $22.52M | $7.18M | 11,847 kg debris against 5,000 kg, unverified yard and transfer |
| MEO | $4.79M | 1,315 | $15.71M | $3.50M | Unverified yard, transfer and depot |
| SSO | — | — | — | — | No thermally acceptable design fits the modeled transfer |

LEO Return packs two six-transmitter frames with one radiator each into 53.6 t. GEO and MEO pack the same 53.6 t and need an estimated 131 t propellant across three tanker lifts and 211 t across four. The search assumes a carrier already in Freeflyer, 14 ticks per lift, a 1% delta-v margin and no carrier replacement cost. Verify actual trajectory windows, staging, yard readiness, health, fabrication rights and maintenance before use. The estimator prices a flight at the Hohmann time or slower. The departure tick does not matter.

The simulator infers existing sales from observed power revenue. It reprices all our output with each addition and subtracts upkeep, fabrication and transport. Stress cuts market demand by 20% and new generation by 25%. Cash through epoch end excludes asset appraisal. No rank or NEV gain is guaranteed. The best stress result across up to 30 repeated Return campaigns uses eight campaigns, earning $51.06M nominal or $7.66M stressed. That requires 16 places and assumes static competitors. It is a capacity sensitivity only.

**Local power** — the offline allocator protects bus and cooling loads, restores a 20% battery reserve, feeds production and offers remaining solar power for service. The network example prioritizes eligible price caps and charges the ask on delivered kWh. At 82% efficiency, 1,000 kWh sent yields 820 kWh and $82 at a hypothetical $0.10/kWh. No contracted demand is assumed. Public listings alone earn zero. Earth transmission and local utility service are separate markets.

**Replication** — one hypothetical powered yard can build three children per tick, with children available next tick. Each consumes 11 t parts and 2.67 t avionics and reserves another 8.4 t parts. The reduced inventories support 18 additional Freeflyer yards or 20 Return yards before running out of avionics. These are material limits for a hypothetical seed with room to expand. Verify existing stack eligibility in the orbital study. No new station slots, replenishment, appraisal credit or incremental revenue are assumed.

## P2 · Defer the solar swarm

The 80,000 t bill costs about $1.43B at Earth spot prices before transport. At 25 or 100 t per tick, first power at 33% takes 1,056 or 264 ticks. Completion takes 3,200 or 800 ticks. At 1 GW and 55% delivery the maximum is 4,752 MWh/tick. Even granting all proceeds and immediate optimal curtailment on a 1 MWh grid from first power, the faster scenario yields about $177M through epoch end at the fitted prices. Revisit only with evidence of different energy pricing, external contributions or substantial equity appraisal.
