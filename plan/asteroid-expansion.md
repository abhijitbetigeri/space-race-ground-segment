# Asteroid expansion: what the evidence supports

As of tick 143726, epoch end 151200. Standings and scans are measured. Mine values are simulated. Nothing here is approved, ordered or configured.

**Answer.** Prove one mine on `ast_c_0167`, then send the second ship to `ast_s_0026`. It is the only body within reach whose deposit could change our rank by a large margin. How many machines a site can build per tick decides the result, and the first landing measures it.

## What rivals got from their mines (measured)

| Company | Ticks | Mined | Hardware gained | Per tonne | Fastest |
|---|---|---:|---:|---:|---:|
| New Atlantis | 141110-141709 | 637 kt | +$2.00B | $3,134 | $19M per tick |
| New Atlantis | 142142-142431 | 634 kt | +$2.95B | $4,647 | $46M per tick |
| MagicalS | 142117-142740 | 702 kt | +$2.30B | $3,278 | $13M per tick |
| swarmy | 135298-136993 | 4,706 kt | +$2.27B | $482 | $10M per tick |
| swarmy | 137300-139147 | 2,017 kt | +$1.30B | $646 | $3M per tick |

- **New Atlantis grew in two bursts of about 635 kt each,** with almost no mining between them. Two deposits of that size, each worked out, would look like this. The public data does not name the bodies.
- **Deposits of this size are enough.** 640 to 700 kt gave $2.0B to $2.9B. We have scanned nine reachable bodies with 380 to 2,600 kt of the two ores our mine uses.
- **A limit of three builds a tick does not hold for them.** $46M a tick is at least 180 machines a tick, even at the price of our most expensive one. Whether that came from one site or several is unknown.
- **The spread is wide.** The same tonne gave from $482 to $4,647. Our simulation assumes about $1,800.

## What our own machines scored (measured)

From the [surface appraisal](surface-appraisal.md):

- **A machine on the lunar surface scores 0.88 of list price times its health,** the same as in orbit. The simulation uses 0.79 and leaves health out, so new machines are worth more than it says and worn ones less.
- **Three builds a tick is not the limit on a surface.** Six were accepted in one tick. One build per fabricator module fits every receipt, but the real limit was never reached.
- Neither has been measured on an asteroid.

## Where a mine could go

One ship each with the cargo of `ast-mine-1`, by the service's own flight rules. "Value" is 420 ticks after landing, with no build limit and before costs.

| Body | Can leave | Lands (cheapest flight) | Regolith / rare earths, kt | Value |
|---|---|---:|---:|---:|
| `ast_c_0167` | 143830-143980 | 144210 | 362 / 378 | $1.31B |
| `ast_m_0155` | 143900-144830 | 144699 | 213 / 525 | $0.76B |
| **`ast_s_0026`** | **145510-145590** | **145853** | **1,452 / 1,183** | **$4.90B** |
| `ast_s_0116` | 145870-146200 | 146319 | 208 / 169 | $0.75B |
| `ast_m_0119` | 146370-147130 | 146909 | 260 / 646 | $0.88B |
| `ast_c_0084` | 146410-146730 | 146969 | 272 / 285 | $0.98B |
| `ast_c_0048` | 146660-146980 | 147229 | 267 / 280 | $0.89B |
| `ast_s_0169` | 147510-147670 | 147959 | 407 / 331 | $1.35B |
| `ast_c_0106` | 150010-150130 | 150439 | 450 / 469 | $1.44B, only 760 ticks before the end |

Regolith is usually what runs out first, so `ast_m_0155` is worth less than its total suggests.

## What would break it

`ast_s_0026`, simulated value in $M by ticks after landing:

| Case | 300 | 500 | 700 |
|---|---:|---:|---:|
| 200 builds a tick | 1,272 | 3,232 | 4,140 |
| 50 builds a tick | 531 | 1,456 | 2,229 |
| 12 builds a tick | 169 | 356 | 543 |
| 3 builds a tick | 57 | 112 | 167 |
| Grades x0.71 and half the ore | 1,509 | 2,459 | 2,459 |

### To the end of the epoch, at three builds a tick

Simulated value in $M at 0.88 of list, by ticks after landing. The last column is at tick 151200.

| Body | 1,000 | 2,000 | 3,000 | End |
|---|---:|---:|---:|---:|
| `ast_s_0026` | 277 | 582 | 888 | 1,610 |
| `ast_s_0026`, 12 builds a tick | 923 | 1,916 | 2,774 | 4,250 |
| `ast_c_0167` | 278 | 556 | 808 | 732, after a peak of at least 1,060 |
| `ast_s_0169` | 278 | 566 | 818 | 879 |
| `ast_c_0084` | 274 | 533 | 785 | 830 |
| `ast_c_0048` | 278 | 536 | 788 | 821 |
| `ast_m_0119` | 271 | 527 | 779 | 787 |
| `ast_s_0116` | 271 | 524 | 665 | 665 |

A large deposit pays even at a slow pace, because it does not run out. Each row assumes its site gets three builds a tick of its own.

Still unknown, and able to reduce any row to a loss of the mission's cost: the landing, power and heat on the body, and whether it has nights. Our last new site, on the Moon, died in its third night, and the simulator did not predict it.

## The seven-site projection of $8.03B

Do not plan on it. It uses catalogue bodies such as Itokawa with an assumed 500 kt each and a fixed eight builds per site and tick. The bodies above have scanned deposits. Its own case without hardware credit loses $32M.

## Order of work

1. `ast-mine-1` to `ast_c_0167`, leaving at 143920.
2. From its landing, about 144210, record accepted builds per tick, battery, temperature, and the score of the first machines.
3. Decide on `ast_s_0026` by tick 145400. With a landing reserve of 0.11 its best departure is 145560, at 5.73 km/s and about 172 t of fuel. Its ship has to be bought 65 to 130 ticks before it leaves. The last mission has cost $4.6M so far, so expect about $5M, with separate approval.
4. The other bodies only if the first site survives and builds more than a few machines a tick.

## Reproduce

```sh
python -m tools.asteroid_expansion waves
python -m tools.asteroid_expansion sites
python -m tools.asteroid_expansion stress ast_s_0026
python -m pytest -q tests/test_asteroid_expansion.py
```

The first three read saved files in `data/industry`, which are not in the repository.
