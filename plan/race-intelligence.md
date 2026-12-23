# Competitive intelligence and lunar recovery

The [industrial watch](industrial-watch.md) now includes both panels. Run one local writer using the documented refresh command. No credentials, raw receipts or private snapshots belong in Git. The watcher does not submit orders. It polls every 120 seconds while the process remains active.

## Race to the next rank

The [tracker](../tools/race_intel.py) saves selected public scores in the standings table of data/industry/decisions.db. Repeated readings replace the same leaderboard tick. It matches company IDs across rank changes. The default view divides reported epoch value added by elapsed epoch ticks. The sampled tabs use actual NEV changes from the oldest available reading within 250 and 1,000 ticks, restricted to this epoch and a minimum span of 10 ticks. Identical spans collapse into one tab. The comparison panel uses the shortest available sampled tab when Epoch is selected.

- Closing rate equals our NEV growth minus the current target’s growth. A positive rate closes a positive gap. Divide the gap by that rate and round up for ticks to tie. A shrinking lead over a lower-ranked company is evaluated the same way. The earliest projected challenger is highlighted.
- Required growth equals target growth plus the current gap divided by ticks left in this epoch. This is a planning horizon. No assumption is made that the competition ends at the epoch boundary. A changing rank can change the target.
- Compare infrastructure revenue and the change in off-Earth asset value alongside NEV. These are reported indicators with different accounting bases. They cannot establish causal attribution. Zero public fields may reflect reporting limits. Short windows are sensitive to discrete purchases, asset revaluation and receipts.
- As an initial check at tick 121870, our 35-tick NEV pace was about $122.6K versus $20.2K for swarmy. Our reported infrastructure revenue rose by $5.95M and our off-Earth assets declined by $1.66M. Their corresponding changes were +$1.05M and −$0.34M. Preserve profitable infrastructure and investigate the asset decline before extrapolating. A sustained change of pace invalidates the projected tie.

## Lunar recovery

The [receipt review](../tools/lunar_review.py) counts only refuels matching this expedition’s rocket since its start. It distinguishes instruction state, confirmed outcomes, rejected loads and unresolved receipts. A confirmed transit or recorded surface phase suppresses further launch searches. The tick 121800 backup showed 24 rejected refuels, 12 involving propellant ratio. A load state alone does not establish success.

The search checks tank limits and hydrogen loss for each of seven flight times across 150 ticks. Without measurements, results rank by combined present fuel requirement. They do not establish a stock-covered departure. Earlier inferred deficits, if shown separately, are bounds only. The fit tick is the first modeled tick the needed hydrogen fits onboard. Always check the latest paired mixture, actual inventory and departure receipt.

Optionally supply data/industry/lunar-stock.json locally with numeric tick, rocket matching the ledger assembly ID, node matching the configured origin, payload_t, aboard and depot. Each of the last two objects must contain lox and lh2 in tonnes. Use free depot stock after other commitments. Only the latest observed source tick matches. A valid measurement enables ranking by deficit first. Neither mode models a full sequence of load receipts, depot consumption by other ships or navigation and controller clearance.

Run `.venv/bin/python -m pytest -q tests/test_race_intel.py tests/test_industry_watch.py tests/test_fuel.py tests/test_depot.py` for offline checks.
