# Second-place operating plan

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
4. Keep moon-mine-2 on hold. The [24.9 t candidate](priority-watch.md) merits further validation. At tick 124102 a full 6,000-tick run had just 938 ticks of pre-production slack. The lunar case must cover setup and any residual gap after other improvements. Verify actual deposit reserves and grade, link availability, expansion acknowledgements, per-unit output scaling and isolated appraisals. Defer the 5 t export configuration while modeled net cash is negative. Do not add lunar or export scenarios that compete for the same inputs.

## Lunar decision test

[Paired results](podium-trials.json) compare a fixed starter with locally funded expansion. Use the 24.9 t load, 75% salvage, day start, 2% rare grade and 500,000 t combined finite reserves. Holding a single aggregate reserve does not verify the split of extractable ores. At one build opportunity every two ticks the run mined about 428,571 t and completed 926 additional sets. Incremental NEV was $366.08M under materials appraisal, $57.08M with zero new-unit credit and $536.01M with import credit. Inventory credit remains in every case. Slowing to every four ticks yields $185.97M under materials appraisal. At 0.4% grade and two-tick cadence it falls to $259.18M. No actual site has confirmed these assumptions.

At the 1,000-tick trend, $366M would exceed the hurdle by $66M before any mission costs. At the short trend, it leaves an $843M gap. Even the fastest tested 500,000 t materials case falls short there. Do not treat a 410-tick forecast as a constant growth rate or add it to the long run. A shorter time to epoch end requires rerunning the simulation, not scaling results linearly.

## Reproduce

Run `.venv/bin/python -m tools.podium_trials` offline. The [dashboard](industrial-watch.md) shows the selected rate window and remaining hurdle. Its supply audit excludes open commitments and incomplete receipt matches, and uses the commitment start for cohort membership. Timestamps are independent across the board, stream, ledger and standings. The monitor reads local snapshots and free feeds. The review branch is separate from the current working controller configuration.
