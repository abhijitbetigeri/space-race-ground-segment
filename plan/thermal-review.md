# Malapert recovery and factory power reserve

**Changed conclusion. At the measured night, three banks are enough only for the plain case.** The surroundings of the dark site are 95 K (`company/evidence.json`), not the 195 K this screen used to assume. With the coolant loops stowed at night, as `miner_v2` does, the two-fabricator factory needs 3.7 kW of heat. Three banks finish the 28-tick night with 808 of 2,550 kWh. In the stress case they stay warm but end with 49 of 2,040 kWh, below the reserve. Four banks pass both.

**The seed factory of the fourth mission holds.** It is lighter (15.35 t) and needs 3.3 kW. Its three banks end the plain night with 905 kWh, 35% of capacity. In the stress case (32 dark ticks, a quarter less sun, 80% of the battery) it never runs out and stays at 242 K, but keeps 160 kWh against the 204 kWh reserve chosen here. All of this is simulated and takes the catalogue's 3.5 kW idle draw; the stand's machine drew 0.3 kW.

**The loops must be stowed.** With both loops open the same factory needs 6.6 kW and five banks. The controller stows them below 300 K; a machine left without a controller has no such protection.

**The model reproduces the loss.** One bank, unpacked empty at 290 K fourteen ticks before sunrise, with the heat capacity fitted to its last readings, falls below 218 K after 8 ticks. The real one took its first damage about 8 ticks after unpacking (ticks 135837 and 135845). At 195 K the model would have kept it above 218 K for 94 ticks. The heat capacity comes from the same loss, so this checks the 95 K and the stowed loops, not the whole model.

**A silicon-only resupply does not save a tanker.** At the 4.6 km/s planning limit all four payloads need four tankers, and the full three-bank load costs only $5,358 more than the silicon-only one.

**Hold the repair.** The replacement, `moon-mine-4`, has its own approval and gates ([proposal](growth-proposal.md)). The company ledger shows a robotic repair request at order tick 135849 rejected at receipt tick 135850. The assembly required 15 kWh and both the battery and site grid supplied zero. This is historical evidence of a power check. The assembly's exact health at that attempt is unknown.

Through order tick 135930, the audit matched 61,406 successful robotic repairs with parseable summaries across the company. The lowest inferred pre-repair health was about 42%, subtracting the reported increase from the rounded final percentage. No positive example establishes zero-health eligibility. The mine planner excludes wrecks from normal repair. The action reference gives no explicit rule for repairing wrecks. Neither fact establishes what the server would do after the power check.

1. Confirm recovery eligibility from an existing receipt or explicit rule before consuming any resources. Verify accessible repair energy at the same node and tick. Keep repair energy separate from startup and survival reserves.
2. Verify actual local light and predicted duration before unpacking. The service does this.
3. After the first night of the new factory, compare its battery and heater readings with the seed figures above. They are the first real test of the 3.5 kW idle draw and of the leak. A charged battery cannot guarantee warm cells.

## Two-cycle energy screen

The [screen](../tools/thermal_review.py) uses the saved Malapert ridge curve, two arrays, two fabricators, one radiator and one to seven battery banks on a 12-slot static frame. It starts empty, repeats the 82-tick cycle twice, charges at 92% efficiency and serves the 3.5 kW idle load first. Discretionary work may consume only curtailed solar energy. Any shortfall fails. The second cycle also requires at least 10% of usable capacity or 15 kWh, whichever is higher, throughout. This reserve is an analysis choice.

The nominal night lasts 28 ticks. The stress case removes four daylight ticks, reduces flux by 25% and allows 80% usable battery capacity. The screen tests starting at phases 0 through 30 after modeled sunrise, leaving at least 20 light ticks in stress. These relative phases cannot schedule a real deployment.

| Dark heating | kW with 3 banks | Minimum banks, nominal | Minimum banks, stress |
|---|---:|---:|---:|
| None, electrical baseline only | 0 | 2 | 2 |
| Loops stowed at night | 3.7 | 3 | 4 |
| Loops open | 6.6 | 4 | 5 |
| Sustained fault command | 20 | None | None |
| Seed factory, loops stowed | 3.3 | 3 | 4 |

One original 850 kWh bank leaves only 3.28 kWh after a nominal night even with heating disabled, and nothing with it. The three-bank option weighs 19.7 t, 4 t more than the original. From four banks up with the loops stowed, all 31 screened stress starts pass; with three, none does. Seven banks with the 20 kW command finish the nominal night with 264.88 kWh, below the required reserve.

The heating is the published radiator and insulation loss at a 238 K target against 95 K, for the mass of each design, with no credit for waste heat. Stowed loops are taken to reject nothing, as on the stand. The 20 kW command at the observed fault does not establish delivered power or continuous demand. This screen omits heat capacity, power limits and battery derating.

## Replay

Run from the project root in the project environment. The default replay uses the saved receipt aggregate. Supply a frozen ledger copy to audit locally. No orders or private assembly IDs appear in the [saved results](thermal-results.json).

```sh
python -m tools.thermal_review
python -m tools.thermal_review --ledger /path/to/frozen/company.db
python -m pytest -q tests/test_thermal_review.py
```

## Temperature and startup sensitivity

The transient model solves the radiator and insulation heat balance in eight substeps per tick. Surroundings are 95 K in the dark and an assumed 195 K by day. It starts at 250 K with an empty battery and tests heat capacities of 0.1, 0.2 and 0.3 kWh per tonne per kelvin; the lost factory gave about 0.23. An ideal thermostat targets 242 K with up to 20 kW. Cold cells restrict accessible charge below 238 K. It uses the stressed light and storage curve, with no heat credited from machinery or daylight, and requires a powered bus throughout, at least 238 K and a 10% second-cycle reserve.

Starting at sunrise, four banks are the smallest tested design that passes at all three heat capacities (previously three). They keep 644 kWh and need about 4.0 kW. Three banks stay at 242 K but keep only 25 kWh. The seed factory keeps 157 kWh, whether unpacked at sunrise or 14 ticks later. With the loops open it takes five banks. Unpacked in darkness at phase 54, every design falls below 218 K in 1 to 6 ticks, and one or two banks fail even from sunrise.

## Replacement payload sensitivity

The 4.6 km/s planning limit and the current departure fuel model give the following comparisons. Prices use [the saved market snapshot](solar-input.json) at tick 135721. Each estimate includes the kit basis, a dedicated lift, whole 54 t tankers from an empty depot and mixture cost. These are comparisons only. They exclude cargo value, actual launch windows, boil-off while waiting, residual carrier propellant, failures and local operations.

| Scenario | Payload | Propellant | Tankers | Cost proxy |
|---|---:|---:|---:|---:|
| Original one-bank kit and cargo | 26.2 t | 197.050 t | 4 | $4,034,246 |
| Three banks and full cargo | 30.2 t | 210.761 t | 4 | $4,069,104 |
| Three banks and 3 t silicon only | 22.7 t | 185.053 t | 4 | $4,063,746 |
| Three banks without cargo | 19.7 t | 174.770 t | 4 | $4,061,603 |

The silicon-only option saves a modeled $5,358 against the full three-bank load, so there is no reason to leave cargo behind for the fuel. Confirm which supplies remain accessible on the ground, protect repair stock and test whether a new starter can build an extractor and refinery from that stock. The approved mission flies the lighter seed kit instead of any of these.
