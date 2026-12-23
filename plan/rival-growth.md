# How the leaders grow, and what cash can do about it

As of tick 136359 (2026-12-23 20:55 UTC), 4,761 ticks before 141120 (2026-12-24 03:32 UTC). Extends the [growth attribution](competitor-review.md) and the [chase review](chase-review.md). Nothing here is approved.

**Answer.** The score counts hardware built off Earth, not tonnes. Both leaders grow by turning local regolith into more machines and spend no cash doing it. The smallest thing with the same effect is one self-copying site: dig, smelt, make parts and avionics, expand in place. Cash alone cannot replace it. The best cash-only idea found models at about $2.3M, 0.07% of the gap.

## 1. What the score counts

`physics.md` section 6 is the whole published rule:

> NEV = Liquid Cash + Escrowed Cash + Appraised Active Off-Earth Infrastructure (1.10x active; <= 5% health wrecks 0.05x) + Active Fleets, Stowed Kits, Recovered Boosters & Secondary Earth Pads + Conservative Hub Stockpiles - Credit Debt

`actions.md` adds "debt subtracted from NEV" (`draw_credit`). The catalog gives the factors: `salvage_value_factor` 0.8, `inventory_liquidation_factor` 0.85, `surface_inventory_liquidation_factor` 0.08, `orbital_earth_return_discount` 0.18, `earth_import_markup` 1.25. 1.10 x 0.8 = 0.88, which matches the 0.88 of list price measured on our own local builds. Caps: 10,000 units per stationary assembly, 2,048 assemblies per company. An orbital bank was refused above 500 units.

Accounting that closes on public data:

* For the second-placed company, score change = change in off-Earth assets + infrastructure revenue, within $10 per tick over the last 1,000 ticks. It spends nothing.
* `capital_efficiency` is score / (4,000,000 + debt), so it shows debt. Leader: $9.85M at tick 136298, growing $1,481 per tick, which is the catalog's 0.015% interest. Second place: $70k, and its interest is the missing $10 per tick.
* Score - assets + debt leaves the leader at most $2.9M of cash and everything else outside its off-Earth assets. It passed $47B without a cash engine.

### Value against belt tonnes

| Company, ticks | Intervals | Rate doubles every | Assets per tonne mined | Shape |
|---|---:|---:|---:|---|
| Leader, 127309-128279 | 39 | 80 ticks | $2,606 | exponential to 128254, then a sudden stop |
| Leader, 128402-129226 | 34 | 171 (93 after 128776) | $1,694 | exponential |
| Leader, 134148-134398 | 10 | level after 100 ticks | $3,943 | +$15.5B, then stopped within one sample |
| Second, 129126-131273 | 86 | 224 | $1,081 | rising, then stopped |
| Second, 135248-136003 | 32 | 175 | $774 | exponential |
| Second, 136003-136359 | 15 | falling | $677 | level, $0.8M-1.8M per tick; belt rate swings between 600 and 2,700 t per tick, peak 2,876 |

The leader has mined nothing since tick 134423 and is flat, with one $304M loss near 135771. **Second place has not accelerated since about tick 136003.**

Built hardware or stock?

* **Built units fit.** By the catalog recipes a mined tonne becomes $1,660 (landing pad) to $5,200 (solar array) of credited hardware. The leader's bursts sit inside that range.
* **Surface stock does not fit.** A smelted tonne is worth at most $119 at the 0.08 surface factor. The observed value is 14 to 33 times higher.
* **Tonnes are not scored.** The leader mined 868,000 t, second place 319,000 t, in intervals where their asset value fell. The fourth-placed company has mined 928,000 t and holds about $330M.
* **Repricing does not fit the bursts.** Value moves with mining and stops with it.

The data cannot separate: which blueprint is built; in-place expansion from the built-in replication mode; low yield from stock piling up at second place ($677 per tonne, below any module); repair from disabled machines during flat spells. One jump, +$2.45B over ticks 126612-126711 with zero belt tonnes, could be digging on a moon or planet, or stock turned into units. It equals 10,000 units of a $279k design, which is suggestive only.

Belt tonnage is not required for the score. A site on the Moon or Mars counts as off-Earth infrastructure too.

## 2. The rate we need

Gap $3.201B. Our last-hour rate is $86.8k per tick.

| Second place from now | Its rate | Our total rate needed | Multiple | Latest start of an extra $5M per tick (UTC) | Extra $20M per tick |
|---|---:|---:|---:|---|---|
| Last hour (710 ticks) | $1.323M | $1.995M | 23x | 139302, Dec 24 01:00 | 140665, 02:54 |
| Last day (only 14,524 ticks, 20 h, are recorded) | $265k | $937k | 10.8x | 140310, 02:24 | 140917, 03:15 |
| Stops at 2,728,000 t, about tick 136904, Dec 23 21:40, keeps hardware | $233k after | $1.030M | 11.9x | 140221, 02:17 | 140895, 03:13 |
| Same stop, loses 82% of hardware as after its own halt at 131398 | negative | $763k | 8.8x | 140476, 02:38 | 140959, 03:18 |

