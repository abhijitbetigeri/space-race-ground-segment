# Growth proposal, tick 136,900

Nothing is approved now. A was approved, flown and lost. C is the current proposal. Everything below C is older and kept for its evidence.

## C. Fourth lunar mission, in two steps

**Step 1. Orbital trial.** Build one seed factory at `leo_freeflyer` from parts already there: 11 t of parts and 1.7 t of avionics out of 1,678 t and 72 t, no cash. Then ask for 20 more solar units, more than any fitted law allows. The refusal states the build limit, which separates the laws that still fit: 12 a fabricator adds nothing beside a shipyard, 13 it adds one, 15 it adds three. The standings show what a static-frame unit scores. If the request were accepted in full it would use 166 t of parts and 34 t of avionics.

**Result of step 1, tick 137,008.** The limit was 12 with four shipyard units and 13 with the seed factory added. A limit fixed at 3 per site is excluded in orbit. Two laws still fit: one build per fabricator (two per shipyard core), and 1.5 per fabricator and core, rounded down. The simulation uses the lower one. The factory scored $110,884, which is 0.88 of its list price; the simulation uses 0.79. Its controller runs, and it was at 285 K with full power. No surface figure was measured.

**Step 2. The mission.** `moon-mine-4` in `company/config.json`: the 15.35 t seed factory with 3 t of parts, 7 t of avionics and 3 t of silicon to `malapert_ridge`.

* Cost: one ship and four tankers, about $3.6M at the prices of the last mission. Ceiling $4.6M with a fifth tanker.
* Departure: 120 h flights at 4.57 km/s. The departure tick is chosen so that the ship lands 5 to 14 ticks after sunrise, with at least 40 ticks of light ahead. Such departures repeat every 82 ticks.
* Upside, simulated only, with the ore grades of the nearest survey cell (regolith 0.83, rare earths 0.16) and unlimited ore: $15M at 200 ticks after landing, $69M at 300, $300M at 400, $2.0B at about 495. With 5 t of avionics the site waits about 70 ticks at three machines: $42M at 300, $199M at 400. Earlier figures used a survey cell 11 degrees away.
* If the site never builds more than 3 units a tick: $125M at 1,000 ticks, $554M at 4,000.
* Downside: the whole amount.
* The mine starts from either of two sources of parts: the stock beside the lost factory (33 t metals, 25 t parts, 4.8 t avionics, 3 t silicon, still there at tick 136,675) or the hull of the new ship. It stalls at two machines if both are mostly unusable, for example 60% of the hull and none of the stock. Without silicon aboard it needs the stock.
* Stop: no departure within 250 ticks of docking, or five tankers used, or the approved amount reached.

**Approved 2026-12-24**, up to $4.6M, with the seven open assumptions below accepted for this mission only.

**What nobody has measured.** Each of these holds the mission until a person accepts it by name in `company/evidence.json`:

| Assumption | What the simulation takes | If it is wrong |
|---|---|---|
| Ore in the ground | unlimited | growth ends when it is gone: 50,000 t caps the site near $121M, 500,000 t near $1.2B, 2M t near $4.9B |
| Yield follows the ore grade | grade x catalogue rate x 0.71 | slower or faster growth; the planner corrects itself from the stock |
| Build rate on the surface | 1 per fabricator per tick | see the 3 per tick case; in orbit a fabricator adds at least 1 (step 1) |
| Solar power on the surface | 120 kW per array at full sun | slower growth, longer charging; 25% less was simulated |
| Score of a surface unit | 0.79 of list; 0.79 to 0.88 seen in orbit | the mine may grow and count for less |
| Heat loss of many units | assemblies stop at 50 units | larger assemblies would freeze |
| Departure tick does not matter | true on another route | the order is refused and the ship stays in orbit |

## Result of C

**Tick 140,309.** The ship landed at tick 140,128 after two tankers, booked at $2.26M in all. The factory grew to 43 machines and lost none through its first two nights. Up to 6 units were built in one tick, so the limit of 3 does not hold on the surface. The value of our hardware and stock away from Earth rose from $31.7M to $41.1M. By then the regolith was gone: the rigs report 0.0 t remaining after roughly 2,000 t (estimate from the simulator and the machines built). Rare earths still came up. Growth therefore ends near this size, and every figure above that assumes a large deposit is void for this site.

## D. Second lunar site and a search for large deposits, approved 2026-12-24

