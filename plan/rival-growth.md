# How second place grows, and when a mine of ours would pass it

As of tick 140054 (2026-12-24 02:03 UTC). One tick is 5 s. Standings are measured. Every mine figure is simulated. Nothing here is approved.

**Answer.** Second place grows in waves and has been level for 900 ticks. Mission 4 passes it about 655 to 770 ticks (55 to 65 min) after landing, before the epoch ends at tick 141120, if builds grow with the fabricators and the site holds 3 Mt of ore or more. If either is not so, one site is not enough, and the next step is a second site on another deposit.

## 1. How fast second place grows (measured)

Gap: $5.844B ($8.453B against our $2.609B).

| Last ticks (covered) | Second place, $ per tick | Off-Earth hardware | Infrastructure revenue | Belt t per tick | Ours, $ per tick |
|---|---:|---:|---:|---:|---:|
| 100 (76) | -1k | -241k | +240k | 0 | +92k |
| 500 (479) | +2k | -238k | +240k | 0 | +104k |
| 1,000 (983) | +61k | -180k | +241k | 62 | +105k |
| 3,000 (2,983) | +511k | +271k | +240k | 681 | +105k |
| 5,000 (4,982) | +847k | +609k | +238k | 1,354 | +100k |

| Phase | Ticks | Score | Hardware | Belt tonnes |
|---|---|---:|---:|---:|
| First wave | 134972-136715 | +$2.84B, $1.63M per tick | +$2.43B | 3.65M |
| Decline | 136715-137375 | -$295M | -$450M | 1.08M |
| Second wave | 137375-139147 | +$1.74B, $0.98M per tick | +$1.32B | 2.00M |
| Level | 139147-140054 | -$39M | -$257M | 0.01M |

* It is neither a line nor an exponential. Earlier notes disagreed because each took its window from a different part of a wave.
* Hardware value carries all the change. Revenue stays near $240k per tick whatever the hardware does.
* Right now the wear of the hardware cancels the revenue. We close about $0.1M per tick.
* A third wave can start at any time. The fields give no warning before the belt tonnage rises.

## 2. What the score counts

`physics.md` section 6 counts cash, active off-Earth infrastructure, fleets and stock, minus debt. Active hardware scores 1.10 x the catalog's 0.8 = 0.88 of list; in orbit we measured 0.79 to 0.88. Stock on the ground scores 0.08.

* Both waves of second place added about $660 of hardware per tonne mined. By the recipes a tonne can become $1,660 to $5,200 of hardware, and at most $119 of stock. So the value is built units, not tonnes.
* The leader mined 868,000 t in intervals where its hardware value fell, and gained $2.5B in intervals without belt tonnage.
* Fastest doubling of hardware value over 200 ticks: 189 ticks for second place, 274 for the leader, 109 for fourth place while it was still under $0.1B. **The simulated mine doubles in about 45 ticks from tick 200 to 400, faster than anything on record.** Second place needed 6,100 ticks from $50M to $2B; the simulation needs about 220.

## 3. When mission 4 passes second place (simulated mine, measured standings)

Landings are possible 5 to 14 ticks after a sunrise: about ticks 140126, 140208 and every 82 after that. The last mission needed 159 ticks from its first refuelling to landing. The table takes 140208 and $3.6M of cost; one sunrise earlier or later moves every crossing by about 82 ticks (7 min). Hours count from tick 140054.

| Mine | Second place as in the last 1,000 ticks | As in the last 3,000 | Repeats its best wave |
|---|---|---|---|
| Unlimited ore: $69M at 300, $2.2B at 500, $5.3B at 600 | tick 140864, 1.1 h | 140875, 1.1 h | 140948, 1.2 h |
| 3 Mt of ore | 140878, 1.1 h | 140901, 1.2 h | 140977, 1.3 h |
| 2 Mt of ore, stops at $5.5B | 148573, 11.8 h | never | 170360, 42 h |
| 2 Mt, solar banks from 5,000 units on | 140982, 1.3 h | 141033, 1.4 h | 142181, 3.0 h |
| 500 kt of ore, stops at $1.3B | never | never | never |
| Three builds a tick: $127M at 1,000, $555M at 4,000 | 171749, 44 h | never | 175357, 49 h |
| Doubles as fast as second place at its best | 141716, 2.3 h | 141749, 2.4 h | 141822, 2.5 h |

"Never" means not within 60,000 ticks (83 h). The size of the deposit is unknown and decides as much as the build rate. Without a mine we do not pass at any of these paces either.

## 4. The next step (proposals)

**If mission 4 works: a second site on another deposit.** It is the only option that helps when one site is too small.

| Option | Cost | Gain, simulated | Measure first |
|---|---|---|---|
| **Second site, other deposit** | $3.6M, ceiling $4.6M | +$1.17B if each deposit holds 500 kt; +$144k per tick if builds stop at 3. Little if site one has 3 Mt or more | Site one: a machine built there scores, runs through one night, and the build limit named in the first refusal. Site two: grade, light, and that its ore is separate |
| Open 40 assemblies per look instead of 8 | $0 | Passes 90 to 160 ticks sooner. Nothing below about 500 ticks | Actions stay under 256 per tick; ore over 3 Mt |
| Second seed at the same site, 82 ticks later | $3.6M | Passes 10 to 47 ticks sooner; nothing under either limit | Not worth it |
| Two seeds together, or a seed twice as large | $3.6M more | Passes 14 to 57 ticks sooner; nothing under either limit | Too late for this flight |

One extra site is not always enough. Sites needed to pass within 10,000 ticks, one landing every 164 ticks:

| Limit at each site | Last 1,000 ticks | Last 3,000 | Cost |
|---|---:|---:|---:|
| 500 kt of ore | 5 | 6 | $18M-22M |
| Three builds a tick | 5 | 8 | $18M-29M |

**If it fails:** do not send the same load again. The cause picks the step:

* Refused or never leaves: the ship stays in orbit. Replan; at most one more tanker, about $0.6M.
* Freezes or gets no power: use its readings to correct the model, then propose a site with constant light. Asteroid flights take 360 to 580 ticks and were modeled at $4.7M; no landing or deposit there is verified.
* Builds but does not score: stop mining plans. Nothing else we know closes the gap.

## 5. What cash alone can do

Nothing that changes rank. Stations built on Earth lose $455k per flight. Solar banks made in orbit gain $224k on the first flight and $0.62M over five, modeled, and wear removes that in about 600 ticks.

## Reproduce

```sh
python -m tools.rival_growth             # saved history; --live reads the local standings
python -m tools.rival_growth --capital   # sections 2 and 5
python -m tests.test_rival_growth        # new mine curves, about two minutes
python -m pytest -q tests/test_rival_growth.py
```

[History](rival-history.json) · [Mine curves](mission-curves.json) · [Results](rival-results.json) · [Code](../tools/rival_growth.py) · [Tests](../tests/test_rival_growth.py)
