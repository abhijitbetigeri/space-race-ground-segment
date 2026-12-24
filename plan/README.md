# Industry handoff for agents

[Colonization results · second lunar site lost, ranked options, closing repair round](industrial-colonization-results.md)

[Industrial architecture P0 results · hold the threshold](industrial-architecture-results.md)

[Start here · automatic swarm, decisions and next checks](swarm-review.md)

[Second-place decision, power recovery and rolling asteroid search](chase-review.md)

[Malapert failure, delivery costs and existing station capacity](ice-review.md)

[Solar power, lunar ice break-even and replay](solar.md)

[Orbital P0 findings, replay and next measurements](orbital-p0.md)
[Flight recovery, repair receipts and multi-site replication](mission-handoff.md)
[Export optimizer, evidence and next agent assignments](export-handoff.md)

[Growth proposal: Moon attempt, denser power stations, market limits](growth-proposal.md)

[Second-place operating review and approval scope](growth-review.md)
## Spending approval for the second-place effort

No new spending is approved. Use free observations and offline trials first. If a paid action could improve our chance of reaching second, propose the smallest useful test and wait for explicit user approval before committing resources. Include the maximum total spend, expected incremental NEV after costs, downside, payback horizon and stop condition. Distinguish simulation currency from any real charges. Do not extend approval to retries, recurring costs or follow-on actions outside its scope.

The local monitor is read-only. This handoff does not pause the separate live controller or cancel existing commitments.

[Free research](free-research.md) covers the offline controller mode, yard-capacity optimization and descent validation.

[Second-place plan](second-place.md) covers the moving NEV target, resupply receipt audit and 6,000-tick lunar expansion scenarios.

[Orbital upkeep and replacement mission](priority-watch.md) covers free pulse monitoring, the held lunar plan, oxygen staging and the 984-case load comparison.

[Malapert production and replication](lunar-production.md) covers the single-ship starter, grade sensitivity, matched build receipts and measured incremental NEV.

[Competitive intelligence and lunar recovery](race-intelligence.md) explains rank projections, observed growth indicators, refuel receipts and transfer alternatives.

[Industrial watch and capital allocator](industrial-watch.md) covers the private dashboard, lunar transfer search, receipt coverage and no-spend decisions.

[Lunar fuel optimizer](lunar-fuel.md) covers the 12 rejected refuels, revised local window and tanker logic, and a no-spend replay.

[End-to-end lunar export planner](export-chain.md) connects extraction, depot delivery, orbital manufacturing and Earth settlement. Start here for the new comparison of five-tonne and larger returns.

[Orbital manufacturing and market intelligence](orbital-market.md) covers the latest yard capacity receipts, repair reserves, sourcing thresholds and export scenarios. The asteroid analysis follows.

Updated 2026-12-22. **No spending authorized.** This is analysis of existing observations. The operating service is separate. Do not start another writer or run the company experiment to reproduce these checks.

## Decision

The Vesta projection is exploratory. The original 10,000-unit projection assumes essentially unlimited construction and linear production. Use the capped examples below when comparing opportunities. There is no empirical basis yet for committing funds to a Vesta deployment.

## What the existing run established

| Question | Evidence | Remaining uncertainty |
|---|---|---|
| What does one local build cost on the books? | Existing local-build experiment at leo_freeflyer fabricated one solar_bank_v1 from local stock. The receipt estimated $148,000. Four distinct observation ticks 119967, 119968, 119971 and 119972 showed one unit and $148,000 cost basis, matching the catalog list value in company/designs.py. | A recorded cost basis is insufficient to infer marginal score. The aggregate physical asset score fell by $361,785 from the build observation to the first watch sample. Concurrent activity prevents isolating this unit. A 1.10 multiplier would imply $162,800 gross before inventory changes. That remains a hypothesis for this unit. |
| Can the yard expand four units in one tick? | Three existing +4 attempts were rejected. The server reported 0 builds used and 3 allowed per tick at this LEO node. | This is a site-specific construction limit. The follow-up +3 request succeeded. The receipt recorded +$444,000 basis. At tick 120448 four units had $592,000 total basis. This confirms $148,000 per unit for this blueprint at this site. The aggregate physical asset change of +$1,276,277 includes unisolated changes and cannot establish the appraisal multiplier. |
| Do we know the ore grade? | The saved ground database covers 102 assay records at ticks 4470–4736, all Earth locations. No Vesta assay or matching scan cell. The logged Moon expedition stopped at refuel. | No direct Vesta grade or reserve estimate. A Moon observation cannot establish Vesta's grade. The example in docs-v2/protocol.md is illustrative only. |
| Does doubling the unit count double output? | No matched multi-unit mining observations in the reviewed data. | Build throughput and mining throughput are separate. The 10,000-unit assembly ceiling does not establish either rate. |

