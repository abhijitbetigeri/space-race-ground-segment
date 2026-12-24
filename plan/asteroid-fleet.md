# Several asteroid mines at once

A costed proposal. Nothing here is approved and nothing was sent. Numbers: [asteroid-fleet.json](asteroid-fleet.json), tool: [fleet_plan.py](../tools/fleet_plan.py). Bodies and grades are the scan of tick 143,634. The public leaderboard gives the epoch's end as tick 151,200 (start 141,120, length 10,080).

## Result

- **Windows set the pace, not pads or money.** Of 34 bodies looked at, 12 have a departure between ticks 144,200 and 148,500 that passes `routes.fits()` and `routes.lands()`. Two of the 12 have no regolith left and one is not scanned, so nine can carry a mine.
- **Two bodies matter most:** ast_s_0143 and ast_s_0026, each with over 1.3 Mt of regolith. Their windows are open once: ticks 145,406 to 145,499 and 145,503 to 145,604. No window for either was found later in the range.
- **Seven sites cost $32.1M** with 42 launches. The go decision is needed by **tick 145,128** with one launch at a time.
- **Second place is not the expected outcome.** It needs three things at once: surface units scored at about half of list or more, a growth rate no surface site of ours has shown, and a dispatcher that serves all sites within two ticks.

## Windows

A flight counts if it needs at most 90% of the tanks with the 1.03 margin and still has 1.9 t to burn at the landing after losing 0.4% of its hydrogen per tick. The landing reserve is the smallest that passes, 0.10 to 0.57 t per tonne landed; each mission would carry its own `landing_share`. Payload 23.35 t, flights of 1,000 to 6,000 h, every tick looked at.

| Body | Regolith, kt | Departures open | Soonest landing | Least km/s |
|---|---:|---|---:|---:|
| ast_m_0155 | 213 | 144,200 to 144,840, with gaps | 144,505 | 4.02 |
| ast_m_0183 | 32 | 145,262 to 145,359 | 145,813 | 5.34 |
| ast_s_0116 | 208 | 145,294 to 146,207, with gaps | 145,896 | 4.57 |
| ast_s_0143 | 1,307 | 145,406 to 145,499 | 145,737 | 6.29 |
| ast_s_0026 | 1,452 | 145,503 to 145,604 | 145,782 | 5.57 |
| ast_c_0048 | 267 | 146,045 to 146,991, with gaps | 146,620 | 3.83 |
| ast_m_0119 | 260 | 146,061 to 147,140 | 146,709 | 3.78 |
| ast_c_0084 | 272 | 146,082 to 146,739, with gaps | 146,624 | 4.41 |
| ast_s_0169 | 407 | 147,083 to 147,674, with gaps | 147,574 | 4.93 |

- No regolith left: ast_c_0018, ast_c_0082. Not scanned: nea_apophis, departures from 147,841, soonest landing 148,219.
- No window that passes: ast_c_0059, 0091, 0100, 0106, 0131, 0150, 0167, 0225; ast_s_0034, 0063, 0113, 0127, 0129, 0180, 0198; the other seven catalogue bodies. ast_c_0167 is closed after the first mission: a missed departure there cannot be repeated in this range.
- The least km/s of a body may belong to a flight too long to pass the landing rule.

## Seven sites, one launch at a time

| Body | First launch | Departs | Lands | km/s | Fuel, t | Tankers | Docked, ticks |
|---|---:|---:|---:|---:|---:|---:|---:|
| ast_s_0143 | 145,128 | 145,408 | 145,767 | 6.34 | 215 | 5 | 268 |
| ast_s_0143, second site | 145,224 | 145,421 | 145,746 | 6.43 | 216 | 5 | 185 |
| ast_s_0026 | 145,416 | 145,519 | 145,797 | 6.50 | 215 | 5 | 91 |
| ast_s_0026, second site | 145,320 | 145,529 | 145,796 | 6.40 | 209 | 5 | 197 |
| ast_c_0048 | 145,942 | 146,045 | 146,740 | 4.99 | 216 | 5 | 91 |
| ast_c_0084 | 145,878 | 146,082 | 146,673 | 5.56 | 216 | 5 | 192 |
| ast_s_0169 | 147,007 | 147,110 | 147,585 | 5.93 | 210 | 5 | 91 |

A body gets at most two sites, at different coordinates: its pads share one reserve, and also one risk. ast_m_0155 is not among the seven because its small reserve is worth less by the end. It is the only body that lands before the decision on the large ones (go at 144,250, landing 144,527), so it is the natural eighth site if a second proof is wanted.

| Sites | Launches | Cost | Most ships docked | Last landing |
|---:|---:|---:|---:|---:|
| 3 | 18 | $13.7M | 2 | 145,797 |
| 7 | 42 | $32.1M | 3 | 147,585 |
| 12 asked, 11 fit one at a time | 66 | $50.4M | 3 | 148,008 |
| 12, four launches side by side | 72 | $55.0M | 2 | 148,008 |

Cost is $0.83M per ship and $0.75M per tanker.

