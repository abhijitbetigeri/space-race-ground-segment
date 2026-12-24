# Asteroid capacity and final batch size

**Does the gain from sizing the last batch survive? Yes, at about half the size, and only in the model.** The claim was $5.49B to $6.87B, a gain of $1.38B. With every correction it is **$4.11B to $4.84B, a gain of $731M**. All figures are simulated.

| Corrections applied | Original batches | Sized | Gain |
|---|---:|---:|---:|
| As claimed: 1.10 of list, clean drill | $5.488B | $6.866B | $1.378B |
| 0.79 of list, clean drill | $3.944B | $4.926B | $982M |
| **0.88 of list, drill at 71%** | **$4.111B** | **$4.843B** | **$731M** |
| 0.79 of list, drill at 71% | $3.693B | $4.348B | $655M |

- **It needs speed.** At four builds per site per tick the gain is $274M. At one build it is zero, because no deposit runs out before the end.
- **It comes from two sites.** Only Ryugu and Bennu still exhaust their assumed 500,000 t. Didymos no longer does.
- **It cannot be collected now.** The first departure was tick 136300. At tick 139,978 the live search found no asteroid flight that gains anything by 141120; the least bad one loses $4.21M.
- **Health is not in the score.** Wear leaves the modeled units at 90% to 96%. If the score follows health in proportion, both columns fall by about 6% and the gain stays at $732M.

**Hold launches.** Build rate on a surface, unit score on a surface, ore grade and deposit size are all unmeasured.

[Saved flight schedule](belt-later.json) · [Fifteen comparisons](capacity-results.json) · [Simulator](../tools/capacity_review.py) · [Tests](../tests/test_capacity_review.py)

## Why the batch matters

Ryugu and Bennu each use an eight-array seed. Each copy consumes 58.1552 t of raw feedstock after crediting recipe coproducts. The original planner attempted a batch too large to finish and ran out of raw material while preparing it, stopping at 5,351 units. Sizing the final batch to the remaining deposit yields 8,598 units including one imported seed. Each site mines 499,960.158 t from a hypothetical shared 500,000 t pool. The resulting 39.842 t cannot fund another whole copy.

The static check divides the initial reserve by the reverse bill of materials for one copy, rounds down, adds the seed and enforces the 10,000-unit limit. Repairs can reduce that attainable total. An alternative keeps 5% of the deposit outside the initial sizing budget. Both still simulate repair consumption, actual shared extraction and remaining stock valuation. The adaptive variant invokes the industry's optional fit_reserves switch with the original cap. It recalculates the largest affordable whole batch from inventory, remaining reserves and repair needs. It matches the static result on this input. Use the adaptive check for previously worked sites when measured stocks are available.

Material value prices a copy at its raw bill of materials. List value prices it as the game priced the factory built in orbit at tick 137001. The commitment is $28.68M.

| Six-site scenario | Material value | List value |
|---|---:|---:|
| Eight builds per site per tick, original batches | $4.111B | $6.507B |
| Eight builds, static or adaptive sizing | $4.843B | $7.804B |
| Eight builds, 5% sizing buffer | $4.745B | $7.633B |
| Eight builds, at most four arrays, static sizing | $4.756B | $7.316B |
| Four builds, original → sized | $3.043B → $3.318B | $4.872B → $5.332B |
| One build per site per tick, either | $1.002B | $1.607B |
| One build across all sites per tick, either | $188M | $318M |
| Eight builds, lower grade, reserve and productivity, either | −$18.27M | −$12.87M |

With zero credit for copies the sized plan ends at +$4.70M, all of it raw ore counted at 8% of its price. The model omits operating cash costs.

Compact designs reduce modeled launch commitments to $28.43M but reach the unit ceiling sooner. Kamoʻoalewa hits the assembly limit even in the adaptive case. Apophis, Didymos and Eros run out of time. Spare payload across the original flights ranges from 0.188 to 2.813 t per flight, insufficient for a second seed. Additional flights or a separate locally fabricated assembly require independent qualification and must debit the same deposit. No duplicate reserve pools are included.

## Replay

Run from the repository root using the project environment. Only compare the campaign to a matching epoch. The archived forecast was made at 136003 with first departure 136300. Use the current forecast after any departure has passed. The replay checks unique sites, launch spacing, trajectory-grid reconstruction, mass and energy balance, and agreement with the forecast's original eight-build scenario. Timing-only comparisons use the modeled endpoint. If the forecast holds no portfolio, the study reports `no candidate` with the least bad flight instead of failing. No real-world flight, deposit, thermal margin, or asset value has been certified.

```sh
python -m tools.capacity_review
python -m tools.capacity_review --forecast data/industry/belt-forecast.json
python -m pytest -q tests/test_capacity_review.py
```
