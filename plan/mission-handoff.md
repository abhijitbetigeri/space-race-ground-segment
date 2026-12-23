# Flight recovery and replication handoff

The read-only monitor is running in the shared checkout. The review branch contains no deployment or mission approval. Keep the independent operator's settings separate. Refresh all observations before planning against a specific departure.

## Flight recovery

At Freeflyer tick 126588 the upper stage had recovered to 98.5% health while both cryogenic pressures remained at 315 kPa. The relief threshold is 285 kPa. The controller commanded 7 kW. The past 12 ticks showed net losses of 0.0761 t oxygen and 0.0436 t hydrogen per tick. The model estimates about 42.6 kW of cooling if all net losses were venting. Maneuvers, refuels and power limits can invalidate that inference. The [candidate carrier program](../flight_sw/site_carrier_v2.py) raises cooling gradually with available power and thermal headroom. The VM linter and synthetic sensor tests passed. It is unbound. Confirm generation, battery reserve, loop pressure, bus temperature and actual change in tank pressure before considering a rollout. Simulated controller responses cannot demonstrate physical recovery.

At tick 126588 the local window scan targeted tick 126755 with 2.854 t silicon missing. The depot still had oxygen but virtually no hydrogen. Seven of eight locally configured tanker slots were accounted for. Without future depot credit, linearly projecting observed losses through departure plus depot margins gives 54.488 t, or 59.852 t with 25% faster losses. Both exceed 54 t. This is a stress case. It does not prove that a timely depot top-up is impossible. Secure the silicon and verify the projected remaining oxygen, mixture, contact and receipt timing before reevaluating. Never count an accepted load as delivered. Check the dashboard for a changed window and for new faults. The local not-before tick and tanker limits differ across checkouts.

## Surface evidence and upkeep

The [monitor](../tools/mission_watch.py) switches to the Malapert theater after the matching mission records a site. It compares complete observations at most 64 ticks apart. Net stock movement can include transfers and consumption. Use the receipt-matched [appraisal procedure](lunar-production.md) and an isolated control interval for actual NEV. No verified surface production was available at this review.

The 117 ticks ending at 126441 recorded 673 repairs consuming 674.4 t. The 117 ending at 126559 recorded 179 repairs consuming 154.15 t. Matched closed supply receipts fell from $53,269 to $17,585 per tick across these windows. The split is keyed to the first closed dodge-supply order, not delivery. Track open commitments and replenishment cycles before attributing savings. Protect Return's parts reserve. No public bids were open at the last check. The feed listed the next tender at tick 127200. Check delivery feasibility and the 10% bond before assigning any value.

## Growth experiments

*Recomputed 2026-12-23: units built away from Earth are scored at 0.79 of list price, as measured in orbit, not 1.10. Material gains fall by about 28% and the single-mission stress case barely breaks even. The 71% drill share is not yet in this model.*

[96 seed designs and schedules plus portfolio trials](seed-search.json) start at 126850 and end at the epoch boundary 131040. The later start excludes the earlier 126750 Kamoʻoalewa opportunity. The search samples transfers and picks the earliest feasible arrival per configuration. The simulator uses a reference hydrogen nuclear stage and estimates lift and landing costs. Orbital vehicle availability, long-duration hydrogen retention, actual landing, contact, deposit size, power and appraisal remain unverified. Staged runs require a separate support flight arriving by seed arrival with at least 14 ticks between launches. Assume support can wait safely.

* **Single mission** — Apophis with two solar arrays, a 15.9 t seed and 3 t support modeled $175.15M incremental material value after $4.70M estimated cost. At zero appraisal credit for copies it adds $10.17M. Under stress those results fall to +$0.19M and −$4.59M.
* **Staged belt option** — Two arrays and separate support fit the sampled Vesta route and model +$55.70M at material value, or −$7.29M with zero copy credit.
* **Multiple sites** — Five distinct single-flight sites at least 50 ticks apart cost $24.01M on a hypothetical $40M budget. Independent construction modeled +$566.16M. Sharing one build slot per tick round-robin reduces it to +$123.42M. Shared construction with 0.4% rare grade, 50,000 t deposits and production exponent 0.8 loses $17.11M. Base assumptions are 2%, 500,000 t and linear production. The portfolio is a greedy sample. Do not add lunar results without modeling competing resources. First measure appraisal and whether build throughput scales across sites.

## Reproduction

Run from the repository root. For a future epoch, update both tick arguments. The local dashboard refresh uses documented free feeds and the existing ledger backup. Avoid starting a duplicate watcher.

```sh
.venv/bin/python -m tools.seed_search --start 126850 --end 131040 > /tmp/seed-review.json
.venv/bin/python tools/lint_vm.py flight_sw/site_carrier_v2.py step_site --strict
.venv/bin/python -m pytest -q tests/test_mission_watch.py tests/test_industry.py tests/test_industry_watch.py
```
