# First-place strategy research

**Keep spending on hold.** Prioritize a surface construction-rate measurement, then measure the NEV retained per assembly through a full night. Those two results determine whether scaling the current design is worth pursuing. No order, paid stand, deployment or controller edit is part of this study.

[70 offline trials](first-place-trials.json) · [Standings snapshot](first-place-standings.json) · [Replay](../tools/first_place.py) · [Mission evidence and costs](growth-proposal.md) · [Published score rules](https://space-race.durableintel.com/docs/physics) · [Assembly and foundry rules](https://space-race.durableintel.com/docs/actions)

## 1. What the leaderboard requires

At tick 139878, 1,242 ticks remained to the epoch boundary. ExploreAGISwarm held $2.592B, swarmy $8.448B and RocketX $47.238B. The preceding 228 ticks imply total growth of $4.73M per tick to pass second or $35.93M to pass first, against our $106K. Extrapolating the 983-tick window instead requires $4.90M and $35.80M. These are all-time NEV standings. Do not assume the gap disappears at the epoch boundary.

At the recent pace we needed about $5.75B of incremental value to pass second including a $4.6M mission cost stress allowance. That allowance is a sensitivity, not approval. For a 650-tick run ending by 141120, operations must start by **140470**. Subtract actual flight and staging lead times to find the last departure. A decision to wait for better evidence may forfeit this window.

## 2. Grow the production chain longer

The current planner changes from balanced industrial growth to solar banks at 20,000 productive units by default. In the offline replay, raising the threshold to 100,000 effectively keeps building extractors, refineries and factories throughout. Compare at identical phase, stock, single starter, cargo, reserves and 650 post-landing ticks.

| Productive units before switching | Incremental site value |
|---:|---:|
| 1,000 | $1.62B |
| 5,000 | $3.73B |
| 20,000 | $5.24B |
| 100,000 | $6.79B |

The $1.55B difference from the default is conditional on a rich deposit and rapid local construction. The largest threshold is a tested policy, not an optimal number or an instruction to change the controller. The 100,000 setting reached 37,161 units in 766 assemblies and exhausted the assumed ore. About $6.70B came from modeled hardware value. Surface credit must be roughly 67% of list or better to pass the short-window second-place hurdle, holding all other assumptions constant. Using zero copy credit invalidates the case.

### Failure conditions

| Change from the $6.79B scenario | Value at 650 ticks |
|---|---:|
| 2M t of combined reserves | $4.87B |
| 500,000 t of combined reserves | $1.23B |
| Rare grade parameter 0.08 | $4.74B |
| Rare grade parameter 0.02 | $144M |
| Fixed three builds per tick | $71M |
| Planner every other tick | $6.16B |
| No usable old stock | $5.89B |
| Solar flux reduced 25% | $6.75B |

The dominant uncertainties are reserve depth, yield, surface build law and actual appraisal. The orbital trial cited in the growth proposal increased allowable builds from 12 to 13 with a fabricator. That is an orbital analogue. No direct surface throughput measurement is established. Do not infer a deposit from a nearby survey cell. The 0.23 input is an optimistic historical parameter. Raw survey readings are not verified recoverable yield. The planner sees the assumed grade, which favors faster convergence.

### Cargo and second ship

At 500,000 t reserves and 500 ticks, standard cargo returned $1.234B, shifting 3 t of parts into avionics returned $1.298B and two standard ships returned $1.302B. The second ship arrives one light cycle later at the same site, sharing the original deposit. Its modeled edge over the single avionics-heavy load is only $3.45M before its additional mission cost. When old stock is unavailable the avionics-heavy load falls to $1.056B versus $1.229B standard. At 3M t and 650 ticks with continued industrial production, standard cargo outperformed avionics-heavy cargo by $670M. Keep the standard 3 t parts, 5 t avionics, 3 t silicon mix pending further evidence. These are delivered payload comparisons. No second launch trajectory is certified.

## 3. First place requires denser production

The published company cap is 2,048 assemblies. The local surface safety setting is 50 units per assembly until the heat loss of large stacks is understood. The simulation allows up to 10,000 stationary units, which is a different limit. Reserving 204 orbital stations and one wreck leaves at most 1,843 assemblies before other fleet needs. Even filling those with 50 copies of the most expensive current v3 factory ($279,000 list, 79% modeled credit) adds only $20.31B of hardware, far below the $44.65B gap. This bounds this hardware strategy only.

At the simulated mixed fleet's $180K per active unit, closing that gap with hardware alone requires about **135 units per available assembly** plus replacement for wear and operating costs. At the tested $6.79B per 3M t site, seven equivalent sites would require 21M t and about 5,362 assemblies at current density. More starts alone cannot solve the cap.

### Test a second production site with continuous illumination

The [160 thermal trials](density-trials.json) compare a lunar ridge and a constant-light proxy using the [offline heat model](../tools/density_research.py). Each trial starts empty at phase 14, runs for 164 ticks, reduces flux by 25% and varies the fraction of idle electrical load converted to heat. The screen requires 238–345 K, at least 10% second-cycle charge and a surviving unit. Four designs run separately. The miner can extract, while the refinery and factory have no input stock. These are survival screens, not throughput tests.

At 150 units per assembly and 50% idle heat, all four designs pass in constant light versus only one on the lunar ridge. At 75% idle heat all four pass in both settings. At zero idle heat no lunar design passes and only two constant-light designs pass. The model shares the fixed part of insulation loss. It has no direct measurement of how a large assembly handles heating. Continuous light is an assumed comparison, not an observation about a specific body.

The long-run strategy is to use a daylight lunar operation to validate real throughput and value, then qualify a continuously illuminated site for denser production. Require actual thermal evidence before changing the safety threshold. Examine the published native self-replicating foundry option for daughter carriers to discovered uncolonized belt asteroids. Compare only verified compatible designs, charge every daughter against its parent's supplies and use independent reserves only where measured. A standing order or automatic daughter launch would require explicit approval. Keep an independent agent responsible for rejecting any case that double counts inventory or exceeds the assembly budget.

## 4. Reproduce and challenge

Use the project virtual environment and the rule engine on the research branch. The study uses the corrected v3 mine planner and a simulated server from the test suite. The test server assumes immediate orders, no contact losses and successful delivery. Values are modeled change in site hardware and stock after subtracting initial ground inventory, before mission costs, alternative uses of cargo and other company activity. Defaults use 79% of list for surviving hardware, 0.87 regolith, 0.23 rare grade, phase eight after sunrise, full reference stock and hull recovery, three batteries and a finite shared reserve. The partial hull case uses 1% salvage. Each trial checks stock conservation, mined mass and local assembly count. The sweep is a sensitivity study, not a probability forecast.

```sh
python -m tools.first_place > /tmp/first-place-trials.json
python -m tools.density_research > /tmp/density-trials.json
python -m pytest -q tests/test_first_place.py
```

The operator separately recorded mission-specific approval for moon-mine-4 in commit 5af5429. The research base is c8c5a46. No new threshold, different cargo, second ship or autonomous launch is authorized by these trials. Check live state before making recommendations. The public status board showed no flight at tick 139893. The public leaderboard at tick 139903 still placed us third at $2.595B, behind $8.450B and $47.238B.

The public [leaderboard](https://space-race.durableintel.com/v1/leaderboard) changes continuously. Recompute both windows and remaining time before any decision. The earlier asteroid estimate used a superseded valuation model. Use the corrected [swarm notes](swarm-review.md). The reference team's separate [swarm roles](https://github.com/New-Atlantis-Space/SpaceSim/blob/main/docs/swarm-design.md) informed the proposal and independent review split.
