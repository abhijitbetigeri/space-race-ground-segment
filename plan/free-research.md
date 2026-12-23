# Free research and spending review

Use `.venv/bin/python -m company.service --research` for the offline resupply study. It exits before live client setup, controller initialization, remote restoration, order reconciliation or qualification. It reads cached data and a read-only ledger backup. It cannot submit proposals for execution. The separate service command without this flag is operational. Its existing dry run can read quota-limited company telemetry. This work does not pause or reconfigure the independent service.

The watcher's optional stream mode now also uses the documented free theater GET for each supported LEO node. Only enabled local yard counts, adjusted for duty, and their timestamps are retained in the ignored yard-counts file. Missing or misaligned inputs suppress recommendations. No raw company snapshot, token or approval is stored in Git.

## Decision at stream tick 125130

**Keep the baseline supply mix.** Four Freeflyer fabricators and one Return fabricator were configured for parts. At full recipe mastery this implies ceilings of 5.6 and 1.4 t per tick respectively. Actual sustainable output can be lower.

| Location | Potential modeled saving per tick | Saving under stress | Best saving with no modeled stress loss |
|---|---:|---:|---:|
| Freeflyer | $9,388 | −$6,437 | $0 |
| Return | $523 | −$982 | $0 |

These are simulation dollars. The optimization compares a 54.3 t reference load of silicon and structural parts with candidate loads including purchased metal. It uses spot prices, average matched rocket and fuel costs, expected stage recovery, recipe inputs and a recurring parts demand of 0.04 t per active assembly per tick. The reference is representative and does not reconstruct every flight. The model assumes steady operation, no input carryover, and sufficient storage. Stress uses 75% recovery and half fabrication output. Neither prices nor realized uptime are guaranteed. No purchase is proposed. Verify sustained yard throughput, available stock and execution costs before reevaluation.

## Offline descent and growth checks

Run `.venv/bin/python -m tools.landing_research` to reproduce [384 local descent trials](landing-research.json). Both 24.9 t and 30.8 t payloads passed 64 seeded perturbations at each of three fuel shares, 0.51, 0.53 and 0.55 times combined stage dry mass and payload. The smallest modeled remaining fuel was 0.82 t. This does not qualify ascent, transfer, landing or actual surface operations. No paid flight stand was used.

[5,000-tick comparisons](podium-5000.json) use tools.podium_trials.compare with ticks=5000, 500,000 t pooled reserves, 75% salvage, the 24.9 t payload and one build opportunity every two or four ticks. **Corrected 2026-12-23:** with real nights, a drill at 71% of its clean rate and three-battery machines, no case completes an additional set or adds anything. The former $300M, $154M, $193M and $107M are superseded. Recompute with a shorter horizon if less time remains after setup. The dashboard no longer counts a run that cannot finish by the epoch boundary.

## Approval boundary

No expenditure is approved. The research path has no execution switch. For any later paid step, present the minimum scope, maximum all-in cost, currency, expected incremental NEV, downside, payback and stop condition before requesting approval. The dashboard reflects the local mission configuration separately from actual receipts. An active plan is not proof of approval or deployment.