**Launch capacity.** The server takes 4 pad units per company per tick, so 42 launches would fit in 11 ticks. The service flies one at a time: 12 ticks each in the log (9 to 19), with 23% of the slots taken by supply flights for the stations. A mission of six launches therefore holds the queue for about 96 ticks. The two large bodies are open for 200 ticks together. Four missions fit only if ships go up as early as 280 ticks before they leave. `depot.AHEAD` allows 130, so the service as it is would probably send three. Whether several rockets may stand on one pad was not checked.

## Value at the end of the epoch

What the seven sites add to the first one, by the service's own planner on the simulator. Mine assemblies are limited to 1,540 (`mine.MAX_SITE` 1,800 less 260 in use; the server's limit is 2,048), 50 units each.

| Build law | 0.79 of list | 0 |
|---|---:|---:|
| 3 per tick per site | $8.28B | -$0.03B |
| 3 per tick per site, one look in 8 ticks | $1.80B | -$0.03B |
| 1 per tick per fabricator | $11.53B | -$0.03B |

With the first law 3 sites add $4.45B and 11 add $10.47B. With the second law ore and places run out: 3 sites add $10.09B and 11 add $11.44B, no more than 7 do.

These are ceilings, not forecasts:

- **The middle row is the dispatcher of today.** `Dispatcher.send` waits for the receipts of each batch, at least one tick, and sites are served in turn. With eight sites each is looked at about once in eight ticks. Under a flat law more sites then hardly add builds. Even with one site the planner acts every second tick, so the flat law gives 1.5 units per tick, not 3.
- **No surface site of ours has grown like this.** One lunar site stood at 44 units for the last 1,500 ticks of the log, with some of them wrecked. The other lost its only fabricators. The model has constant sunlight, as the catalogue shows for these bodies. With nights like the Moon's the flat law gives 40% of the units at 1,500 ticks.
- Several missions could fail together: same ship, same program, same assumptions.

## Second place

At tick 143,791 second place stood at $8.78B, we at $3.01B in fifth. At the rates of this epoch so far (about 108,000 and 104,000 dollars per tick) the mines must add **$5.8B**, the first one included.

| Case, first site and seven more | Adds | Passes $5.8B |
|---|---:|---|
| Appraisal 0, any law | below 0 | no |
| 0.79, flat law, dispatcher of today | $2.8B at most | no |
| 0.79, flat law, two-tick dispatcher | $9.3B | yes |
| 0.79, one per fabricator | $12.5B to $12.9B | yes |

- **The appraisal of a unit on an asteroid decides first.** At zero no schedule helps. With the flat law and a fast dispatcher the break-even is 0.49 of list. It has only been measured in orbit.
- **The build law decides second.** Only the flat law needs the faster dispatcher in the model. The model does not share the 256 actions per tick between sites, which would slow the fabricator law.
- **The bar may move.** The company in fourth place went from $3.55B to $3.89B in about 115 ticks, some $3M per tick. At that pace it passes second place near tick 145,400, before any of the seven lands, and ends far above every flat-law case. How long it can keep that pace is unknown.

## Decision

1. **Tick 144,190 to 144,250:** the first mission lands and builds from local ore. Read two numbers: the change in `physical_off_earth_assets_value` per local unit, and the limit quoted in the first build refusal.
2. **Go if** a local unit scores at least about 0.5 of list and the site builds. **Hold if** it scores near zero.
3. **Latest go: tick 145,128** for the table above. Four launches side by side move it to about 145,380. A go at 145,250 with one launch at a time loses $1.6B of the ceiling, at 145,500 $2.9B.

## What the service must change

| Function | Today | Needed |
|---|---|---|
| `planners.FlightPlanner.active`, `approve`, `step`, `_send`, `_hold`, `_finish` | one ledger entry `flight` | a list, one step per flight per look |
| `service.Company.cycle`, `_grow` | returns while a flight is active; one plan per look | step all flights, then approve up to a limit |
| `planners.GrowthPlanner.best`, `_tanker`, `_expedition` | the first mission in the list | order by departure; count tankers under way so none is bought twice |
| `dispatcher.Dispatcher.send`, `_collect`, `ours` | one batch, wait; a cost is refused while any order is open; receipts carry no order id and are matched by position | one merged batch per tick for all flights and sites, split afterwards by position. Parallel sends would mix up receipts |
| `expedition.ExpeditionPlanner._one`, `window` | sleeps until the exact tick and holds everything else; ships may choose the same tick | reserve departure ticks, 10 apart, or send departures in one batch |
| `depot.AHEAD`, `depot.window_near`, `routes.near` | ship goes up 65 to 130 ticks ahead, first landing wins | a lead per mission, and skip reserved windows |
| `depot.yard_waits` | the yard rests while a ship with silicon is docked | bring silicon with the last tanker: ships would be docked for most of 2,000 ticks |
| `mining.MiningPlanner.step`, `_site`; `mine.plan`, `MAX_ACTIONS` | sites in turn, up to 200 actions each | share the 256 actions per tick, look at each site every second tick |
| `service.Company._descent_qualified`, `evidence.json`, `config.json` | one paid stand run per site and load | one entry, label, `landing_share`, coordinates and approval per site; runs before the ship is bought |

`ExpeditionPlanner.allocated` already divides the depot's fuel by departure, and `approvals.mission` already counts per mission.