Sources are the existing job's experiment, experiment_value and expedition_stuck events, the ground archive and the saved catalog. No credentials, raw logs or job identifiers are included. The observations are transcribed summaries. Rerunning the grid only reproduces the calculations.

## Sensitivity

Vesta from tick 119722 through 125722, arriving 123544. The table gives total units including the seed. Column headings are assumed site-wide construction limits per tick. A limit of 10,000 removes the practical bottleneck in this model.

| Rare grade | Production scaling | 1 | 3 | 10,000 |
|---|---|---:|---:|---:|
| 0.4% | Fixed | 4 | 4 | 4 |
| 0.4% | Square root | 4 | 4 | 4 |
| 0.4% | Linear | 13 | 13 | 13 |
| 2% | Fixed | 13 | 13 | 13 |
| 2% | Square root | 42 | 44 | 44 |
| 2% | Linear | 598 | 1,370 | 10,000 |
| 8% | Fixed | 24 | 24 | 24 |
| 8% | Square root | 80 | 80 | 80 |
| 8% | Linear | 1,216 | 3,170 | 10,000 |

The default assumes one construction per tick and linear production. This is a scenario, not a lower bound. At 598 units the modeled NEV change ranges from −$1.64M with no local unit credit to +$84.37M with material appraisal and +$149.40M with import appraisal. Excluding inventory credit, each of 597 copies must receive at least $7,771 on average to break even after crediting the imported seed. These values include no revenue from selling products.

## How to update from existing records

1. **Appraisal.** Match the successful receipt to the resulting unit count and cost basis. Compare physical asset values immediately before and after, accounting for concurrent asset changes, inventory depletion, market repricing and wear. Divide the isolated change by verified units added. Keep the result unknown when other changes cannot be isolated.
2. **Grade.** Use direct assay_discovery records for belt_vesta. Keep the tick, node, survey level, revealed deposits and any uncertainty. Preserve a measured zero separately from missing data. A cell measurement represents that cell only. Check reserve tonnage separately.
3. **Production.** Compare stable windows for the same node, blueprint, resource, grade, recipe mastery, power and duty. Use net inventory change plus consumption, exports and venting minus imports to reconstruct gross tonnes produced. Compare rates at distinct unit counts. Estimate the exponent with log(rate2/rate1) divided by log(units2/units1) for positive rates. Exclude storage saturation and power interruptions. Report construction capacity separately from these rates.

## Reproduce locally

From the repository root with the saved catalog and Bend available, run the following offline commands. Omit the database argument when the local archive is absent. The grid remains available.

```sh
.venv/bin/python -m tools.validate_industry --db data/ground_segment.db
.venv/bin/python -m tools.industry --builds-per-tick 3 --production-exponent 0.5 --rare-grade 0.02
.venv/bin/python -m pytest -q tests/test_industry.py tests/test_mine.py tests/test_astro.py tests/test_rules_bridge.py
```

[Original plan](asteroid-industry.md) · [Model guide](asteroid-guide.md) · [Default result](asteroid-example.json) · [27 scenarios and archive coverage](asteroid-validation.json) · [Simulator](../tools/industry.py) · [Validation tool](../tools/validate_industry.py)
