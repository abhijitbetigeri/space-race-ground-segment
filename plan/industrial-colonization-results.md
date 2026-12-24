# Colonization study results

**Decision: no new site.** The newest one, `shackleton_rim`, ran out of power at night and is lost. Prove the power fix through a night before paying for another landing. One option passed every test: a closing repair round in orbit, worth about $1.0M at no cash cost. It is implemented and switched off.

Common start: tick 140959, 161 ticks before tick 141120. NEV $2.713B, rank 3. The gap to second is $5.64B now and $5.59B projected. No option here closes a visible part of it. Nothing was ordered, spent, configured or deployed.

## Update: the horizon moved to tick 151200

Tick 141120 closed one 10,080-tick epoch and opened the next. Everything below was decided for the old horizon. These figures are for tick 141391, with 9,809 ticks left. The density study does not finish within 7 minutes at this length, so there is **no complete ranking for the new epoch yet**.

| Option | Low / base / high | Cash | Before spending |
|---|---:|---:|---|
| One more orbital power station | +$1.76M / +$1.81M / +$2.20M | $0.20M | Positive in all three cases. Both hubs are at their limit of 100, and more stations lower the price for all of them |
| Closing repair round, before tick 151200 | +$1.70M / +$1.89M / +$2.08M | $0 | Built, switched off |
| Mine seed to a small body | -$4.65M / -$4.24M / +$55.22M | $4.65M | A measured deposit, a tested landing, and a machine that survives there |
| Third lunar site | -$2.30M / +$0.07M / +$2.75M | $2.30M | Proof that the power fix lasts through a night |

## The second lunar site was lost

| Tick | Event |
|---:|---|
| 140557 | Kit unpacked at `shackleton_rim` |
| 140738 | 13 machines built, ore of its own confirmed |
| 140760 | Third night begins |
| 140783 | Repairs refused: 0 kWh in the batteries, 23 ticks into a 28-tick night |
| 140787 | No factory left. Eight of nine assemblies are wrecks soon after |
| 140788 | Dawn |

- **The night gate allowed every design used.** It promises 33 ticks on a full battery. The machines lasted about 23.
- **The simulator does not reproduce the loss,** even with a quarter less sun. Its figures for this site and for any new site are not evidence of survival.
- **Likely cause, found in separate work on the machine program:** at Malapert one battery charge is shared by the whole site, and machines at work draw about 1.5 times what their sensor reports. A site that keeps working until dusk then starts the night without a full charge. `flight_sw/miner_v3.py` addresses this.
- The light cycle matched the plan. Sunlight at the rim is weaker, 0.79 against 1.01, which leaves less to charge with.
- The service keeps asking for repairs that cannot succeed. They cost nothing.

**Cheapest next measurement:** battery charge at dusk, then battery, heater and bus temperature through one night. The theater page shows them for free. Do this at Malapert now, and at the last standing machine on the rim if it still reports.

## Ranked options

Change in NEV by tick 141120, against continuing as now.

| Decision | Option | Low / base / high | Cash |
|---|---|---:|---:|
| Recommend for review | Closing repair round over the orbital stations | +0.94M / +1.04M / +1.14M | $0 |
| Measure | Fly 53 t of avionics to `leo_freeflyer`, build 32 solar banks | +0.21M / +1.16M / +1.16M | $2.62M |
| Measure | Refined rare earths to orbit, fiber to Earth | -8.10M / +1.03M / +8.67M | $8.02M |
| Measure | Spare stock at `leo_return` into 28 yards | -0.93M / +0.65M / +1.05M | $0 |
| Measure | Spare stock at `leo_freeflyer` into 17 banks | -0.25M / +0.55M / +0.75M | $0 |
| Hold | Third lunar site | A lander arrives too late to pay | $2.3M |
| Hold | Daughter site supplied from Malapert | Not feasible: no ascent vehicle, hydrogen or spare parts | |
| Hold | 100 units per assembly | No gain; slots do not bind | |
| Hold | Mines on small bodies | None pays before the horizon | $4.65M |
| Hold | Take the Malapert machines apart | A loss of $8M to $9M | |

`colony.json` holds all 56 options with assumptions, stresses and break-even points.

The bank flight loses $0.16M at half hardware credit in the earlier run at tick 140583, which is why it is not recommended.

## What was built

**Closing repair round** (`closing_round` in [planners.py](../company/planners.py)). The score follows station health, and ordinary repairs wait until 80%. The round repairs hub stations below a chosen health during a chosen window, worst first, and never takes stock below a reserve. **The window for tick 141120 has passed unused.** For a later scoring date, add an entry like this to `company/config.json`, starting 30 ticks before that date, and redeploy:

```json
"closing_repair": {"from_tick": END_MINUS_30, "until_tick": END, "below": 0.95, "keep_parts_t": 100}
```

- Without that entry the service behaves as before. The entry is not in the configuration.
- It uses about 50 t of parts at today's health. The hubs hold about 960 t and 2,200 t.
- The value depends on health at the horizon. It was $2.6M at tick 140583 and fell to $1.0M after a wave of ordinary repairs.
- It rests on a fit of past repairs against the score: $0.51 back per dollar of list value restored. No isolated test was made.

## Tried and dropped

Both were tested on the rim before its loss was known, so the simulator's limits above apply.

| Change to the mine planner | Best case | Worst case |
|---|---:|---:|
| Only power banks in the last 30 ticks | +$965M | -$366M once the site's own sunrise was used |
| 30 purchases weighed per look instead of 12 | +$2.35B with unlimited ore | -$54M |

The second is worth another look for a large deposit: a big mine leaves most of its parts unspent. The scripts were exploratory and are not in the repository.

## Reproduce

```
.venv/bin/python -m tools.colony_frame          # freeze the local caches; takes no options
.venv/bin/python -m tools.colony --workers 2    # run the four studies and rank them
```

## Unresolved assumptions

- Whether shared charge and the higher draw explain the whole loss at the rim. They were measured at Malapert.
- Ore at any site other than Malapert. A survey gives the grade and not the tonnage.
- Score of new hardware: 0.98 of list price, not isolated.
- Whether the export route for fiber works. It has not been flown.
