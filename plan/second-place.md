# Second-place operating plan

**Changed conclusion. The lunar case below is withdrawn.** Recomputed 2026-12-23: with real nights, a drill at 71% of its clean rate and three-battery machines, this load completes no additional set at any tested length, grade or build cadence, so its modeled gain is zero. Its 3.8 t of avionics cannot build the first miner and refinery, which need 4.38 t. The former figures ($366M at 2% grade and a two-tick cadence) are superseded.

At standings tick 124102 ExploreAGISwarm ranked third, $719.15M behind swarmy. Tick 131040 is an analysis horizon, not a verified competition deadline. With 6,938 ticks remaining, we need to outperform swarmy by just over $103,653 per tick on average. Do not count on RocketX losing the lead. These scenarios target a direct pass of the current number two. Other teams can change rank.

| Observations through 124102 | Our NEV / tick | Swarmy / tick | Our required pace | Projected shortfall |
|---|---:|---:|---:|---:|
| Last 231 ticks | $123,982 | $194,531 | $298,186 | $1,209M |
| Last 1,000 ticks | $128,039 | $67,595 | $171,249 | $300M |
| Epoch so far | $137,496 | $73,856 | $177,510 | $278M |

Use roughly $300K per tick as the recent-pace planning target. Refresh every cycle. It is a target, not a demonstrated run rate. If the measured relative gain is below the required gap divided by remaining ticks, the current path falls short. The latest short window actually loses $70.5K per tick.

## Priorities for operators

1. Preserve compute and power uptime. No capacity cuts, purchases, launch, transfer or new controller settings are authorized by this plan. Both hubs were at their configured station limits. At board tick 124098, after reserving immediate repairs the monitor estimated 155 ticks of parts at Return and 172 at Freeflyer. Preserve 170 ticks before diverting any stock. Use the documented free theater feed to verify stocks. Freeflyer at 124073 had a stowed small factory kit, negligible propellants and no reported silicon. Recheck before assuming kit reuse or local fabrication.
2. Audit actual costs before expansion. For closed supply commitments starting in the 250 ticks through ledger tick 124098, 13 matched flights show $14.065M in successful build and purchase receipts versus $10.096M recorded spent. The $3.970M discrepancy is a forecasting error, not recoverable profit. Parts account for $5.317M, rockets $4.263M, oxygen $3.247M. Validate cargo mix against available scrap and silicon and measure manufactured parts per shipment. Do not subtract these receipts again from observed NEV growth.
3. Test power expansion economics before compute. The shadow allocator now includes the empirical quadratic price penalty at high saturation. At 124047 the old compute model implied roughly $313 per unit versus $223 observed. A new station must improve net fleet earnings after repricing, maintenance and capital costs. The monitor blocks estimates when the fitted price misses by more than one cent. The live planner is unchanged.
4. Keep moon-mine-2 on hold. The [24.9 t candidate](priority-watch.md) cannot start a mine and is dropped. The lunar case must cover setup and any residual gap after other improvements. Verify actual deposit reserves and grade, link availability, expansion acknowledgements, per-unit output scaling and isolated appraisals. Defer the 5 t export configuration while modeled net cash is negative. Do not add lunar or export scenarios that compete for the same inputs.

## Lunar decision test

[Paired results](podium-trials.json) compare a fixed starter with locally funded expansion. Use the 24.9 t load, 75% salvage, day start, 2% rare grade and 500,000 t combined finite reserves. Holding a single aggregate reserve does not verify the split of extractable ores. All eight cases complete no additional set and add nothing. Before the correction the two-tick case completed 926 sets for $366.08M. No actual site has confirmed the remaining assumptions.

The whole hurdle therefore remains, $300M at the 1,000-tick trend and $1,209M at the short one. Do not treat a 410-tick forecast as a constant growth rate or add it to the long run. A shorter time to epoch end requires rerunning the simulation, not scaling results linearly.

## Reproduce

Run `.venv/bin/python -m tools.podium_trials` offline. The [dashboard](industrial-watch.md) shows the selected rate window and remaining hurdle. Its supply audit excludes open commitments and incomplete receipt matches, and uses the commitment start for cohort membership. Timestamps are independent across the board, stream, ledger and standings. The monitor reads local snapshots and free feeds. The review branch is separate from the current working controller configuration.
