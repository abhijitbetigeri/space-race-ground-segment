# Asteroid capacity and final batch size

*Recomputed 2026-12-23 with the corrected physics: units built away from Earth are scored at 0.79 of list price, measured in orbit, not 1.10. Every gain falls by about 28% and the stress case loses $9.01M, not $1.32M. Sizing the last batch still pays. The hold stands. The 71% drill share is not yet in this asteroid model, so its pace is still optimistic.*

**Hold launches.** At the same assumed $28.84M commitment the six-site model gained $982M by shrinking the last batch to available ore. The result depends on unverified construction throughput, appraisal and deposit measurements. With zero appraisal on locally made copies the improved plan loses $18.53M. Costs omit incremental operating cash expenses.

[Saved flight schedule](belt-later.json) · [Thirteen comparisons](capacity-results.json) · [Simulator](../tools/capacity_review.py) · [Tests](../tests/test_capacity_review.py)

## Why the batch matters

Ryugu, Bennu and Didymos each use eight-array seeds. Each copy consumes 58.1552 t of raw feedstock after crediting recipe coproducts. The original planner attempted a batch too large to finish and ran out of raw material while preparing it. Each site stopped at 5,351 units. Sizing each final batch to its remaining deposit yields 8,598 units including one imported seed. Each site mines 499,960.158 t from a hypothetical shared 500,000 t pool. The resulting 39.842 t cannot fund another whole copy.

The static check divides the initial reserve by the reverse bill of materials for one copy, rounds down, adds the seed and enforces the 10,000-unit limit. Repairs can reduce that attainable total. An alternative keeps 5% of the deposit outside the initial sizing budget. Both still simulate repair consumption, actual shared extraction and remaining stock valuation. The adaptive variant invokes the industry's optional fit_reserves switch with the original cap. It recalculates the largest affordable whole batch from inventory, remaining reserves and repair needs. It matches the static result on this input. Use the adaptive check for previously worked sites when measured stocks are available.

| Six-site scenario | Material appraisal |
|---|---:|
| Eight builds per site per tick, original batches | $3.944B |
| Eight builds, static or adaptive sizing | $4.926B |
| Eight builds, 5% sizing buffer | $4.783B |
| Eight builds, at most four arrays, static sizing | $4.809B |
| Four builds, original → sized | $3.300B → $3.955B |
| One build per site per tick, either | $1.136B |
| One build across all sites per tick, either | $199M |
| Eight builds, lower grade, reserve and productivity, either | −$9.01M |

Compact designs reduce modeled launch commitments to $28.46M but reach the unit ceiling sooner. Kamoʻoalewa and Apophis hit the assembly limit even in the adaptive case. Eros runs out of time. Spare payload across the original flights ranges from 0.157 to 2.813 t per flight, insufficient for a second seed. Additional flights or a separate locally fabricated assembly require independent qualification and must debit the same deposit. No duplicate reserve pools are included.

## Replay

Run from the repository root using the project environment. Only compare the campaign to a matching epoch. The archived forecast was made at 136003 with first departure 136300. Use the current forecast after any departure has passed. The replay checks unique sites, launch spacing, trajectory-grid reconstruction, mass and energy balance, and agreement with the forecast's original eight-build scenario. Timing-only comparisons use the modeled endpoint. No real-world flight, deposit, thermal margin, or asset value has been certified.

```sh
python -m tools.capacity_review
python -m tools.capacity_review --forecast data/industry/belt-forecast.json
python -m pytest -q tests/test_capacity_review.py
```
