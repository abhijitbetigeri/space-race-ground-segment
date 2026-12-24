# Asteroid expansion decision

*Recomputed 2026-12-23. A new unit scores 0.88 of list, as measured on a static factory built in orbit at tick 137001, and a drill digs 71% of its clean rate on average.*

**Conclusion.** At material value no tested build rate passes second place at the 981-tick pace. Eight builds per site per tick fall $630M short and sixteen fall $383M short. At list value, which is how the game priced the factory built in orbit, four builds would pass that pace by $752M. No case passes the faster recent pace. The result therefore rests on two things nobody has measured on a surface: the score of a unit and the build rate. The window has also closed. At tick 139,978 the live search found no asteroid flight that gains anything by 141120.

**Hold all launches.** The 136003 standings snapshot projects $3.781B of additional NEV needed by 141120 at epoch-average growth, $5.813B at the 981-tick pace and $9.751B at the 232-tick pace. Each figure includes the original $2.707B gap and continuing relative growth. These are alternative scenarios.

The first portfolio departure is **136050**. Once that tick passes, refresh the search before using any campaign figures. All launches require qualification and separate approval.

| Best scenario per mode | Sites | Modeled commitment | Material value | List value |
|---|---:|---:|---:|---:|
| One shared construction slot | 2 | $9.78M | +$249M | +$435M |
| Shared, reduced grade and productivity | 1 | $4.89M | −$3.29M | −$2.24M |
| One build per tick per site | 7 | $33.61M | +$1.305B | +$2.118B |
| Two builds per tick per site | 7 | $33.61M | +$2.384B | +$3.871B |
| Four builds per tick per site | 7 | $33.61M | +$4.043B | +$6.564B |
| Eight builds per tick per site | 7 | $33.61M | +$5.183B | +$8.305B |
| Sixteen builds per tick per site | 7 | $33.61M | +$5.429B | +$8.697B |

Credit of 0.79 instead of 0.88 lowers eight builds to $4.653B and sixteen to $4.873B at material value. The saved results hold every case under `low_credit`.

Build rates above one per site are unverified on a surface. In orbit the limit grew by one when one fabricator was added (tick 137009). Eight and sixteen builds no longer end at the same point, because slower digging leaves some sites short of time. At eight, three sites exhaust their hypothetical deposits, three hit the unit cap and one runs out of time.

At the recent pace the shortfall is $4.568B at eight builds and $4.322B at sixteen. At list value it is $1.446B and $1.054B. Shared construction across all seven sites yields $209M, falling to −$22.83M under stress. The four-build scenario falls to +$29.5M if new units receive zero credit while residual stock and the imported seed retain value. The model assumes zero operating cash expense and ignores the effect of wear on the score. Validate independent construction slots, unit score, site wear, actual reserves and upkeep before funding any expansion.

## First site to investigate

The strongest direct seed by materials appraisal is Bennu. The sampled trajectory departs Freeflyer at 136150 for 5,040 hours, arrives at 136734 and produces its first copy at 136952. Eight solar arrays on a 21 t seed plus 3 t support cost a modeled $4,892,278. The scenario reaches 1,974 units and +$232.8M by epoch end, or +$5.4M at zero copy credit, which is raw ore in stock. No flight, landing, autonomous factory, grade or local reserve has been verified. Bennu is a near-Earth asteroid. No main-belt extraction score is assumed.

## Replay

Use the project Python environment with the Bend rule engine. [Search](belt-search.json) includes 96 combinations across 12 targets, one to eight arrays and direct or staged support. Only direct seeds enter the greedy portfolio. [Race inputs](belt-race.json) contain aggregate closing rates. [Results](belt-results.json) include residual gaps, where negative means projected excess over second place. The least-cost coverage figure compares only evaluated plans. Accelerated scenarios use the entire largest independent portfolio.

```sh
python -m tools.belt_review
python -m pytest -q tests/test_belt_review.py
python -m tools.belt_review --refresh data/industry/index.html --lead 100
```

Refresh reads the local standings snapshot and starts at least 100 ticks ahead, rounded up to the next 50-tick slot. Verify the dashboard timestamp first. To reproduce the saved trajectory grid use `python -m tools.seed_search --start 136050 --end 141120`. The planner samples the next 1,000 departure ticks in 50-tick steps, spaces portfolio departures at least 50 ticks apart and assumes the reference hydrogen nuclear thermal stage with a 0.2 km/s margin. Costs include a $2M stage, $500K landing and support, $20K/t lift, fuel and hardware. Each prior commitment reduces the next available share of a $40M simulated envelope subject to Bend checks. This is a planning limit, with $0 approved. Verify current debris and launch risk separately because the model uses the local fixture catalog.

Baseline assumptions are 2% rare grade, 91% regolith grade, 500,000 t reserves, linear output and a drill at 71% of its clean rate. Stress changes rare grade to 0.4%, reserves to 50,000 t and the production exponent to 0.8 with shared construction. These use the [industry model](asteroid-guide.md) and sampled [portfolio search](../tools/seed_search.py). No return commodity revenue is included.
