# Space Race swarm handoff

**Asteroid figures corrected 2026-12-23.** Units built away from Earth are now scored at 0.79 of list price, as measured in orbit, not 1.10. The six-site gains below fall by about 28%. At tick 136204 the shortfall becomes $5.716B at the recent pace (was $3.775B) and $2.298B over the 981-tick comparison (was $357M). The hold stands. The [frozen snapshot](swarm-snapshot.json) keeps the figures as they were computed then. Its asteroid gains and shortfalls are superseded for this reason.

**Decision at tick 136204 — hold spending.** ExploreAGISwarm was third, $2.992B behind swarmy. At the 226-tick pace we needed $2.258M total NEV growth per tick to pass second, versus our observed $93K. The faster six-site simulation still falls $5.716B short at that pace and $2.298B short over the 981-tick comparison. See the [frozen snapshot](swarm-snapshot.json). Always check the latest local dashboard before using these figures.

## Pick up a workstream

| Owner | Evidence and files | Next check |
|---|---|---|
| Lunar recovery | [Repair audit](recovery-audit.md) · [Thermal survival](thermal-review.md) | Find explicit zero-health eligibility or a matched success with known starting health. Confirm power delivery at Malapert and verify that existing stock is accessible. |
| Construction | [Throughput and appraisal audit](build-audit.md) · [Competitor growth](competitor-review.md) | Match asteroid builds to adjacent score measurements and a comparable idle period. Look for simultaneous successful builds at two distinct sites. |
| Resources | [Capacity trials](capacity-review.md) · [Trajectory search](belt-review.md) | Repeat the batch-size comparison on fresh trajectories. Test one change at a time using actual deposit, throughput and energy evidence when available. |
| Coordinator | [Rank comparison](chase-review.md) · [Offline runner](../tools/swarm_review.py) | Check timestamps, compare both growth windows and identify the smallest test that could change the decision. Keep alternatives separate. |

## What changed

- **Malapert.** The single factory is a wreck with zero battery charge and no packed kit. The prior repair required 15 kWh. At 82% efficiency a sender needs at least 18.29 kWh, excluding heating and startup. There were no public utility listings. Current grid energy and eligibility remain unknown. At tick 136204, zero instantaneous Freeflyer sunlight also prevented the separate depot model from starting. The repair audit remains available independently.
- **Evidence.** The saved construction audit found seven successful local builds or expansions, all at Freeflyer. No measured asteroid build rate or isolated appraisal is available. Never assume an orbital receipt proves asteroid throughput.
- **Batch size.** The simulator can now shrink a batch to the largest number of whole copies affordable from inventory and remaining ore after current repair needs. The optional `--fit-reserves` flag preserves the original default as a control. Ryugu, Bennu and Didymos each reached 8,598 units instead of 5,351 at eight builds per site per tick. No duplicate deposit or extra launch was credited.
- **Downside.** At $28.84M modeled commitment, the [six-site replay](capacity-results.json) moves from +$3.944B to +$4.926B at materials appraisal (superseded: +$5.488B to +$6.866B). At zero copy credit the improved strategy loses $18.53M. The lower-grade, smaller-deposit and reduced-productivity stress case loses $9.01M. The model omits incremental operating cash costs. The eight-build scenario is speculative. At one build per site per tick the batch change had no benefit.

## Automatic operation

An hourly review runs the three workstreams in parallel. It reads the saved evidence, tests ideas that cost nothing, and reports material changes. A workstream that failed or did not run is reported as missing evidence.

A separate local watcher runs the three deterministic checks concurrently after a data refresh, with 120 seconds between cycles. It reuses the capacity result until the forecast changes. It rescans the flight grid when 50 or fewer ticks remain before the first departure, aiming at least 250 ticks ahead. The archived schedule starts at 136300 and expires. No future launch slot is reserved.

Check `data/industry/index.html` and `data/industry/swarm-review.json` first. They are local and excluded from version control. Check the tick, issues and worker list. Three completed workers indicate execution only. Compare site, order, standings and forecast times separately. Do not use expired runs for operational decisions.

### Reproduce

From the repository root with the project virtual environment active, run the following commands. The first two use saved scenarios. The final command reads local snapshots and the cached ledger, and prints a fresh aggregate without editing the controller.

```sh
python -m tools.capacity_review
python -m pytest -q tests/test_{swarm_review,capacity_review,build_audit,recovery_audit,industry}.py
python -m tools.swarm_review --directory data/industry
```

Only if the existing local watcher has stopped, restart one copy with the existing free feed access.

```sh
.venv/bin/python -m tools.industry_watch --refresh --watch 120 --stream --rescan --swarm
```

### Reporting and approval

Record source ticks, actual rank, measured versus assumed inputs, net impact, downside, earliest expiry and one next experiment. Report stale inputs and failures. Keep credentials, individual orders and raw inventories local. No repair, scrapping, subscription, purchase, reservation, deployment or launch is approved. For any proposed spending, quantify the maximum total exposure, expected gain after costs, downside and stop condition. Wait for specific approval before acting.
