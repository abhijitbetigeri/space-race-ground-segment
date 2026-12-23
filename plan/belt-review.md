# Asteroid expansion decision

**Changed conclusion. No tested build rate passes second place at the 981-tick pace any more.** Units built away from Earth now score 0.79 of list price, as measured in orbit, not 1.10. Four builds per tick per site used to clear that pace by $447M and now falls $1.692B short. Saturation (eight or more) falls $1.425B short. The largest worthwhile portfolio is seven sites, not eight, and the stress case loses money. The 71% drill share is not yet in this asteroid model, so its pace is still optimistic.

**Hold all launches.** The 136003 standings snapshot projects $3.781B of additional NEV needed by 141120 at epoch-average growth, $5.813B at the 981-tick pace and $9.751B at the 232-tick pace. Each figure includes the original $2.707B gap and continuing relative growth. These are alternative scenarios.

The first portfolio departure is **136050**. Once that tick passes, refresh the search before using any campaign figures. All launches require qualification and separate approval.

| Best scenario per mode | Sites | Modeled commitment | Net change at materials appraisal |
|---|---:|---:|---:|
| One shared construction slot | 2 | $9.78M | +$271M |
| Shared, reduced grade and productivity | 1 | $4.89M | −$0.25M |
| One build per tick per site | 7 | $33.93M | +$1.486B |
| Two builds per tick per site | 7 | $33.93M | +$2.793B |
| Four builds per tick per site | 7 | $33.93M | +$4.121B |
| Eight or sixteen builds per tick per site | 7 | $33.93M | +$4.388B |

All construction speed increases are unverified. Eight and sixteen give identical endpoints. Five sites exhaust their hypothetical deposits and two hit the unit cap. The shortfall at the latest pace is $5.363B. Import appraisal would yield $7.320B at saturation, but actual copy appraisal is unknown.

Four builds per tick per site misses the 981-tick pace by $1.692B and the faster recent pace by $5.630B. Shared construction across seven sites yields only $225M, falling to −$14.03M under stress. The four-build scenario falls to +$15.4M if new units receive zero appraisal while residual stock and the imported seed retain value. The model assumes zero incremental operating cash expense. Validate independent construction slots, unit appraisal, site wear, actual reserves and upkeep before funding any expansion.

## First site to investigate

The strongest direct seed by materials appraisal is Bennu. The sampled trajectory departs Freeflyer at 136150 for 5,040 hours, arrives at 136734 and produces its first copy at 136901. Eight solar arrays on a 21 t seed plus 3 t support cost a modeled $4,892,278. The scenario reaches 2,528 units and +$261.0M by epoch end or −$435K at zero copy appraisal. No flight, landing, autonomous factory, grade or local reserve has been verified. Bennu is a near-Earth asteroid. No main-belt extraction score is assumed.

## Replay

Use the project Python environment with the Bend rule engine. [Search](belt-search.json) includes 96 combinations across 12 targets, one to eight arrays and direct or staged support. Only direct seeds enter the greedy portfolio. [Race inputs](belt-race.json) contain aggregate closing rates. [Results](belt-results.json) include residual gaps, where negative means projected excess over second place. The least-cost coverage figure compares only evaluated plans. Accelerated scenarios use the entire largest independent portfolio.

```sh
python -m tools.belt_review
python -m pytest -q tests/test_belt_review.py
python -m tools.belt_review --refresh data/industry/index.html --lead 100
```

Refresh reads the local standings snapshot and starts at least 100 ticks ahead, rounded up to the next 50-tick slot. Verify the dashboard timestamp first. To reproduce the saved trajectory grid use `python -m tools.seed_search --start 136050 --end 141120`. The planner samples the next 1,000 departure ticks in 50-tick steps, spaces portfolio departures at least 50 ticks apart and assumes the reference hydrogen nuclear thermal stage with a 0.2 km/s margin. Costs include a $2M stage, $500K landing and support, $20K/t lift, fuel and hardware. Each prior commitment reduces the next available share of a $40M simulated envelope subject to Bend checks. This is a planning limit, with $0 approved. Verify current debris and launch risk separately because the model uses the local fixture catalog.

Baseline assumptions are 2% rare grade, 91% regolith grade, 500,000 t reserves and linear output. Stress changes rare grade to 0.4%, reserves to 50,000 t and the production exponent to 0.8 with shared construction. These use the [industry model](asteroid-guide.md) and sampled [portfolio search](../tools/seed_search.py). No return commodity revenue is included.
