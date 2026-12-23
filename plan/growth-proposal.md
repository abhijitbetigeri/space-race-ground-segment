# Growth proposal, tick 126,870

Only A is approved: one ship and up to five tankers, at most $4.6M. Simulation dollars throughout.

**Update, tick 135,570.** The compute price fell from about $205 to $116 between ticks 126,500 and 128,500 as others added supply. Our income fell from $141k to $98k per tick. Supply flights cost $10,274 per tick over ticks 126,860-135,500, against $43,900 before stations got propellant. The two companies ahead now both grow by mining: the leader is at $48.0B, second place at $4.44B and gaining about $680k per tick. The figures in the table and in B predate this and need a fresh run before any use.

## Where income stands

| Per tick, ticks 126,720-126,765 | Ours | World supply | Demand | Price |
|---|---:|---:|---:|---:|
| Orbital compute, PFLOP | 645 | about 1,010 | 597 | $176-221 |
| Beamed energy, MWh | 133 | about 1,130 | 748 | $170-178 |

Both markets are about 1.5 times saturated. The best compute output for us is about 540 PFLOP and adds only $2k per tick. Another 100 stations of the current designs lose money after upkeep in every mix tested. Do not open a third orbit.

The second-placed company earns about $199k per tick. Fitted to prices, that is about 910 MWh of power and 190 PFLOP of compute. This is an inference: only totals are public.

## A. Third Moon attempt

* Cost: one ship and four tankers, about $3.7M at current receipts. Ceiling $4.6M with a fifth tanker.
* Upside, simulated only: $24M at 150 ticks after landing, $310M at 250, billions after 350. Grade, salvage and appraisal are unmeasured.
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
