# Second-place decision and recovery handoff

**Conclusion.** With a unit scored at 0.88 of list and a drill at 71% of its clean rate, no asteroid portfolio tested reaches second place at material value. At the 981-tick pace eight builds per site per tick fall $630M short and sixteen fall $383M short. At the recent pace the best case falls $4.322B short. At list value, the way the game priced a factory built in orbit, four builds would pass the 981-tick pace by $752M; no case passes the recent pace. Neither the score nor the build rate has been measured on a surface. See the [search](belt-review.md).

**Hold spending.** The 136038 standings put us third, $2.766B behind swarmy with 5,082 ticks left. Over 240 ticks we grew by $94,586/tick and swarmy by $1,562,616/tick. Passing that pace requires $2,106,883/tick. The longer 991-tick comparison requires $1,288,032/tick. These extrapolations change with each standings sample.

## Priorities

1. **Resolve the lunar power failure.** [Repair audit and thermal simulations](thermal-review.md) found an actual 15 kWh repair rejection. At tick 136039 the wrecked factory battery held 0 kWh, no packed kits were present and the public utility feed listed no providers. The prior receipt showed zero grid energy. Current grid energy and wreck repair eligibility remain unknown. The company theater at the low lunar orbit depot was empty at 136003. A solar transmitter selling to Earth does not establish wireless repair service. Keep repair, scrapping and replacement on hold.
2. **Qualify a daylight replacement design offline.** Three battery banks add 4 t and pass the modeled sunrise test with a 3 kW maintenance heater, but not the stress case at the 3.7 kW that 95 K surroundings call for. A silicon-only resupply no longer saves a tanker. Reprice at the actual flight window. Verify actual charge, bus temperature, illumination duration, heater delivery and usable repair energy separately. Do not assume a wreck can recharge.
3. **Validate independent construction capacity and valuation before funding asteroid missions.** [Growth attribution](competitor-review.md) shows the acceleration is concentrated in off-Earth asset value. No public evidence identifies the rival's private recipe. Seek matched expansion receipts with an isolated NEV interval and concurrent successful builds at separate sites. Material appraisal, independent build limits, reserves and operating expenses dominate the result.
4. **Recheck launch windows.** The early [96-case search](belt-review.md) selected Bennu and seven independent sites at an assumed $33.61M total. Its first departure was tick 136050. Treat it as a historical benchmark after that tick. A [second search](belt-later.json) using a 250-tick planning lead selected Ryugu for the best single direct mission. Its modeled 136350 departure, 136767 arrival and 136985 first copy depend on an unqualified propulsion stage, 2% rare grade and 500,000 t reserves. At $4.89M cost the modeled gain is $229.35M with material appraisal, or $5.74M with zero credit on copies, which is raw ore in stock. It has no launch approval.

## What the delayed search changes

The later six-site portfolio costs a modeled $28.68M and adds $1.00B at one build per site per tick. Even the speculative sixteen-build scenario adds only $4.76B. Against the 136038 standings that leaves about $1.34B at the longer pace or $5.47B at the recent pace. Both estimates assume zero additional operating cash expense. None of the tested material-appraisal portfolios establishes a reliable route to second.

The [saved comparison](chase-results.json) uses the matched 136003 competitor data and the earlier search for reproducibility. The local dashboard applies fresh standings to the most recent cached schedule and flags elapsed departures. When a search finds no portfolio that gains anything, the comparison still reports the gap, with no scenarios and no candidate. Each mode is a separate alternative. Gains already subtract modeled costs. No lunar, power or export gains are stacked onto the asteroid simulations.

## Reproduce and monitor

Use the project environment. The first commands run offline. The final command is for restarting the read-only watcher if it has stopped. Avoid duplicate watcher processes.

```sh
python -m tools.chase_review
python -m pytest -q tests/test_{belt,chase,competitor,thermal}_review.py
python -m tools.industry_watch --watch 120 --refresh --stream --rescan
```

The watcher uses the free stream and theater, public feeds and the ledger backup. It saves forecasts in ignored local data. When a forecast has 50 ticks or less before its first departure, the offline search moves the start at least 250 ticks ahead and rounds up to a 50-tick slot. With too little time left for a new search, expired schedules remain labeled historical. The saved review is fixed. The monitor does not submit orders.
