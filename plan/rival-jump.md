# How the companies above us grew

As of tick 143802 (2026-12-24 07:15 UTC). One tick is 5 s. Sources: the public leaderboard, order book, listings and rules; our stored standings (879 rows, ticks 121835 to 143673); our own scans at tick 141409. "Inferred" marks anything not published. Nothing here is approved.

**Answer.** New Atlantis went from $65M to $4.92B in 908 ticks (76 min) by turning mined asteroid ore into hardware. Its growth came in two waves, almost certainly at different bodies. It earned no revenue and had almost no cash. It has been flat since tick 142431. MagicalS is the one growing now, the same way, at $2.7M per tick.

## 1. Top eight (published)

Two reads, ticks 143675 and 143802, 10.6 minutes apart. Growth is $M per 100 ticks.

| # | Company | Score | Off-Earth assets | Infrastructure revenue, total | Belt tonnes, total | Growth, these 127 ticks | Growth, last 1,000 (stored) | Growth, last 2,500 (stored) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | RocketX | $47.116B | $47.144B | $0.036B | 25.98M | -0.5 | -0.8 | -4.4 |
| 2 | swarmy | $8.780B | $2.551B | $5.273B | 7.44M | +11.3 | +12.4 | +11.7 |
| 3 | New Atlantis | $4.899B | $4.902B | $0.0002B | 1.28M | -0.1 | -1.1 | +194.3 |
| 4 | MagicalS | $3.888B | $3.059B | $0.856B | 1.90M | **+265.6** | +14.8 | +100.0 |
| 5 | Us | $3.009B | $0.040B | $3.743B | 0 | +10.4 | +10.5 | +10.4 |
| 6 | Fiberglass | $0.333B | $0.006B | $0.353B | 8 t | 0 | 0 | 0 |
| 7, 8 | Ad Astra, deepkang | $0.004B | 0 | 0 | 0 | 0 | 0 | 0 |

Cash, debt, fleet, stock and unit counts read zero for every company, so they are not published.

## 2. New Atlantis, dated

| Ticks | UTC, 24 Dec | Score | Belt tonnes | What moved |
|---|---|---:|---:|---|
| 121835-134000 | before | $4.1M | 0 | Nothing |
| 134273-138743 | before 00:14 | $3.7M to $2.0M | 0 | Spending; $0.6M to $0.9M of assets off Earth |
| 139122 | 00:45 | $2.5M | 0.4 kt | First ore |
| 139928-140734 | 01:52-02:59 | $8.6M, flat | 8.0 kt | Stopped for about 800 ticks |
| 140959-141523 | 03:18-04:05 | $10M to $65M | 10 to 90 kt | Slow growth, doubling in about 200 ticks |
| **141523-141709** | **04:05-04:21** | **$65M to $2.01B** | 90 to 648 kt | **Wave 1.** Doubling in 23 ticks at best |
| 141734-142042 | 04:23-04:48 | $2.00B to $1.97B | 648 kt | No ore at all |
| **142117-142431** | **04:55-05:21** | **$1.97B to $4.92B** | 649 to 1,284 kt | **Wave 2.** Peak $46M per tick |
| 142431-143802 | to 07:15 | $4.92B to $4.90B | 1,284 kt | No ore, almost no wear |

Which published component moved:

* **Off-Earth asset value: all of it.** It rose $4.90B while the score rose $4.89B.
* **Exports and infrastructure revenue: none.** The total has been $172,625 since before the jump.
* **Contracts, bids won: none.**
* **Belt tonnage** rose with it, 1.27 Mt this epoch: about $3,800 of assets per tonne, against $3,300 for MagicalS in its wave (ticks 142117-142557) and about $660 for swarmy.
* **Cash was not needed.** Score minus off-Earth assets was $0.2M before wave 1 and is -$3.1M now. Inferred: a few million of debt.

## 3. The other leaders

* **RocketX.** Same component, bigger ore. $12.1B to $45.2B in ticks 128229-130072 with 15.5 Mt mined, then $32.5B to $48.0B in ticks 133725-134648 with 3.9 Mt. No ore since. Revenue is negligible.
* **swarmy.** Now revenue only: $247k per tick, less $94k per tick of wear on its assets. Its two mining waves ended by tick 139147.
* **MagicalS.** Both. $31k per tick of revenue, plus mining waves: $0.20B to $2.50B of assets in ticks 142117-142557 (0.70 Mt), and a new one that began near tick 143565 and is running at $2.6M per tick. At this pace it passes New Atlantis in about 380 ticks; waves stop without notice.

## 4. Who emptied the mined-out bodies

