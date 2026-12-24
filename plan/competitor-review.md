# What the other companies do, and what we can copy

As of tick 140054, from public score fields only. Pace, crossing times and next steps: [rival growth](rival-growth.md).

**Copy one thing: build machines off Earth from local ore, and keep them repaired.** Second place added $3.7B of hardware value in two waves that way. We have $32M of hardware and mine nothing.

## Measured

| | Leader | Second | Us | Fourth |
|---|---:|---:|---:|---:|
| Score | $47.24B | $8.45B | $2.61B | $1.00B |
| Off-Earth hardware value | $47.25B | $3.10B | $0.03B | $0.14B |
| Infrastructure revenue so far | $0.04B | $4.36B | $3.30B | $0.73B |
| Belt tonnes so far | 25.98M | 7.44M | 0 | 0.94M |
| Score per tick, last 1,000 | -$0.15M | +$0.06M | +$0.11M | +$0.01M |

* **Revenue is not the difference in growth.** Second place earns $240k per tick against our $115k, and did not earn more when its hardware grew 50 times.
* **Hardware wears.** Second place lost $450M of value between its waves and has lost $257M since the second. After an earlier peak of $0.37B at tick 131298 it lost 85% within 3,350 ticks.
* **Tonnes alone do not score.** Second place mined 1.08 Mt during its decline.

## Inferred

* Its machines are mostly production plant: they add value and no revenue.
* Something ends each wave. Exhausted ore, a build limit or a change of plan would all look the same.

## What the public fields cannot show

* Unit and assembly counts, cash, debt, fleet, stock, and `infrastructure_value` read zero for all 42 companies, ours included. We run 204 stations, so zero means "not published".
* Which machines, which body, how many sites, what ore grade, or how much ore is left.
* Whether a fall is wear, breakdown or repricing.
* Digging on the Moon or a planet: it may not count as belt tonnage.

## Files

The [input](competitor-input.json) and [results](competitor-results.json) of tick 136003 are a frozen sample that the [chase review](chase-review.md) replays. They do not describe today. The dashboard makes the same comparison from live standings.

```sh
python -m pytest -q tests/test_competitor_review.py
python -m tools.competitor_review --capture data/industry > /tmp/competitor-input.json
python -m tools.competitor_review --input /tmp/competitor-input.json
```

[Code](../tools/competitor_review.py) · [Tests](../tests/test_competitor_review.py)
