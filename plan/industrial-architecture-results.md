# Industrial architecture P0 results

**Decision: hold.** Changing the replication threshold adds $0 at the existing mine, because its ore is gone. Keep it at 20,000 units.

**No production settings changed.** Nothing was ordered, deployed or spent. The threshold, approvals, configuration, running watcher and flight programs are as they were.

Evidence tick 140910, with 210 ticks left to tick 141120. The commit that adds this file holds the code. It was built on `5405710` and last tested on `3ea1466`. The figures come from the planner of `5405710`, before the rules for a rest at dusk and a charged site, and need a fresh run before any use.

## Findings

| Question | Answer | Confidence |
|---|---|---|
| Which mission owns the mine? | All 43 working machines belong to moon-mine-4. The wreck, and the 0 kWh reading, belong to moon-mine-3. | Receipts |
| What limits production? | Extraction. Stock of regolith is zero and none arrived in 26 ticks that included daylight. | Likely. The cache holds no output note of the drills |
| How much ore was there? | At least 2,004 t to 2,104 t of regolith was dug, by two material balances. | Lower bounds |
| What does a surface machine score? | 0.98 of list price, range 0.80 to 1.16. | Not isolated from the orbital fleet |
| Does the simulator predict growth? | No. Verdict: exploratory. | Measured |

`lunar_production.builds` still credits moon-mine-4's 42 builds to moon-mine-3. It was left alone to keep the existing display; use `world_state` for attribution.

## Forecast accuracy

Fitted on ticks 1 to 123 after landing, then frozen and tested on ticks 124 to 781 (434 lit, 224 dark).

| Root mean square error | Frozen model | Unchanged rate |
|---|---:|---:|
| Machines | 54,126 | 94 |
| Hardware and stock value | $13.2B | $12.1M |

The fit window does not show that the deposit is about to run out, so the model keeps growing. A deposit fitted to the whole record (2,000 to 2,100 t) reproduces the run within 1.3 machines, but no later data can test it.

**A second site contradicts the model.** On `shackleton_rim` it predicted 16 machines 181 ticks after landing, and 13 were there. It then predicted 100 to 300 machines and no losses. The site was lost in its third night. See the [colonization results](industrial-colonization-results.md).

## Paired policies

Both halves of a pair share start, costs, light and horizon. Only the threshold differs.

| Case | 1,000 | 5,000 | 100,000 | Adaptive |
|---|---:|---:|---:|---:|
| Existing mine, against 20,000 | $0 | $0 | $0 | $0 |

The $1.55B opportunity in the assignment comes from a 650-tick run with 3,000,000 t of ore. It was reproduced to the dollar on the planner before `5405710`. No site we have measured holds that much, and 650 ticks are not left.

## Reproduce

```
.venv/bin/python -m tools.mine_calibration
.venv/bin/python -m tools.architecture --workers 2
```

Both read local caches only and write under `data/industry/`, which Git ignores. The dashboard panel appears after the watcher is restarted with `--architecture`; it has not been restarted.

## Tests

On `3ea1466` with this change: 1,023 pass and 13 are skipped, because they read private caches that a checkout does not have. The suite runs in under 3 minutes as three parallel parts.

`5405710` changed how the planner reacts to spent ore. `3ea1466` stops building at a site without enough charge. The calibration replays each record with the rules its planner had then (`heard` in `mine_replay.replay`).

## Unresolved

- Output note, power ratio and enabled state of the Malapert drills: idle and spent look the same in the cache.
- Silicon stock is missing from older observations. The watcher records it after its next restart.
- The score of one surface machine, measured apart from the orbital fleet.
- Builds per tick beyond the six seen.

**Next decision:** none on the threshold. Reopen it when a site with a measured deposit above 300,000 t has survived three nights.
