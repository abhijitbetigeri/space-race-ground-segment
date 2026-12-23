# Offline asteroid industry simulator

Read the [agent handoff](README.md) for the evidence behind the assumptions and the 27-case sensitivity grid.

Run these commands from the space-race-hack root. The simulator reads the local docs-v2/catalog.json used by tools/mine.py. When that ignored file is absent, the simulator uses the checked-in subset at tests/fixtures/industry-catalog.json from tick 109633. Use a working local Bend engine for the operating rules. Missing rule decisions fail closed. No token or company service is needed.

```sh
.venv/bin/python -m tools.industry
.venv/bin/python -m tools.industry --help
.venv/bin/python -m tools.industry --rare-grade 0.004
.venv/bin/python -m tools.industry --power nuclear
.venv/bin/python -m tools.industry --max-units 2 --overhead-usd-tick 100
.venv/bin/python -m pytest -q tests/test_industry.py tests/test_mine.py tests/test_astro.py tests/test_rules_bridge.py
```

The [saved result](asteroid-example.json) is a fixed Vesta scenario. Tick numbers are scenario inputs. To compare a different window, run the planner locally, then pass its departure and flight hours into the simulator. Set the horizon long enough for arrival and production.

```sh
.venv/bin/python -m company.astro --catalog docs-v2/catalog.json --origin leo_freeflyer --dest belt_vesta --from-tick 119850 --horizon 3400 --top 1
.venv/bin/python -m tools.industry --origin leo_freeflyer --dest belt_vesta --start 119722 --depart 122261 --hours 11079.6 --horizon 6000
```

## Worked result

At departure 122261 the reference nuclear thermal stage carries the 21 t solar seed and 3 t support allowance with about 1.08 t spare after a 0.2 km/s margin. Arrival is tick 123544. The 22.7 t nuclear seed exceeds capacity with the same support allowance. The modeled budget is $4,892,278 for the solar case. No money changes hands.

| Assumed rare-earth grade | First copy tick | Units at stop | Import appraisal break-even tick |
|---|---:|---:|---:|
| 0.4% | 124106 | 13 | None |
| 2% | 123711 | 598 | 124309 |
| 8% | 123637 | 1,216 | 123979 |

Each solar copy requires 16.1 t structural parts and 2.64 t avionics. With empty stores, credited coproducts bring raw requirements to 53.417 t regolith and 4.738 t rare earths. The first copy consumes about 60 MWh of production energy at 2% grade. The catalog values raw materials at $26,312 and manufactured inputs at $130,980. These describe successive stages of the same material. Adding them would double count.

## Reading the result

- Check blocked before interpreting a quote. The budget covers the seed, stage, landing/support, full propellant, lift to origin and maximum operating overhead. The stage, lift, support, reserve, grade, wear and overhead inputs are estimates. Hydrolox uses an assumed 85.7% oxygen mass fraction. Existing commitments reduce available cash. No borrowing is modeled.
- The bridge applies reservation and launch gates with saved destination risk and debris. A first seed starts on an empty site. A conservative expansion check reuses the launch rule after the trial period. Health and temperature limits come from the same rules. Missing ore, depleted reserves, power loss, storage saturation and unsafe conditions can stop production.
- One synchronized group performs one task per production tick using fractional recipe batches, warm-up, inverse-square sunlight, steady-state radiation and wear. It sets aside storage headroom, vents excess coproducts, repairs with parts and spends exact local materials on identical copies. Construction is serialized at one copy per tick by default. All copies in a batch must finish before production resumes. The production exponent sets the maximum number of active unit equivalents to units raised to that exponent. Production energy excludes construction and idle waiting. The run stops at the cap, a limiting condition or the horizon. Costs accrue only to that stop.
- The ledger separates inputs, outputs, installed material, repairs and vents. Recipe mass differences are discarded. Cost per active unit spreads total modeled cash over the surviving group. No extra local fabrication fee is assumed.
- NEV change includes the delivered seed at 110% of import cost, discounted ground inventories and local copies appraised at 110% of import cost, 110% of material value or zero. It subtracts modeled cash costs. Break-even is the start of the last uninterrupted nonnegative interval through the stop. No sale proceeds are assumed. The default 598 units lose about $1.64M in the zero-credit case, including inventory credit.

## Limits and next validation

This is a single-site estimate. It does not simulate daughter launches, prove landing or qualify flight software. The transfer model omits plane-change charges, stage availability and detailed descent. The model assumes uninterrupted access, fixed grades, immediate local commands, shared inventory, identical units and no competitor interference. The batch scheduler is an offline policy, independent of the live miner program. A high unit count depends on linear parallel throughput. Validate actual deposit grades, available ore, per-unit scaling and the appraisal of a locally built copy before relying on the projection.