* `moon-mine-5` to `shackleton_rim`, up to $4.6M, with 5 t of parts, 7 t of avionics and 3 t of silicon. It tests whether another lunar site has ore of its own. Simulated with 2,350 t of ore: $6.5M after 300 ticks. It stays at two machines if the landed stage yields half of what was seen.
* `belt_scan`: one scout built from stock in orbit (6 t of parts, 1.6 t of avionics, no cash) and at most 40 scans of the near-Earth band. A scan reports the orbit and the tonnes of each ore, so a deposit is known before a flight is paid for.
* Results by tick 140,645. The new site has ore of its own: its rig dug while the first site read zero. The first five scans found one body each, up to 2.86 Mt. The nearest to reach, `ast_c_0048` (1.25 Mt), has a window that closes near tick 140,850 and opens again near 141,600. Flying there needs new flight and landing code.
* When a site's regolith is gone, the mine moves its drills to rare earths and builds only banks.
* Labels of machines are unique in the whole company, because orders address a machine by its label.

## Result of A

A was approved, flown and lost. Simulation dollars throughout.

**Result of A, tick 135,870.** The ship reached Malapert Ridge at tick 135,836, booked at $2.89M with three tankers. The factory was unpacked in the dark with an empty battery, about 14 ticks before sunrise, and froze. Hull salvage worked: 33 t of metals and 22 t of parts are on the site. The simulator had assumed charged batteries, mild nights and slow freezing damage. With those corrected it reproduces the loss. Unpacking now waits for 10 ticks of light and construction for 18. Every mine design now carries three batteries: heating comes on top of the idle draw, and two were not enough for both. A new mission is held until its assumptions are measured or accepted by name (`company/evidence.json`).

**Update, tick 135,570.** The compute price fell from about $205 to $116 between ticks 126,500 and 128,500 as others added supply. Our income fell from $141k to $98k per tick. Supply flights cost $10,274 per tick over ticks 126,860-135,500, against $43,900 before stations got propellant. The two companies ahead now both grow by mining: the leader is at $48.0B, second place at $4.44B and gaining about $680k per tick. The figures in the table and in B predate this and need a fresh run before any use.

## Where income stands

| Per tick, ticks 126,720-126,765 | Ours | World supply | Demand | Price |
|---|---:|---:|---:|---:|
| Orbital compute, PFLOP | 645 | about 1,010 | 597 | $176-221 |
| Beamed energy, MWh | 133 | about 1,130 | 748 | $170-178 |

Both markets are about 1.5 times saturated. The best compute output for us is about 540 PFLOP and adds only $2k per tick. Another 100 stations of the current designs lose money after upkeep in every mix tested. Do not open a third orbit.

The second-placed company earns about $199k per tick. Fitted to prices, that is about 910 MWh of power and 190 PFLOP of compute. This is an inference: only totals are public.

## A. Third Moon attempt (flown, lost)

* Cost: one ship and four tankers, about $3.7M at current receipts. Ceiling $4.6M with a fifth tanker.
* Upside: see C, which uses later measurements.
* Downside: the whole amount.
* Stop: no departure within 250 ticks of docking, or five tankers used. Both are enforced by the service.
* Rehearsal for the departures at ticks 135,790 and 135,823: 8 of 8 leave, four of them at 50% higher losses.
* Changes since the last attempt: the ship flies first; no oxygen is sent ahead; the yard gets a recipe without inputs, because the server ignores `enabled: false`; a ship below 30% health is taken apart.
* Evidence: with measured losses (0.107 t oxygen and 0.085 t hydrogen per tick, a supply flight every 50 ticks, bad weather in half the runs) 6 of 6 simulated ships leave. With losses 50% higher, 4 of 6 leave.

## B. Pilot of a denser power station

* Design: five transmitters and three radiators on one orbital frame, about 25 t, $401k list. Expected 6.7 MWh per tick against 1.34 for the current design, in one station slot.
* Pilot: one launch with two stations, about $1.5M. It repays in about 2,300 ticks.
* Ten launches: about $14M, break-even to +$3M over 4,200 ticks, and about $22k per tick less income for the largest power seller. Twenty launches lose about $10M by then.
* Stress: low yield or falling demand turns ten launches into a loss of $13M to $16M.
* Stop: below 5 MWh per station or bus above 340 K after 40 ticks.
* Unproven: output per transmitter in one frame, heat, wear by mass.

## Not worth doing

* Cooling a waiting ship. The relief valves open at 285 kPa and the tanks sit at 315. The stage reached 319 K with the cooler at 7 kW. About 40 kW would be needed.
* Moving a spent stage's leftovers into a waiting ship, unless the result is close to 85.7% oxygen. The server refuses anything else.