Our scans give the first and remaining tonnage. A company cannot have dug more than its published total at that tick (141409): New Atlantis about 57 kt, MagicalS 948 kt, swarmy 7.44 Mt, RocketX 25.98 Mt. This assumes that all ore dug there counts as belt tonnage.

| Body | Dug | Can be ruled out | Left over |
|---|---:|---|---|
| ast_s_0128 | 2,288 kt | New Atlantis, MagicalS | Nothing |
| ast_c_0082 | 2,122 kt | New Atlantis, MagicalS | 2,471 kt ice, 593 kt rare earths |
| ast_c_0179 | 1,052 kt | New Atlantis, MagicalS | 97 kt metals |
| ast_c_0018 | 685 kt | New Atlantis | 238 kt ice, 88 kt metals |
| ast_s_0170 | 288 kt | New Atlantis | 7 kt silicon |
| ast_c_0178 | 187 kt | New Atlantis | 121 kt ice |

* **None of the six explains New Atlantis.** The first three were dug mainly by swarmy or RocketX. Several diggers at one body cannot be excluded. Which of the two is not decidable: we have one scan of each body, and no public endpoint lists landings or digging.
* **Regolith reached zero on all six.** Ice was often left. Regolith is the ore that ends a wave.

**Where New Atlantis holds ore (published by itself).** Its listing and sell orders of ticks 143370-143371 offer platinum-group metals for pickup at `nea_bennu`, `ast_s_0197` and `ast_m_0165`, 300 t or more at each. So it holds stock at three bodies. Which body gave which wave is inferred only. We have no scan of these three.

## 5. Its published material

The SpaceSim repository now answers 404. The organisation's one public repository, [new-atlantis-space-race](https://github.com/New-Atlantis-Space/new-atlantis-space-race), was read, not run. Its last push was 14 December, ten days before the jump. It holds the swarm design (one order writer, a separate verifier, approval of exact terms), a flight playbook and low-orbit station rules. **It holds no mining or self-building recipe**, and its playbook calls asteroid metals a trap. The method behind the jump is not published.

## 6. What to copy within 7,500 ticks

Epoch 14 ends at tick 151200, 7,398 ticks after this reading. At today's pace we add about $0.77B by then: not enough for fourth place, even if MagicalS stopped now.

| Rank | Copy | Value | Effort | Evidence and limit |
|---|---|---|---|---|
| 1 | **Land one self-building mine on an untouched body of 1 Mt or more** | $0.6B to $3.4B at `ast_c_0167` | The planned flight, cap $4M | Its 890 kt without ice, times $660 (swarmy) to $3,800 (New Atlantis) per tonne. $1.9B passes New Atlantis as it stands |
| 2 | **Let the site double freely once it is stable** | Decides whether the site gives its value in 200 ticks or in thousands | Controller settings and one offline test | New Atlantis changed from doubling in about 200 ticks to 23. Peak $46M per tick is about 250 units per tick at $180k each (inferred). We cap an assembly at 50 units for the night, and a night on these bodies is not measured. In orbit the server allowed 3 builds per tick for each shipyard unit and about 1 for each fabricator; on a surface the limit is unknown |
| 3 | **Send a second seed to a different body before the first runs out** | About as much again; it gave New Atlantis $2.9B | A second flight and its approval | Wave 2 began 408 ticks after wave 1 ended. The flight times our planner searches are 116 to 463 ticks, so it must leave early |

Choose bodies by regolith, then by ore other than ice. Untouched at tick 141409, in kt (the flights are not costed here):

| Body | Regolith | Rare earths | All but ice | Inclination |
|---|---:|---:|---:|---:|
| ast_s_0034 | 800 | 654 | 3,419 | 0.1° |
| ast_c_0225 | 808 | 843 | 1,978 | 0.7° |
| ast_s_0169 | 407 | 331 | 1,730 | 6.5° |
| ast_c_0106 | 450 | 469 | 1,104 | 1.8° |
| ast_c_0167 (planned) | 362 | 378 | 890 | 6.1° |

**Not worth copying:** its metal sales. The orders show no trade in the 32-tick window, and its revenue total has not moved.

**Asteroid assets last.** New Atlantis lost 0.08% over its last 1,000 stored ticks, swarmy about 3.5%. Inferred: no debris out there, or units kept repaired.

## 7. Unknown

* Which machines it builds, how many, and what changed near tick 141523. The public `configure_von_neumann` action could do it; nothing shows that it was used.
* Its starting load, route and first landing.
* Whether each wave ended because ore ran out (likely) or because it stopped.
* The reserves of its three bodies, and whether they are finished.
* Whether MagicalS is on a new body, and how large that body is.