The crossing itself is at 141120 in every row; at our present rate there is no crossing. The leader's halt at 2,728,000 t is not in the recorded history. Recorded halts are at 5.02M, 22.03M and 25.98M t, so the stop is a scenario. The world is persistent, so ticks go on after 141120.

An extra $5M per tick means about 38 solar banks per tick and at least 1,200 t mined per tick. Second place first passed $1M per tick 2,000 ticks after its first belt tonne, lost it 150 ticks later, and regained it after 6,700. The leader passed it about 600 ticks after resuming, with $9.7B of assets already in place.

## 3. Can cash alone score more than it costs?

Port prices are the lowest port's (0.84 x list) with the 1.07 ask. A heavy flight costs $521k and lifts 54.3 t, $9.6k per tonne (receipts, ticks 136204-136207).

| Use | Numbers | Verdict |
|---|---|---|
| Stations built on Earth | Cost 0.84 of list, credit 0.88. The densest module is $30.5k per tonne, so a full flight gains $66k and costs $521k | Loses $455k per flight. Own stations regress to 0.75 +/- 0.06 of list over 100+ ticks |
| Rockets left in orbit | Spent stages score 0.38-0.55 of the price paid (regressions on 151 flights) | Loses. Keeping a stage instead of scrapping it only defers parts we need |
| Stock at orbital hubs | Hydrogen: worth $5.0k, costs $0.6k + $9.6k lift per tonne. Xenon: $14.5k against $8.3k + $9.6k. Avionics: $24.0k against $31.1k + $9.6k | Loses. Price impact cuts large lots further |
| Solar banks from Earth parts, avionics and the scrapped stage | Credit $1.347M, cost $1.123M per flight | **+$224k per flight on day one, modeled.** Avionics price impact stops it at 5 flights, +$0.62M in all. Wear of 0.0275% per tick erases it in about 600 ticks |
| Same, with metals bought in orbit | A public ask offers 952 t at $300 per tonne at leo_freeflyer until tick 136938 | **+$748k first flight, +$2.3M over 5, modeled.** Fades in about 1,270 ticks |
| Megastructure equity | Equity is booked at base prices: 1,002 t metals + 201 t parts + 0.1 t avionics = $2,600,100 in `contributor_value_usd` | The NEV line does not mention equity. Lifted from Earth it loses at least a third even at full credit. With $300 metals, $1,750 per tonne of credit would gain up to $1.4M, if it counts |
| Skyhook for cheap lift | Up to 5,000 t per tick without propellant would make 0.84 against 0.88 profitable | Needs 18,000 t of optical fiber and 4,500 t of avionics. One turn of all our cash would gain at most $104M |
| Exports | Demand is untouched: rare metals $105k per tonne, zero-gravity goods $175k | Earth does not sell the feedstock (refusal, tick 119655). Needs a mine or a seller. One 5 t return and sale is on record |
| Tariffs, contracts | No public utilities or listings at tick 136299. Payments between companies only move money | No buyer |
| Sealed tenders | 25 t of parts to nea_apophis paid up to $2.8M and drew no bids; closed at 136240. Next release 136800 | At most a few million each, minus a deep-space ship |
| Escrow | "Escrowed Cash" counts at face value | A resting buy order costs no score until it fills |

Why solar banks can return more than they cost: the credit has two supports, the published factors and a receipt (tick 121426, five banks, +$740,000 basis; score rose about $262k more than trend, net of the materials used up). The catch is depth. All 50 ports share one price pool, impact is 0.52% per tonne and recovers 0.55% per tick, so avionics allow only a few flights. The net gain per flight has never been measured, and the new banks earn nothing, wear, and share the debris risk (25% at tick 136298).

## 4. Ranking

Probabilities are judgement, not measurement. Three companies have mined over 100,000 t; one passed $1B of hardware.

| # | Idea | Gain x probability | Cheapest experiment | Maximum loss |
|---|---|---|---|---|
| 1 | One self-copying site; then several independent seeds, where cash does help | $3B x 2% = $60M by 141120. More after it | One seed at a site with steady light, judged only on: first tonne dug, first unit built, score change per unit | One mission, $3.7M-4.6M |
| 2 | Buy refined rare material and ice in orbit, make biopharma, return it | $20M x 3% = $0.6M | Resting buy orders at leo_freeflyer for 10 t refined rare and 32 t ice | 0.5% fee until filled; then the order value, under $0.5M at $40k per tonne |
| 3 | Banks from $300 orbital metals | $2.3M x 25% = $0.6M | One flight's worth: 89 t of metals, 16 banks | $1.39M; likely loss is wear |
| 4 | Megastructure credit | $1.4M x 15% = $0.2M | Start a catcher ring at leo_freeflyer, install 1 t of metals, compare the score with an idle interval | About $2k of stock. Any start fee is unpublished: check first |
| 5 | Tenders | $2M x 10% = $0.2M | Read the release at tick 136800 | None to read; 10% bond to bid |

Ideas 2 to 5 together are worth less than 20 ticks of current income. Only the first changes rank.

## Reproduce

```sh
python -m tools.rival_growth
python -m pytest -q tests/test_rival_growth.py
```

Reads the local standings history and catalog. Later standings give later figures. [Code](../tools/rival_growth.py) · [Tests](../tests/test_rival_growth.py)
